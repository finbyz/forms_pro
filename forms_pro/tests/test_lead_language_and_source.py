"""
A Lead form keeps the language it sets itself (FB-14) and records where the
visitor came from in the Lead's Source and Campaign fields (FB-25).
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from forms_pro.api.submission.endpoints import submit_form_response
from forms_pro.services.publishing.compiler import FormCompiler
from forms_pro.tests.factories.form_factory import FormFactory


class TestLeadLanguageAndSource(IntegrationTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        for name in ("verify_captcha", "check_rate_limit"):
            patcher = patch(f"forms_pro.api.submission.endpoints.{name}")
            patcher.start()
            self.addCleanup(patcher.stop)
        self.email = f"forms-pro-{frappe.generate_hash(length=12)}@example.com"

    def _lead_form(self, hidden_language: str | None):
        form = FormFactory.create(target_doctype="Lead")
        fields = [
            ("person_name", "first_name", "Data", 0, None),
            ("person_email", "email_id", "Email", 0, None),
        ]
        if hidden_language:
            fields.append(("language", "language", "Data", 1, hidden_language))
        for fieldname, target, fieldtype, hidden, default in fields:
            form.append(
                "fields",
                {
                    "fieldname": fieldname,
                    "label": fieldname.title(),
                    "fieldtype": fieldtype,
                    "target_field": target,
                    "source_type": "Target Field",
                    "mapping_type": "Direct",
                    "reqd": 0 if hidden else 1,
                    "hidden": hidden,
                    "default": default,
                },
            )
        form.save(ignore_permissions=True)
        FormCompiler(form.name).publish()
        return form

    def _submit(self, form, metadata):
        return submit_form_response(
            form.name,
            [
                {"fieldname": "person_email", "value": self.email},
                {"fieldname": "person_name", "value": "Mario"},
            ],
            metadata=metadata,
        )

    def _lead(self, submission):
        return frappe.get_doc("Lead", frappe.db.get_value("FP Form Submission", submission, "target_name"))

    def test_hidden_language_is_not_replaced_by_the_page_language(self):
        form = self._lead_form(hidden_language="de")
        with patch.object(frappe.db, "commit"):
            lead = self._lead(self._submit(form, {"language": "en"}))
        self.assertEqual(lead.language, "de")

    def test_page_language_fills_the_lead_when_the_form_sets_none(self):
        form = self._lead_form(hidden_language=None)
        with patch.object(frappe.db, "commit"):
            lead = self._lead(self._submit(form, {"language": "fr"}))
        self.assertEqual(lead.language, "fr")

    def test_utm_values_fill_source_and_campaign(self):
        form = self._lead_form(hidden_language=None)
        with patch.object(frappe.db, "commit"):
            lead = self._lead(
                self._submit(form, {"utm_source": "newsletter", "utm_campaign": "zz-bipv-2026", "utm_medium": "email"})
            )
        self.assertEqual(lead.utm_source, "newsletter")
        self.assertEqual(lead.utm_campaign, "zz-bipv-2026")
        self.assertEqual(lead.utm_medium, "email")

    def test_utm_value_with_odd_characters_is_cleaned_not_dropped(self):
        form = self._lead_form(hidden_language=None)
        with patch.object(frappe.db, "commit"):
            lead = self._lead(
                self._submit(form, {"utm_source": "zz mail:news", "utm_campaign": "ZZ Stammtisch/2026"})
            )
        self.assertEqual(lead.utm_source, "zz mail-news")
        self.assertEqual(lead.utm_campaign, "ZZ Stammtisch-2026")

    def test_guest_utm_value_links_only_an_existing_record(self):
        form = self._lead_form(hidden_language=None)
        known = f"zz-known-{frappe.generate_hash(length=8)}"
        unknown = f"zz-unknown-{frappe.generate_hash(length=8)}"
        self.addCleanup(frappe.db.delete, "UTM Source", {"name": ("in", (known, unknown))})
        with patch.object(frappe.db, "commit"):
            # A signed-in submission creates the record the guest then links to.
            self._submit(form, {"utm_source": known})
            self.email = f"forms-pro-{frappe.generate_hash(length=12)}@example.com"
            frappe.set_user("Guest")
            try:
                known_submission = self._submit(form, {"utm_source": known})
                self.email = f"forms-pro-{frappe.generate_hash(length=12)}@example.com"
                unknown_submission = self._submit(form, {"utm_source": unknown})
            finally:
                frappe.set_user("Administrator")
            self.assertEqual(self._lead(known_submission).utm_source, known)
            self.assertFalse(frappe.db.exists("UTM Source", unknown))
            self.assertFalse(self._lead(unknown_submission).utm_source)
            # The raw value is kept on the submission.
            raw = frappe.db.get_value("FP Form Submission", unknown_submission, "utm_source")
            self.assertEqual(raw, unknown)
