import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from forms_pro.api.form.endpoints import get_doctype_fields, get_form_by_route
from forms_pro.api.settings.endpoints import save_watermark_settings
from forms_pro.api.submission.endpoints import get_submission_response, submit_form_response
from forms_pro.api.v1.builder.data import revert_to_version
from forms_pro.services.mapping.adapters import get_adapter
from forms_pro.services.publishing.compiler import FormCompiler
from forms_pro.services.submissions import listing
from forms_pro.tests.factories.form_factory import FormFactory


class TestMarioFeedbackIntegration(FrappeTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        for name in ("verify_captcha", "check_rate_limit"):
            patcher = patch(f"forms_pro.api.submission.endpoints.{name}")
            patcher.start()
            self.addCleanup(patcher.stop)
        self.form = FormFactory.create(target_doctype="Lead")
        for fieldname, target, fieldtype in (
            ("person_name", "first_name", "Data"),
            ("person_email", "email_id", "Email"),
            ("notes", None, "Textarea"),
        ):
            self.form.append("fields", {
                "fieldname": fieldname, "label": fieldname.title(), "fieldtype": fieldtype,
                "target_field": target, "source_type": "Target Field" if target else "Form Field",
                "mapping_type": "Direct", "reqd": 1 if target else 0,
            })
        self.form.save(ignore_permissions=True)
        self.version = FormCompiler(self.form.name).publish().name
        self.form.reload()
        self.email = f"forms-pro-{frappe.generate_hash(length=12)}@example.com"

    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.clear_document_cache("Forms Pro Settings", "Forms Pro Settings")

    def submit(self, email=None, notes="An enquiry", person_name="Mario"):
        return submit_form_response(self.form.name, [
            {"fieldname": "person_email", "value": email or self.email},
            {"fieldname": "person_name", "value": person_name},
            {"fieldname": "notes", "value": notes},
        ])

    def test_repeated_email_reuses_one_lead_and_keeps_each_submission(self):
        first = frappe.get_doc("FP Form Submission", self.submit())
        second = frappe.get_doc("FP Form Submission", self.submit(f" {self.email.upper()} ", person_name="Updated"))
        self.assertNotEqual(first.name, second.name)
        self.assertEqual(first.target_name, second.target_name)
        self.assertEqual(first.operation, "Create")
        self.assertEqual(second.operation, "Update")
        self.assertEqual(frappe.db.count("Lead", {"email_id": self.email}), 1)
        # A later submission cannot overwrite what the Lead already holds.
        self.assertEqual(frappe.db.get_value("Lead", first.target_name, "first_name"), "Mario")
        warnings = json.loads(second.mapping_warnings)
        self.assertEqual([warning["fieldname"] for warning in warnings], ["notes"])
        self.assertEqual(json.loads(second.payload)["notes"], "An enquiry")
        self.assertTrue(get_submission_response(second.name)["mapping_warnings"])
        page = listing.list_form_submissions(self.form.name)
        self.assertTrue(all(row.mapping_warnings for row in page["rows"]))

    def test_existing_external_lead_is_reused_without_clearing_unrelated_fields(self):
        lead = frappe.get_doc({
            "doctype": "Lead", "first_name": "Existing", "email_id": self.email,
            "company_name": "Keep this organisation",
        }).insert(ignore_permissions=True)
        submission = frappe.get_doc("FP Form Submission", self.submit())
        self.assertEqual(submission.target_name, lead.name)
        self.assertEqual(submission.operation, "Update")
        self.assertEqual(frappe.db.get_value("Lead", lead.name, "company_name"), "Keep this organisation")

    def test_contact_interests_append_once_on_repeat_submission(self):
        fieldname = "custom_system_type_interest"
        if not frappe.get_meta("Contact").has_field(fieldname):
            self.skipTest("The Megasol Contact interest field is not installed")

        form = FormFactory.create(target_doctype="Contact", record_strategy="Update Existing", match_field="email_id")
        for field in (
            {"fieldname": "email", "fieldtype": "Email", "target_field": "email_id", "label": "Email"},
            {"fieldname": "interest", "fieldtype": "Multiselect", "target_field": fieldname, "label": "Interest"},
        ):
            form.append("fields", {**field, "source_type": "Target Field", "mapping_type": "Direct", "reqd": 1})
        interests = [f"Forms Pro test {frappe.generate_hash(length=10)}" for _ in range(2)]
        for value in interests:
            frappe.get_doc({"doctype": "System Type Interest", "system_type_interest": value}).insert()
        fields = {field["fieldname"]: field for field in get_doctype_fields("Contact")}
        self.assertIn(interests[1], fields[fieldname]["form_options"].splitlines())
        form.fields[-1].options = "\n".join(interests)
        form.save(ignore_permissions=True)
        FormCompiler(form.name).publish()
        contact = frappe.get_doc({
            "doctype": "Contact", "first_name": "Interest test",
            "email_ids": [{"email_id": self.email, "is_primary": 1}],
            fieldname: [{"system_type_interest": interests[0]}],
        }).insert(ignore_permissions=True)

        with patch.object(frappe.db, "commit"):
            for _ in range(2):
                submission = submit_form_response(form.name, [
                    {"fieldname": "email", "value": self.email},
                    {"fieldname": "interest", "value": [interests[1]]},
                ])
                self.assertEqual(frappe.db.get_value("FP Form Submission", submission, "target_name"), contact.name)
        contact.reload()
        self.assertEqual([row.system_type_interest for row in contact.get(fieldname)], interests)

    def test_published_stylesheet_and_record_strategy_ignore_unpublished_changes(self):
        self.form.stylesheet_url = "https://example.com/published.css"
        self.form.save(ignore_permissions=True)
        version = FormCompiler(self.form.name).publish().name
        self.form.reload()
        self.form.stylesheet_url = "https://example.com/draft.css"
        self.form.record_strategy = "Collect Submission Only"
        self.form.save(ignore_permissions=True)
        public = get_form_by_route(self.form.route)
        self.assertEqual(public["stylesheet_url"], "https://example.com/published.css")
        self.assertNotIn("match_field", public)
        submission = frappe.get_doc("FP Form Submission", self.submit())
        self.assertTrue(submission.target_name)
        self.assertEqual(submission.form_version, version)
        revert_to_version(form_name=self.form.name, version_name=version)
        self.form.reload()
        self.assertEqual(self.form.stylesheet_url, "https://example.com/published.css")

    def test_global_watermark_applies_without_republishing_and_can_be_disabled(self):
        save_watermark_settings(1, "Megasol", "https://megasol.ch")
        public = get_form_by_route(self.form.route)
        self.assertEqual(public["watermark"], {"enabled": True, "label": "Megasol", "url": "https://megasol.ch"})
        save_watermark_settings(0, "Megasol", "")
        self.assertFalse(get_form_by_route(self.form.route)["watermark"]["enabled"])
        self.assertEqual(frappe.db.get_value("Form", self.form.name, "active_version"), self.version)

    def test_watermark_write_is_restricted_and_unsafe_urls_are_rejected(self):
        with self.assertRaises(frappe.ValidationError):
            save_watermark_settings(1, "Megasol", "javascript:alert(1)")
        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            save_watermark_settings(1, "Changed", "https://example.com")

    def test_blank_email_does_not_create_another_lead(self):
        before = frappe.db.count("Lead")
        with self.assertRaises(frappe.ValidationError):
            submit_form_response(self.form.name, [
                {"fieldname": "person_name", "value": "Missing email"},
                {"fieldname": "person_email", "value": ""},
            ])
        self.assertEqual(frappe.db.count("Lead"), before)

    def test_matching_lookup_requires_a_nonempty_value(self):
        with self.assertRaises(frappe.ValidationError):
            get_adapter("Lead").find_existing({"email_id": ""})

    def test_converted_lead_is_not_changed_by_a_public_form(self):
        lead = frappe.get_doc({
            "doctype": "Lead", "first_name": "Done", "email_id": self.email, "status": "Do Not Contact",
        }).insert(ignore_permissions=True)
        submission = frappe.get_doc("FP Form Submission", self.submit(person_name="Changed"))
        self.assertEqual(submission.target_name, lead.name)
        self.assertEqual(frappe.db.get_value("Lead", lead.name, "first_name"), "Done")
        self.assertIn("not changed", submission.mapping_warnings)
