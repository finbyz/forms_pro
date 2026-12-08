"""
Fixes from reviews/FORMS_PRO_PERMISSIONS_REVIEW_2026-12-08.md.

Findings 1, 3, 4 and 5 (server gaps), the add_form_access/remove_form_access
check for `get_child_table_columns` / `inspect_doctype`, and the new
`permissions` block in the form payload (phase 2 groundwork).
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from forms_pro.api.form.endpoints import get_doctype_fields, get_link_field_options
from forms_pro.api.v1.builder.child_tables import get_child_table_columns
from forms_pro.services.authoring.capabilities import inspect_doctype
from forms_pro.tests import FORMS_PRO_TEST_USER
from forms_pro.tests.factories.form_factory import FormFactory
from forms_pro.tests.factories.linked_form_doctype_factory import LinkedFormDoctypeFactory
from forms_pro.tests.factories.user_factory import UserFactory
from forms_pro.utils.form_generator import create_form, create_form_with_doctype
from forms_pro.utils.teams import get_user_teams


class TestGetUserTeamsNoAutoCreateWithoutRole(IntegrationTestCase):
    """Finding 1: a user without the Forms Pro role must not get a team."""

    def setUp(self) -> None:
        self.outsider = UserFactory.create()

    def test_no_team_created_for_user_without_role(self) -> None:
        with self.set_user(self.outsider.name):
            teams = get_user_teams(create_if_empty=True)
        self.assertEqual(teams, [])
        # And no junk team was left behind, bypassing the FP Team "create" check.
        self.assertFalse(
            frappe.db.exists("FP Team", {"owner": self.outsider.name})
        )

    def test_team_is_created_for_user_with_role(self) -> None:
        member = UserFactory.create("with_forms_pro_role")
        with self.set_user(member.name):
            teams = get_user_teams(create_if_empty=True)
        self.assertEqual(len(teams), 1)
        self.addCleanup(frappe.delete_doc, "FP Team", teams[0]["name"], force=True, ignore_permissions=True)


class TestCreateFormRequiresTeamMembership(IntegrationTestCase):
    """Finding 3: a form must not be plantable in a team the caller does not belong to."""

    def setUp(self) -> None:
        self.member = UserFactory.create("with_forms_pro_role")
        self.outsider = UserFactory.create("with_forms_pro_role")
        with self.set_user(self.member.name):
            self.team_id = get_user_teams(create_if_empty=True)[0]["name"]

    def tearDown(self) -> None:
        frappe.set_user("Administrator")

    def test_outsider_cannot_create_form_in_foreign_team(self) -> None:
        with self.set_user(self.outsider.name):
            with self.assertRaises(frappe.PermissionError):
                create_form(team_id=self.team_id, form_name="Zz Outsider Form " + frappe.utils.random_string(6))

    def test_outsider_cannot_create_form_with_doctype_in_foreign_team(self) -> None:
        doctype = LinkedFormDoctypeFactory.create()
        self.addCleanup(frappe.delete_doc, "DocType", doctype.name, force=True, ignore_permissions=True)
        with self.set_user(self.outsider.name):
            with self.assertRaises(frappe.PermissionError):
                create_form_with_doctype(team_id=self.team_id, doctype=doctype.name)

    def test_member_can_create_form_in_own_team(self) -> None:
        name = "Zz Member Form " + frappe.utils.random_string(6)
        with self.set_user(self.member.name):
            result = create_form(team_id=self.team_id, form_name=name)
        self.addCleanup(frappe.delete_doc, "Form", result["form_document"], force=True, ignore_permissions=True)
        self.addCleanup(frappe.delete_doc, "DocType", result["doctype"], force=True, ignore_permissions=True)
        self.assertTrue(frappe.db.exists("Form", result["form_document"]))

    def test_create_form_without_role_still_blocked(self) -> None:
        roleless = UserFactory.create()
        with self.set_user(roleless.name):
            with self.assertRaises(frappe.PermissionError):
                create_form(team_id=self.team_id, form_name="Zz Roleless " + frappe.utils.random_string(6))


class TestBuilderSchemaEndpointsRequireRole(IntegrationTestCase):
    """Finding 4: builder schema-introspection tools had no permission check at all."""

    def setUp(self) -> None:
        self.outsider = UserFactory.create()
        self.member = UserFactory.create("with_forms_pro_role")

    def test_get_child_table_columns_blocks_user_without_role(self) -> None:
        with self.set_user(self.outsider.name):
            with self.assertRaises(frappe.PermissionError):
                get_child_table_columns(doctype="User")

    def test_get_child_table_columns_allows_forms_pro_user(self) -> None:
        with self.set_user(self.member.name):
            result = get_child_table_columns(doctype="User")
        self.assertIn("columns", result)

    def test_inspect_doctype_blocks_user_without_role(self) -> None:
        with self.set_user(self.outsider.name):
            with self.assertRaises(frappe.PermissionError):
                inspect_doctype("User")

    def test_inspect_doctype_allows_forms_pro_user(self) -> None:
        with self.set_user(self.member.name):
            result = inspect_doctype("Contact")
        self.assertTrue(result["supported"])


class TestGetDoctypeFieldsHidesSchemaFromUnauthorisedUsers(IntegrationTestCase):
    """Finding 4: a logged-in user with no read on a DocType fell through to its full schema."""

    def setUp(self) -> None:
        self.outsider = UserFactory.create("with_forms_pro_role")

    def test_user_without_read_is_refused(self) -> None:
        # "FP Form Submission" is System Manager read-only (see the DocType's
        # own permissions) and is not a table, so the filtered branch used to
        # be skipped entirely and the caller got the unfiltered field list.
        with self.set_user(self.outsider.name):
            with self.assertRaises(frappe.PermissionError):
                get_doctype_fields(doctype="FP Form Submission")

    def test_user_with_read_still_gets_fields(self) -> None:
        fields = get_doctype_fields(doctype="FP Form Submission")
        self.assertIsInstance(fields, list)
        self.assertTrue(fields)


class TestGuestLinkSearchIsRateLimited(IntegrationTestCase):
    """Finding 5: for_link_search existed but nothing ever called it."""

    def tearDown(self) -> None:
        frappe.set_user("Administrator")

    def test_guest_is_refused_once_the_limit_trips(self) -> None:
        with (
            patch(
                "forms_pro.api.form.endpoints._doctype_is_offered_by_a_public_form",
                return_value=True,
            ),
            patch(
                "forms_pro.services.security.rate_limit.for_link_search",
                return_value=False,
            ) as limiter,
        ):
            with self.set_user("Guest"):
                with self.assertRaises(frappe.PermissionError):
                    get_link_field_options(doctype="Contact")
        limiter.assert_called_once()


class TestFormPermissionsBlock(IntegrationTestCase):
    """The permissions object get_form/get_form_for_view now send, for the screen to follow."""

    def setUp(self) -> None:
        self.form = FormFactory.create()
        self.addCleanup(frappe.delete_doc, "Form", self.form.name, force=True, ignore_permissions=True)
        self.reader = UserFactory.create("with_forms_pro_role")
        from frappe.share import add_docshare

        add_docshare(
            "Form", self.form.name, user=self.reader.name, read=1, write=0, share=0,
            flags={"ignore_share_permission": True},
        )

    def test_owner_sees_full_permissions(self) -> None:
        from forms_pro.api.form.endpoints import _form_permissions

        perms = _form_permissions(self.form.name)
        self.assertTrue(perms["write"])
        self.assertTrue(perms["share"])
        self.assertTrue(perms["export"])

    def test_read_only_user_sees_no_write_or_export(self) -> None:
        from forms_pro.api.form.endpoints import _form_permissions

        with self.set_user(self.reader.name):
            perms = _form_permissions(self.form.name)
        self.assertFalse(perms["write"])
        self.assertFalse(perms["share"])
        self.assertFalse(perms["delete"])
        self.assertFalse(perms["export"])
        self.assertTrue(perms["view_answers"])
