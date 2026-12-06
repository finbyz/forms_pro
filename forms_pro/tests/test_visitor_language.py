"""Messages made on the server follow the visitor's language (FB-22)."""

import frappe
from frappe import _
from frappe.tests import IntegrationTestCase

from forms_pro.services.visitor_language import apply_visitor_language, normalise, translated_label


class TestVisitorLanguage(IntegrationTestCase):
	def tearDown(self):
		frappe.local.lang = "en"
		frappe.local.fp_visitor_lang = None

	def test_normalise_accepts_only_supported_languages(self):
		self.assertEqual(normalise("DE-ch"), "de")
		self.assertIsNone(normalise("xx"))
		self.assertIsNone(normalise(None))

	def test_unknown_language_changes_nothing(self):
		frappe.local.lang = "en"
		self.assertIsNone(apply_visitor_language("zz"))
		self.assertEqual(frappe.local.lang, "en")

	def test_rejected_file_message_is_translated(self):
		for code, expected in (("de", "Datei zu gross"), ("fr", "Fichier trop volumineux"), ("it", "File troppo grande")):
			apply_visitor_language(code)
			self.assertEqual(_("File too large"), expected)
		apply_visitor_language("en")
		self.assertEqual(_("File too large"), "File too large")

	def test_label_uses_field_translation_else_default(self):
		field = frappe._dict(
			label="Email", fieldname="email", field_settings='{"translations": {"fr": {"label": "Courriel"}}}'
		)
		apply_visitor_language("fr")
		self.assertEqual(translated_label(field), "Courriel")
		apply_visitor_language("de")
		self.assertEqual(translated_label(field), "Email")
