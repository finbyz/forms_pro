import unittest
from types import SimpleNamespace
from unittest.mock import patch

import frappe

from forms_pro.services.mapping.rules import matching_field


class TestMappingValidationMessages(unittest.TestCase):
    def setUp(self):
        self.meta = SimpleNamespace(
            has_field=lambda name: name in {"first_name", "email_id", "external_key"},
            get_field=lambda name: frappe._dict(fieldtype="Data", label={
                "email_id": "Email", "external_key": "External ID",
            }.get(name, name)),
        )
        self.form = frappe._dict(target_doctype="Lead", record_strategy="Create New")

    @staticmethod
    def reject(message, **kwargs):
        raise frappe.ValidationError(message)

    def test_missing_lead_email_explains_the_reason_and_sidebar_fix(self):
        fields = [frappe._dict(fieldname="first_name", fieldtype="Data", mapping_type="Direct")]
        with patch("frappe.get_meta", return_value=self.meta), patch("frappe.throw", side_effect=self.reject):
            with self.assertRaises(frappe.ValidationError) as error:
                matching_field(self.form, fields, "Create New")
        self.assertIn("Email field from the DocType tab", str(error.exception))
        self.assertIn("avoid duplicates", str(error.exception))
        self.assertNotIn("email_id", str(error.exception))

    def test_email_imported_from_doctype_is_accepted(self):
        fields = [frappe._dict(fieldname="email_id", target_field="email_id", fieldtype="Email", mapping_type="Direct")]
        with patch("frappe.get_meta", return_value=self.meta):
            self.assertEqual(matching_field(self.form, fields, "Create New"), "email_id")

    def test_existing_form_field_mapped_to_email_is_accepted(self):
        fields = [frappe._dict(fieldname="your_email", target_field="email_id", fieldtype="Email", mapping_type="Direct")]
        with patch("frappe.get_meta", return_value=self.meta):
            self.assertEqual(matching_field(self.form, fields, "Create New"), "email_id")

    def test_collecting_only_does_not_require_email(self):
        self.assertIsNone(matching_field(self.form, [], "Collect Submission Only"))

    def test_other_matching_fields_use_their_readable_label(self):
        self.form.target_doctype = "Customer"
        self.form.match_field = "external_key"
        with patch("frappe.get_meta", return_value=self.meta), patch("frappe.throw", side_effect=self.reject):
            with self.assertRaises(frappe.ValidationError) as error:
                matching_field(self.form, [], "Update Existing")
        self.assertIn("External ID on Customer", str(error.exception))
        self.assertNotIn("external_key", str(error.exception))
