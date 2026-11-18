import frappe
from frappe.utils import cint
from frappe.core.doctype.navbar_settings.navbar_settings import get_app_logo

from forms_pro.services.form_settings import public_watermark


@frappe.whitelist()
def get_watermark_settings() -> dict:
    return {
        **public_watermark(),
        "can_manage": bool(frappe.has_permission("Forms Pro Settings", "write")),
    }


@frappe.whitelist(methods=["POST"])
def save_watermark_settings(enabled: int, label: str, url: str = "") -> dict:
    frappe.has_permission("Forms Pro Settings", "write", throw=True)
    settings = frappe.get_doc("Forms Pro Settings")
    settings.watermark_enabled = cint(enabled)
    settings.watermark_label = label
    settings.watermark_url = url
    settings.save()
    frappe.clear_document_cache("Forms Pro Settings", "Forms Pro Settings")
    return get_watermark_settings()


@frappe.whitelist(allow_guest=True)  # nosemgrep: frappe-semgrep-rules.rules.security.guest-whitelisted-method
def get_brand_logo() -> str:
    """
    Get the brand logo for the form.

    Returns:
        str: The brand logo of the website or the default app logo if brand logo is not set.
    """
    return str(get_app_logo())


@frappe.whitelist(allow_guest=True)  # nosemgrep: frappe-semgrep-rules.rules.security.guest-whitelisted-method
def get_website_settings() -> dict:
    website_settings = frappe.get_doc("Website Settings")
    form_settings = {
        "disable_sign_up": cint(website_settings.disable_signup),
    }
    return form_settings
