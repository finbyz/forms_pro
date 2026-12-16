import json
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from werkzeug.datastructures import Headers

from forms_pro.api.submission.endpoints import submit_form_response
from forms_pro.api.v1.public.embed import get_embed_script
from forms_pro.services.form_settings import frame_ancestors_policy, parse_embed_origins
from forms_pro.services.publishing.compiler import FormCompiler
from forms_pro.tests.factories.form_factory import FormFactory
from forms_pro.www.forms import get_context


class TestAllowedEmbedOrigins(FrappeTestCase):
    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.clear_document_cache("Forms Pro Settings", "Forms Pro Settings")

    def test_parse_embed_origins_normalizes_domains_and_deduplicates(self):
        raw = "\n".join([
            "megasol.ch",
            "https://solarcolor.ch/",
            "HTTPS://SOLARAPP.CH",
            "bipvdesigner.ch, store.megasol.ch",
            "https://megasol.ch",
            "https://*.megasol.ch",
            "http://localhost:3000",
        ])
        self.assertEqual(
            parse_embed_origins(raw),
            [
                "https://megasol.ch",
                "https://solarcolor.ch",
                "https://solarapp.ch",
                "https://bipvdesigner.ch",
                "https://store.megasol.ch",
                "https://*.megasol.ch",
                "http://localhost:3000",
            ],
        )

    def test_parse_embed_origins_rejects_unsafe_entries(self):
        bad_entries = [
            "http://megasol.ch",
            "javascript:alert(1)",
            "https://megasol.ch/forms",
            "https://megasol.ch?a=1",
            "https://user:pass@megasol.ch",
            "https://megasol.ch; script-src *",
            "https://*",
            "https://megasol.ch:",
        ]
        for entry in bad_entries:
            with self.subTest(entry=entry):
                with self.assertRaises(frappe.ValidationError):
                    parse_embed_origins(entry)

    def test_settings_and_forms_page_enforce_allowed_embed_origins(self):
        settings = frappe.get_doc("Forms Pro Settings")
        settings.allowed_embed_origins = (
            "megasol.ch\nsolarcolor.ch\nsolarapp.ch\nbipvdesigner.ch\nstore.megasol.ch"
        )
        settings.save(ignore_permissions=True)

        expected = (
            "frame-ancestors 'self' https://megasol.ch https://solarcolor.ch "
            "https://solarapp.ch https://bipvdesigner.ch https://store.megasol.ch"
        )
        self.assertEqual(frame_ancestors_policy(), expected)

        headers = Headers()
        with patch.object(frappe.local, "response_headers", headers, create=True), patch.object(
            frappe.local, "request", SimpleNamespace(path="/forms/p/solar-quote"), create=True
        ):
            get_context(frappe._dict())
        self.assertEqual(headers.get("Content-Security-Policy"), expected)
        # ALLOWALL is not a valid X-Frame-Options value; frame-ancestors alone decides.
        self.assertIsNone(headers.get("X-Frame-Options"))

        edit_headers = Headers()
        with patch.object(frappe.local, "response_headers", edit_headers, create=True), patch.object(
            frappe.local, "request", SimpleNamespace(path="/forms/edit-form/FORM-1"), create=True
        ):
            get_context(frappe._dict())
        self.assertIsNone(edit_headers.get("Content-Security-Policy"))

    def test_empty_allowed_embed_origins_keeps_wildcard_fallback(self):
        settings = frappe.get_doc("Forms Pro Settings")
        settings.allowed_embed_origins = ""
        settings.save(ignore_permissions=True)
        self.assertEqual(frame_ancestors_policy(), "frame-ancestors *")


class TestEmbedScriptAndTracking(FrappeTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        for name in ("verify_captcha", "check_rate_limit"):
            patcher = patch(f"forms_pro.api.submission.endpoints.{name}")
            patcher.start()
            self.addCleanup(patcher.stop)

        self.form = FormFactory.create(target_doctype="Lead")
        self.form.append(
            "fields",
            {
                "fieldname": "person_email",
                "label": "Email",
                "fieldtype": "Email",
                "target_field": "email_id",
                "source_type": "Target Field",
                "mapping_type": "Direct",
                "reqd": 1,
            },
        )
        self.form.save(ignore_permissions=True)
        FormCompiler(self.form.name).publish()
        self.form.reload()

    def tearDown(self):
        frappe.set_user("Administrator")

    def test_embed_script_forwards_page_url_and_utm_parameters(self):
        resp = get_embed_script()
        body = resp.get_data(as_text=True)
        self.assertEqual(resp.mimetype, "application/javascript")
        self.assertIn("page_url", body)
        self.assertIn("utm_", body)
        self.assertIn("gclid", body)
        self.assertIn("URLSearchParams", body)

    def test_submit_form_response_persists_page_url_and_utm_metadata(self):
        long_url = (
            "https://www.megasol.ch/de/produkte/bipv-solarmodule/solarcolor-fassadenmodule/"
            "anfrage-fuer-architekten-und-installateure?utm_source=google&utm_medium=cpc"
            "&utm_campaign=bipv_2026&utm_term=solar_facade&utm_content=hero_banner&gclid=Cj0KCQ"
        )
        self.assertGreater(len(long_url), 140)
        email = f"embed-{frappe.generate_hash(length=10)}@example.com"
        submission_id = submit_form_response(
            self.form.name,
            [{"fieldname": "person_email", "value": email}],
            metadata={
                "source_url": long_url,
                "referrer": "https://www.google.com/search?q=megasol+bipv",
                "utm_source": "google",
                "utm_medium": "cpc",
                "utm_campaign": "bipv_2026",
                "utm_term": "solar_facade",
                "utm_content": "hero_banner",
                "gclid": "Cj0KCQ",
                "unexpected_key": "ignored",
            },
        )
        doc = frappe.get_doc("FP Form Submission", submission_id)
        self.assertEqual(doc.source_url, long_url)
        self.assertEqual(doc.referrer, "https://www.google.com/search?q=megasol+bipv")
        self.assertEqual(doc.utm_source, "google")
        self.assertEqual(doc.utm_medium, "cpc")
        self.assertEqual(doc.utm_campaign, "bipv_2026")
        self.assertEqual(doc.utm_term, "solar_facade")
        self.assertEqual(doc.utm_content, "hero_banner")
        self.assertEqual(doc.gclid, "Cj0KCQ")

    def test_submit_form_response_rejects_unsafe_urls_and_accepts_json_metadata(self):
        email = f"embed-{frappe.generate_hash(length=10)}@example.com"
        submission_id = submit_form_response(
            self.form.name,
            [{"fieldname": "person_email", "value": email}],
            metadata=json.dumps({
                "page_url": "javascript:alert(1)",
                "referrer": "data:text/html,evil",
                "utm_source": "newsletter",
            }),
        )
        doc = frappe.get_doc("FP Form Submission", submission_id)
        self.assertFalse(doc.source_url)
        self.assertFalse(doc.referrer)
        self.assertEqual(doc.utm_source, "newsletter")
