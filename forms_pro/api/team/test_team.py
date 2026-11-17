import frappe
from frappe.tests import IntegrationTestCase

from forms_pro.api.team import (
    add_team_to_team,
    get_team_for_manage,
    get_team_members,
    get_teams_for_team_addition,
    invite_team_members,
    remove_member_from_team,
    save,
    toggle_can_edit_team,
)
from forms_pro.tests.factories.fp_team_factory import FPTeamFactory
from forms_pro.tests.factories.user_factory import UserFactory


class TestGetTeamForManage(IntegrationTestCase):
    def setUp(self) -> None:
        self.team = FPTeamFactory.create()
        # Fresh user with no Forms Pro role → no doctype-level perm on FP Team.
        self.outsider = UserFactory.create()

    def test_returns_team_when_user_has_read(self) -> None:
        result = get_team_for_manage(team_id=self.team.name)
        self.assertEqual(result["name"], self.team.name)
        self.assertEqual(result["team_name"], self.team.team_name)

    def test_raises_403_when_user_lacks_read(self) -> None:
        with self.set_user(self.outsider.name):
            with self.assertRaises(frappe.PermissionError) as ctx:
                get_team_for_manage(team_id=self.team.name)
            self.assertEqual(ctx.exception.http_status_code, 403)

    def test_raises_404_when_team_missing(self) -> None:
        with self.assertRaises(frappe.DoesNotExistError) as ctx:
            get_team_for_manage(team_id="MISSING_TEAM_XYZ")
        self.assertEqual(ctx.exception.http_status_code, 404)


class TestGetTeamMembers(IntegrationTestCase):
    def setUp(self) -> None:
        self.team = FPTeamFactory.create()
        self.outsider = UserFactory.create()

    def test_admin_can_list_members(self) -> None:
        result = get_team_members(team_id=self.team.name)
        self.assertIsInstance(result, list)

    def test_raises_403_when_user_lacks_read(self) -> None:
        with self.set_user(self.outsider.name):
            with self.assertRaises(frappe.PermissionError) as ctx:
                get_team_members(team_id=self.team.name)
            self.assertEqual(ctx.exception.http_status_code, 403)

    def test_raises_404_when_team_missing(self) -> None:
        with self.assertRaises(frappe.DoesNotExistError) as ctx:
            get_team_members(team_id="MISSING_TEAM_XYZ")
        self.assertEqual(ctx.exception.http_status_code, 404)


class TestInviteTeamMembers(IntegrationTestCase):
    def setUp(self) -> None:
        self.team = FPTeamFactory.create()
        self.outsider = UserFactory.create()

    def test_raises_403_when_user_lacks_write(self) -> None:
        with self.set_user(self.outsider.name):
            with self.assertRaises(frappe.PermissionError) as ctx:
                invite_team_members(team_id=self.team.name, emails=["x@y.z"])
            self.assertEqual(ctx.exception.http_status_code, 403)

    def test_raises_404_when_team_missing(self) -> None:
        with self.assertRaises(frappe.DoesNotExistError) as ctx:
            invite_team_members(team_id="MISSING_TEAM_XYZ", emails=["x@y.z"])
        self.assertEqual(ctx.exception.http_status_code, 404)


class TestToggleCanEditTeam(IntegrationTestCase):
    def setUp(self) -> None:
        self.team = FPTeamFactory.create()
        self.outsider = UserFactory.create()

    def test_raises_403_when_user_lacks_write(self) -> None:
        with self.set_user(self.outsider.name):
            with self.assertRaises(frappe.PermissionError) as ctx:
                toggle_can_edit_team(team_id=self.team.name, member_email="x@y.z")
            self.assertEqual(ctx.exception.http_status_code, 403)

    def test_raises_404_when_team_missing(self) -> None:
        with self.assertRaises(frappe.DoesNotExistError) as ctx:
            toggle_can_edit_team(team_id="MISSING_TEAM_XYZ", member_email="x@y.z")
        self.assertEqual(ctx.exception.http_status_code, 404)


class TestSaveTeam(IntegrationTestCase):
    def setUp(self) -> None:
        self.team = FPTeamFactory.create()
        self.outsider = UserFactory.create()

    def test_admin_can_save_team(self) -> None:
        save(team_id=self.team.name, fields={"team_name": "Renamed"})
        self.assertEqual(frappe.db.get_value("FP Team", self.team.name, "team_name"), "Renamed")

    def test_raises_403_when_user_lacks_write(self) -> None:
        with self.set_user(self.outsider.name):
            with self.assertRaises(frappe.PermissionError) as ctx:
                save(team_id=self.team.name, fields={"team_name": "Hijacked"})
            self.assertEqual(ctx.exception.http_status_code, 403)

    def test_raises_404_when_team_missing(self) -> None:
        with self.assertRaises(frappe.DoesNotExistError) as ctx:
            save(team_id="MISSING_TEAM_XYZ", fields={"team_name": "X"})
        self.assertEqual(ctx.exception.http_status_code, 404)


