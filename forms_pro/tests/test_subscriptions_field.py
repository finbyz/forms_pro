"""
The "Subscriptions (opt-in)" element (Chapter 17, FB-28).

Each ticked mailing type is stored in the Compliance Center. Whether the person
must confirm by e-mail is the mailing type's own "Double opt-in" setting. An
unticked box stores nothing: a plain newsletter checkbox is not a consent.
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from forms_pro.api.submission.endpoints import submit_form_response
from forms_pro.services.publishing.compiler import FormCompiler
from forms_pro.tests.factories.form_factory import FormFactory


def _topic(name: str, double_opt_in: int):
    frappe.get_doc(
        {
            "doctype": "Subscription Topic",
            "topic_name": name,
            "category": "Mailing Type",
            "double_opt_in": double_opt_in,
        }
    ).insert(ignore_permissions=True)


class TestSubscriptionsField(IntegrationTestCase):
    def setUp(self):
        if "finbyzreach" not in frappe.get_installed_apps():
            self.skipTest("finbyzreach is not installed")
        frappe.set_user("Administrator")
        for name in ("verify_captcha", "check_rate_limit"):
            patcher = patch(f"forms_pro.api.submission.endpoints.{name}")
            patcher.start()
            self.addCleanup(patcher.stop)
        suffix = frappe.generate_hash(length=6)
        self.direct, self.confirmed = f"ZZ Direct {suffix}", f"ZZ Confirmed {suffix}"
        _topic(self.direct, 0)
        _topic(self.confirmed, 1)
        self.email = f"forms-pro-{frappe.generate_hash(length=12)}@example.com"

        self.form = FormFactory.create(target_doctype="Lead")
        for fieldname, label, fieldtype, target, options in (
            ("person_name", "Name", "Data", "first_name", None),
            ("person_email", "E-mail", "Email", "email_id", None),
            ("news", "Newsletter", "Subscriptions", None, f"{self.direct}\n{self.confirmed}"),
        ):
            self.form.append(
                "fields",
                {
                    "fieldname": fieldname,
                    "label": label,
                    "fieldtype": fieldtype,
                    "target_field": target,
                    "source_type": "Target Field" if target else "Form Field",
                    "mapping_type": "Direct",
                    "reqd": 1 if target else 0,
                    "options": options,
                },
            )
        self.form.save(ignore_permissions=True)
        FormCompiler(self.form.name).publish()

    def _submit(self, ticked):
        with patch.object(frappe.db, "commit"):
            return submit_form_response(
                self.form.name,
                [
                    {"fieldname": "person_name", "value": "Mario"},
                    {"fieldname": "person_email", "value": self.email},
                    {"fieldname": "news", "value": ticked},
                ],
            )

    def _status(self, topic):
        return frappe.db.get_value(
            "Email Subscription Preference", {"email": self.email, "subscription_topic": topic}, "status"
        )

    def test_ticked_types_follow_their_own_double_opt_in(self):
        self._submit([self.direct, self.confirmed])
        self.assertEqual(self._status(self.direct), "Subscribed")
        self.assertEqual(self._status(self.confirmed), "Pending")
        confirmations = frappe.get_all(
            "Email Queue Recipient", filters={"recipient": self.email}, pluck="parent"
        )
        self.assertEqual(len(set(confirmations)), 1, "one confirmation e-mail for every type that needs it")

    def test_unticked_box_stores_no_consent(self):
        self._submit([])
        self.assertIsNone(self._status(self.direct))
        self.assertIsNone(self._status(self.confirmed))

    def test_only_offered_types_are_stored(self):
        self._submit(["Not a type on this form"])
        self.assertIsNone(
            frappe.db.get_value("Email Subscription Preference", {"email": self.email}, "name")
        )

    def test_consent_source_names_the_form(self):
        self._submit([self.direct])
        source = frappe.db.get_value(
            "Email Subscription Preference",
            {"email": self.email, "subscription_topic": self.direct},
            "consent_source",
        )
        self.assertIn(self.form.title, source)
