"""
The "Build a form" dialog (Chapter 17 items FB-01 and FB-10).

* any characters work in a form name (a dot used to end in a DocType error),
* a form can be single or multi-page from the start,
* the DocTypes on offer are the ones the author may create records in, so a
  Forms Pro User sees Lead and Contact, and never User or Role.
"""

import frappe
from frappe.tests import IntegrationTestCase

from forms_pro.api.form.endpoints import get_doctype_list
from forms_pro.tests.factories.linked_form_doctype_factory import LinkedFormDoctypeFactory
from forms_pro.tests.factories.user_factory import UserFactory
from forms_pro.utils.form_generator import (
    FormGenerator,
    check_form_name_available,
    create_form_with_doctype,
    doctype_name_for,
)
from forms_pro.utils.teams import get_user_teams


def _new_user(test, *traits):
    """A throwaway user, removed afterwards (Frappe allows 60 new users an hour)."""
    user = UserFactory.create(*traits)

    def remove():
        frappe.set_user("Administrator")
        for team in frappe.get_all("FP Team", filters={"owner": user.name}, pluck="name"):
            frappe.delete_doc("FP Team", team, force=True, ignore_permissions=True)
        frappe.delete_doc("User", user.name, force=True, ignore_permissions=True)

    test.addCleanup(remove)
    return user


def _clean_up_generated(test, generator):
    """Remove the Form and the DocType a generator made; DocType tables outlive a rollback."""

    def remove():
        frappe.set_user("Administrator")
        form = getattr(generator, "form_document", None)
        if form and frappe.db.exists("Form", form.name):
            frappe.delete_doc("Form", form.name, force=True, ignore_permissions=True)
        doctype = getattr(generator, "doctype", None)
        if doctype and frappe.db.exists("DocType", doctype.name):
            frappe.delete_doc("DocType", doctype.name, force=True, ignore_permissions=True)

    test.addCleanup(remove)


class TestFormNames(IntegrationTestCase):
    def tearDown(self):
        frappe.set_user("Administrator")
        super().tearDown()

    def test_doctype_name_is_valid_for_any_title(self):
        suffix = frappe.utils.random_string(6)
        for title in (
            f"Stammtisch 18.11. Zürich {suffix}",
            f"Offerte / Anfrage: BIPV {suffix}",
            f"  Straße & Café   {suffix}  ",
            f"2026 Angebot {suffix}",
        ):
            name = doctype_name_for(title)
            self.assertRegex(name, r"^[A-Za-z][A-Za-z0-9 _-]+$", title)
            self.assertLessEqual(len(name), 61)

    def test_name_with_only_symbols_still_works(self):
        self.assertTrue(doctype_name_for("???").startswith("Form"))

    def test_taken_name_gets_a_number(self):
        existing = LinkedFormDoctypeFactory.create(name="Zz Taken " + frappe.utils.random_string(6))
        self.addCleanup(frappe.delete_doc, "DocType", existing.name, force=True, ignore_permissions=True)
        title = existing.name
        first = existing.name
        self.assertEqual(doctype_name_for(title), f"{first} 2")
        # The check no longer blocks the title, it only reports the DocType name.
        result = check_form_name_available(title)
        self.assertTrue(result["available"])
        self.assertEqual(result["doctype_name"], f"{first} 2")

    def test_form_with_a_dot_keeps_its_title(self):
        user = _new_user(self, "with_forms_pro_role")
        frappe.set_user(user.name)
        team = get_user_teams(create_if_empty=True)[0]["name"]
        title = f"Stammtisch 18.11. {frappe.utils.random_string(6)}"
        generator = FormGenerator(team_id=team, form_name=title)
        generator.generate()
        _clean_up_generated(self, generator)
        self.assertEqual(generator.form_document.title, title)
        self.assertNotIn(".", generator.doctype.name)


class TestPageChoice(IntegrationTestCase):
    def tearDown(self):
        frappe.set_user("Administrator")
        super().tearDown()

    def _team(self):
        user = _new_user(self, "with_forms_pro_role")
        frappe.set_user(user.name)
        return get_user_teams(create_if_empty=True)[0]["name"]

    def test_single_page_has_no_page_breaks(self):
        generator = FormGenerator(team_id=self._team(), form_name=f"Zz Single {frappe.utils.random_string(6)}")
        generator.generate()
        _clean_up_generated(self, generator)
        self.assertEqual([f.fieldtype for f in generator.form_document.fields], [])

    def test_multi_page_starts_with_two_steps(self):
        generator = FormGenerator(
            team_id=self._team(), form_name=f"Zz Multi {frappe.utils.random_string(6)}", pages="multi"
        )
        generator.generate()
        _clean_up_generated(self, generator)
        breaks = [f for f in generator.form_document.fields if f.fieldtype == "Page Break"]
        self.assertEqual([f.label for f in breaks], ["Step 1", "Step 2"])

    def test_unknown_page_choice_is_refused(self):
        with self.assertRaises(frappe.ValidationError):
            FormGenerator(team_id="x", form_name="Zz Bad", pages="three")


class TestTargetChoices(IntegrationTestCase):
    def tearDown(self):
        frappe.set_user("Administrator")
        super().tearDown()

    def test_forms_pro_user_without_crm_rights_sees_no_lead(self):
        user = _new_user(self, "with_forms_pro_role")
        frappe.set_user(user.name)
        options = get_doctype_list()
        self.assertNotIn("User", options)
        self.assertNotIn("Role", options)
        self.assertNotIn("Lead", options)

    def test_user_who_may_create_leads_is_offered_lead_and_contact(self):
        user = _new_user(self, "with_forms_pro_role")
        user.add_roles("Sales User")
        frappe.set_user(user.name)
        options = get_doctype_list()
        self.assertIn("Lead", options)
        self.assertIn("Contact", options)
        for blocked in ("User", "Role", "System Settings", "DocType"):
            self.assertNotIn(blocked, options)

    def test_system_manager_gets_no_single_or_child_doctypes(self):
        options = get_doctype_list()
        self.assertIn("Lead", options)
        self.assertNotIn("System Settings", options)
        self.assertNotIn("Contact Email", options)

    def test_create_refuses_a_doctype_the_author_may_not_create(self):
        user = _new_user(self, "with_forms_pro_role")
        frappe.set_user(user.name)
        with self.assertRaises(frappe.PermissionError):
            create_form_with_doctype(doctype="Lead", form_name="Zz Lead form")

    def test_create_refuses_a_restricted_doctype(self):
        with self.assertRaises(frappe.PermissionError):
            create_form_with_doctype(doctype="User", form_name="Zz User form")
