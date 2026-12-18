"""
Who gets through the reCAPTCHA check (Chapter 17, FB-29).

The check applies to every visitor, signed in or not. Bots are refused when the
token is missing, invalid, scored low, or when the keys are not set up.
"""

from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import IntegrationTestCase

from forms_pro.api.submission.endpoints import submit_form_response
from forms_pro.api.v1.public.security import SubmissionRefused, verify_captcha
from forms_pro.services.publishing.compiler import FormCompiler
from forms_pro.services.security import captcha
from forms_pro.tests.factories.form_factory import FormFactory


def _google(success=True, score=0.9, action="submit"):
    response = MagicMock()
    response.json.return_value = {"success": success, "score": score, "action": action}
    return patch.object(captcha.requests, "post", return_value=response)


class TestCaptchaGate(IntegrationTestCase):
    def setUp(self):
        for name, value in (("get_secret_key", "secret"), ("get_threshold", 0.5)):
            patcher = patch.object(captcha, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(captcha, "is_enabled", return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        frappe.set_user("Administrator")

    def test_visitor_with_a_good_score_passes(self):
        frappe.set_user("Guest")
        with _google(score=0.9):
            self.assertEqual(verify_captcha("token"), 0.9)

    def test_signed_in_user_is_checked_too(self):
        frappe.set_user("Administrator")
        with self.assertRaises(frappe.PermissionError):
            verify_captcha(None)

    def test_missing_token_is_refused(self):
        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            verify_captcha(None)

    def test_rejected_token_is_refused(self):
        frappe.set_user("Guest")
        with _google(success=False), self.assertRaises(frappe.PermissionError):
            verify_captcha("token")

    def test_low_score_is_refused_as_a_bot(self):
        frappe.set_user("Guest")
        with _google(score=0.1), self.assertRaises(frappe.PermissionError):
            verify_captcha("token")

    def test_token_made_for_another_action_is_refused(self):
        frappe.set_user("Guest")
        with _google(action="login"), self.assertRaises(frappe.PermissionError):
            verify_captcha("token")

    def test_unreachable_google_is_not_a_free_pass(self):
        frappe.set_user("Guest")
        with patch.object(captcha.requests, "post", side_effect=OSError("down")):
            with self.assertRaises(frappe.PermissionError):
                verify_captcha("token")

    def test_refused_submission_is_a_403_without_an_error_log(self):
        form = FormFactory.create()
        FormCompiler(form.name).publish()
        self.addCleanup(frappe.delete_doc, "Form", form.name, force=True, ignore_permissions=True)
        failures = {"method": f"Forms Pro: submission failed for {form.name}"}
        before = frappe.db.count("Error Log", failures)
        frappe.set_user("Guest")
        with patch("forms_pro.api.submission.endpoints.check_rate_limit"):
            with self.assertRaises(SubmissionRefused) as raised:
                submit_form_response(form.name, [], captcha_token=None)
        frappe.set_user("Administrator")
        self.assertEqual(raised.exception.http_status_code, 403)
        self.assertEqual(str(raised.exception), "CAPTCHA token is missing.")
        self.assertEqual(frappe.db.count("Error Log", failures), before)
        # Frappe's request handler writes no snapshot for it either.
        from frappe.utils import error

        with patch.object(error, "log_error") as log_error:
            error.log_error_snapshot(raised.exception)
        log_error.assert_not_called()

    def test_missing_key_is_still_logged_once_an_hour(self):
        frappe.cache.delete_value("forms_pro:captcha_missing_key_logged")
        self.addCleanup(frappe.cache.delete_value, "forms_pro:captcha_missing_key_logged")
        frappe.set_user("Guest")
        with patch.object(captcha, "get_secret_key", return_value=None), patch.object(
            captcha.frappe, "log_error"
        ) as log_error:
            for _attempt in range(2):
                with self.assertRaises(SubmissionRefused) as raised:
                    verify_captcha("token")
        self.assertEqual(str(raised.exception), "CAPTCHA is not configured correctly.")
        log_error.assert_called_once()

    def test_check_is_skipped_only_when_switched_off(self):
        with patch.object(captcha, "is_enabled", return_value=False):
            self.assertIsNone(verify_captcha(None))


class TestCaptchaSecret(IntegrationTestCase):
    def tearDown(self):
        frappe.set_user("Administrator")

    def test_undecryptable_secret_fails_closed_with_a_plain_message(self):
        settings = MagicMock()
        settings.get_password.side_effect = Exception("Failed to decrypt key ... site_config.json")
        frappe.set_user("Guest")
        with patch.object(captcha, "get_settings", return_value=settings), patch.object(
            captcha, "is_enabled", return_value=True
        ):
            with self.assertRaises(frappe.PermissionError) as raised:
                verify_captcha("token")
        self.assertNotIn("decrypt", str(raised.exception))
        self.assertNotIn("site_config", str(raised.exception))
