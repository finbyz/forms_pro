"""
The visitor's language for messages made on the server (FB-22).

The page translates its own texts, but a message raised on the server (a
rejected file, a missing answer) used the site language. The page sends the
language it shows; this makes the request answer in it.
"""

from __future__ import annotations

import frappe

SUPPORTED_LANGUAGES = ("de", "fr", "it", "en")


def normalise(raw) -> str | None:
	code = str(raw or "").strip().lower()[:2]
	return code if code in SUPPORTED_LANGUAGES else None


def apply_visitor_language(raw) -> str | None:
	"""Answer this request in the visitor's language. Unknown codes change nothing."""
	code = normalise(raw)
	if not code:
		return None
	frappe.local.lang = code
	frappe.local.fp_visitor_lang = code
	return code


def translated_label(field) -> str:
	"""A field's label in the visitor's language, else as written."""
	label = getattr(field, "label", None) or getattr(field, "fieldname", "") or ""
	code = getattr(frappe.local, "fp_visitor_lang", None)
	if not code:
		return label
	from forms_pro.services.field_settings import settings_of

	try:
		text = ((settings_of(field).get("translations") or {}).get(code) or {}).get("label")
	except Exception:
		text = None
	return text or label
