from urllib.parse import urlsplit

import frappe
from frappe import _
from frappe.utils import cint


def validate_web_url(value, label):
    value = (value or "").strip()
    if not value:
        return ""
    try:
        parsed = urlsplit(value)
        valid = (
            parsed.scheme.lower() in ("http", "https")
            and parsed.hostname
            and not parsed.username
            and not parsed.password
            and not any(character.isspace() for character in value)
        )
        parsed.port
    except ValueError:
        valid = False
    if not valid:
        frappe.throw(_("{0} must be a complete http:// or https:// address.").format(label))
    return value


def public_watermark():
    settings = frappe.get_cached_doc("Forms Pro Settings")
    label = (settings.get("watermark_label") or "").strip()
    url = (settings.get("watermark_url") or "").strip()
    try:
        url = validate_web_url(url, _("Watermark Link"))
    except frappe.ValidationError:
        url = ""
    return {
        "enabled": bool(cint(settings.get("watermark_enabled")) and label),
        "label": label,
        "url": url,
    }


def _allowed_stylesheet_hosts():
    settings = frappe.get_cached_doc("Forms Pro Settings")
    raw = settings.get("allowed_stylesheet_hosts") or ""
    return {h.strip().lower() for h in raw.replace(",", "\n").splitlines() if h.strip()}


def validate_stylesheet_url(value, label=None, allowed_hosts=None):
    """
    A stylesheet loads into a public page, so it is held to a stricter rule than
    other links: https only, and when Forms Pro Settings lists allowed hosts,
    only those hosts. A third-party sheet can restyle the page or read values
    through attribute selectors.
    """
    label = label or _("Stylesheet URL")
    value = validate_web_url(value, label)
    if not value:
        return ""
    parsed = urlsplit(value)
    if parsed.scheme.lower() != "https":
        frappe.throw(_("{0} must start with https://.").format(label))
    allowed = set(allowed_hosts) if allowed_hosts is not None else _allowed_stylesheet_hosts()
    if allowed and parsed.hostname.lower() not in allowed:
        frappe.throw(
            _("{0} must be on one of these hosts: {1}.").format(label, ", ".join(sorted(allowed)))
        )
    return value


def public_stylesheet_url(form_url=None):
    """The stylesheet a visitor gets: the form's own, else the site default. Re-checked on every read."""
    settings = frappe.get_cached_doc("Forms Pro Settings")
    for candidate in (form_url, settings.get("default_stylesheet_url")):
        try:
            url = validate_stylesheet_url(candidate)
        except frappe.ValidationError:
            frappe.clear_last_message()
            continue
        if url:
            return url
    return ""
