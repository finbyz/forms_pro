"""Saved form themes (FB-21).

Themes used to live in the author's browser only. They are now FP Form Theme
records, shared by everyone who builds forms, and a theme marked "Default for
New Forms" is applied to every new form.
"""

import json

import frappe
from frappe import _

_LIST_FIELDS = ["name", "theme_name", "theme_json", "is_default", "owner", "modified"]


def _tokens(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw or "{}")
    except (TypeError, ValueError):
        frappe.throw(_("The theme is not valid JSON."))
    if not isinstance(value, dict):
        frappe.throw(_("The theme is not valid JSON."))
    return value


@frappe.whitelist()
def list_themes():
    frappe.has_permission("FP Form Theme", ptype="read", throw=True)
    return frappe.get_all("FP Form Theme", fields=_LIST_FIELDS, order_by="is_default desc, modified desc")


@frappe.whitelist()
def get_theme(theme_name):
    frappe.has_permission("FP Form Theme", ptype="read", doc=theme_name, throw=True)
    return frappe.get_doc("FP Form Theme", theme_name).as_dict()


@frappe.whitelist(methods=["POST"])
def save_theme(theme_name: str, theme_json, is_default: int | None = None):
    """Create or update a theme by name from the Design tab's tokens.

    ``is_default`` left out keeps the theme's current flag: saving over the
    default theme used to clear it, so new forms quietly lost their theme.
    """
    theme_name = (theme_name or "").strip()
    if not theme_name:
        frappe.throw(_("Enter a theme name."))
    tokens = _tokens(theme_json)
    if frappe.db.exists("FP Form Theme", theme_name):
        doc = frappe.get_doc("FP Form Theme", theme_name)
        doc.check_permission("write")
    else:
        frappe.has_permission("FP Form Theme", ptype="create", throw=True)
        doc = frappe.new_doc("FP Form Theme")
        doc.theme_name = theme_name
    doc.theme_json = json.dumps(tokens)
    # Keep the classic columns in step, so the desk list stays readable.
    doc.font_family = tokens.get("fontFamily") or doc.font_family or "Inter"
    doc.primary_color = tokens.get("primaryColor") or doc.primary_color
    doc.background_color = tokens.get("backgroundColor") or doc.background_color
    if is_default is not None:
        doc.is_default = 1 if frappe.utils.cint(is_default) else 0
    doc.save()
    if doc.is_default:
        _clear_other_defaults(doc.name)
    return doc.as_dict()


@frappe.whitelist(methods=["POST"])
def delete_theme(theme_name: str):
    frappe.has_permission("FP Form Theme", ptype="delete", doc=theme_name, throw=True)
    frappe.delete_doc("FP Form Theme", theme_name)
    return {"deleted": theme_name}


@frappe.whitelist(methods=["POST"])
def set_default_theme(theme_name: str | None = None):
    """Make one theme the default for new forms, or clear the default."""
    if theme_name:
        doc = frappe.get_doc("FP Form Theme", theme_name)
        doc.check_permission("write")
        doc.db_set("is_default", 1)
        _clear_other_defaults(theme_name)
    else:
        for name in frappe.get_all("FP Form Theme", filters={"is_default": 1}, pluck="name"):
            frappe.get_doc("FP Form Theme", name).check_permission("write")
            frappe.db.set_value("FP Form Theme", name, "is_default", 0)
    return {"default": theme_name}


def _clear_other_defaults(keep: str) -> None:
    for name in frappe.get_all("FP Form Theme", filters={"is_default": 1, "name": ["!=", keep]}, pluck="name"):
        frappe.db.set_value("FP Form Theme", name, "is_default", 0)


def default_theme() -> tuple[str, str] | None:
    """(name, tokens JSON) of the default theme for new forms, if any."""
    row = frappe.db.get_value("FP Form Theme", {"is_default": 1}, ["name", "theme_json"], as_dict=True)
    if row and row.theme_json:
        return row.name, row.theme_json
    return None
