"""The address share links and embed codes start with (FB-04, Chapter 17)."""

from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import IntegrationTestCase

from forms_pro.services import form_settings
from forms_pro.services.form_settings import public_form_base_url, validate_public_form_url


class TestPublicFormAddress(IntegrationTestCase):
    def test_plain_https_address_is_kept(self):
        self.assertEqual(validate_public_form_url("https://forms.megasol.ch"), "https://forms.megasol.ch")

    def test_trailing_slash_and_case_are_cleaned(self):
        self.assertEqual(validate_public_form_url(" HTTPS://Forms.Megasol.CH/ "), "https://forms.megasol.ch")

    def test_empty_means_the_site_own_address(self):
        self.assertEqual(validate_public_form_url(""), "")
        self.assertEqual(validate_public_form_url(None), "")

    def test_a_path_is_refused(self):
        with self.assertRaises(frappe.ValidationError):
            validate_public_form_url("https://forms.megasol.ch/forms/p")

    def test_plain_http_is_refused_except_locally(self):
        with self.assertRaises(frappe.ValidationError):
            validate_public_form_url("http://forms.megasol.ch")
        self.assertEqual(validate_public_form_url("http://localhost:8000"), "http://localhost:8000")

    def test_not_an_address_is_refused(self):
        for bad in ("forms.megasol.ch", "javascript:alert(1)", "https://user:pw@forms.megasol.ch"):
            with self.assertRaises(frappe.ValidationError, msg=bad):
                validate_public_form_url(bad)

    def test_base_url_uses_the_setting_else_the_site(self):
        settings = MagicMock()
        settings.get.return_value = "https://forms.megasol.ch"
        with patch.object(form_settings.frappe, "get_cached_doc", return_value=settings):
            self.assertEqual(public_form_base_url(), "https://forms.megasol.ch")
        settings.get.return_value = ""
        with patch.object(form_settings.frappe, "get_cached_doc", return_value=settings):
            self.assertEqual(public_form_base_url(), frappe.utils.get_url())