class TestRemoveMemberFromTeam(IntegrationTestCase):
    def setUp(self) -> None:
        self.team = FPTeamFactory.create()
        self.outsider = UserFactory.create()

    def test_raises_403_when_user_lacks_write(self) -> None:
        with self.set_user(self.outsider.name):
            with self.assertRaises(frappe.PermissionError) as ctx:
                remove_member_from_team(team_id=self.team.name, member_email="x@y.z")
            self.assertEqual(ctx.exception.http_status_code, 403)

    def test_raises_404_when_team_missing(self) -> None:
        with self.assertRaises(frappe.DoesNotExistError) as ctx:
            remove_member_from_team(team_id="MISSING_TEAM_XYZ", member_email="x@y.z")
        self.assertEqual(ctx.exception.http_status_code, 404)


class TestGetTeamsForTeamAddition(IntegrationTestCase):
    def setUp(self) -> None:
        self.team = FPTeamFactory.create()
        self.other_team = FPTeamFactory.create(team_name="Other Team")
        self.outsider = UserFactory.create()

    def test_admin_can_get_teams(self) -> None:
        teams = get_teams_for_team_addition(team_id=self.team.name)
        team_names = [t["name"] for t in teams]
        self.assertIn(self.other_team.name, team_names)
        self.assertNotIn(self.team.name, team_names)

    def test_raises_403_when_user_lacks_write(self) -> None:
        with self.set_user(self.outsider.name):
            with self.assertRaises(frappe.PermissionError) as ctx:
                get_teams_for_team_addition(team_id=self.team.name)
            self.assertEqual(ctx.exception.http_status_code, 403)


class TestAddTeamToTeam(IntegrationTestCase):
    def setUp(self) -> None:
        self.target_team = FPTeamFactory.create(team_name="Target Team")
        self.source_team = FPTeamFactory.create(team_name="Source Team")
        self.member1 = UserFactory.create()
        self.member2 = UserFactory.create()
        self.source_team.add_to_team(self.member1.name)
        self.source_team.add_to_team(self.member2.name)
        self.source_team.save()
        self.outsider = UserFactory.create()

    def test_admin_can_add_team_members(self) -> None:
        result = add_team_to_team(
            team_id=self.target_team.name,
            source_team_id=self.source_team.name,
        )
        self.assertEqual(result["added_count"], 2)  # member1 + member2 (owner is already in target)
        self.assertIn(self.member1.name, result["added_users"])
        self.assertIn(self.member2.name, result["added_users"])

        target_team_doc = frappe.get_doc("FP Team", self.target_team.name)
        target_members = [m.user for m in target_team_doc.users]
        self.assertIn(self.member1.name, target_members)
        self.assertIn(self.member2.name, target_members)

    def test_filter_by_user_emails(self) -> None:
        result = add_team_to_team(
            team_id=self.target_team.name,
            source_team_id=self.source_team.name,
            user_emails=[self.member1.name],
        )
        self.assertEqual(result["added_count"], 1)
        self.assertEqual(result["added_users"], [self.member1.name])

    def test_add_team_with_form_updates_assigned_teams(self) -> None:
        form = frappe.new_doc("Form")
        form.title = "Test Form"
        form.target_doctype = "User"
        form.linked_team_id = self.target_team.name
        form.insert(ignore_permissions=True)

        result = add_team_to_team(
            team_id=self.target_team.name,
            source_team_id=self.source_team.name,
            form_id=form.name,
        )
        self.assertEqual(result["assigned_team_names"], "Target Team, Source Team")

        from forms_pro.api.form.endpoints import get_form_for_view
        form_view = get_form_for_view(form_id=form.name)
        self.assertEqual(form_view["linked_team_name"], "Target Team, Source Team")

    def test_raises_403_when_user_lacks_write(self) -> None:
        with self.set_user(self.outsider.name):
            with self.assertRaises(frappe.PermissionError) as ctx:
                add_team_to_team(
                    team_id=self.target_team.name,
                    source_team_id=self.source_team.name,
                )
            self.assertEqual(ctx.exception.http_status_code, 403)

