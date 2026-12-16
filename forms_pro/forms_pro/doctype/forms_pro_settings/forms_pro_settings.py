import frappe
from frappe.model.document import Document


class FormsProSettings(Document):
    def validate(self):
        from forms_pro.services.form_settings import (
            parse_embed_origins,
            validate_stylesheet_url,
            validate_web_url,
        )

        self.allowed_embed_origins = "\n".join(
            parse_embed_origins(self.get("allowed_embed_origins"))
        )

        from forms_pro.services.form_settings import validate_public_form_url

        self.public_form_url = validate_public_form_url(self.get("public_form_url"))

        hosts = [
            h.strip().lower()
            for h in (self.get("allowed_stylesheet_hosts") or "").replace(",", "\n").splitlines()
            if h.strip()
        ]
        self.allowed_stylesheet_hosts = "\n".join(hosts)
        self.default_stylesheet_url = validate_stylesheet_url(
            self.get("default_stylesheet_url"), "Default Stylesheet URL", allowed_hosts=hosts
        )
        self.watermark_url = validate_web_url(self.get("watermark_url"), "Watermark Link")
        self.watermark_label = (self.get("watermark_label") or "").strip()
        if self.get("watermark_enabled") and not self.watermark_label:
            frappe.throw("Enter a watermark label before enabling the watermark.")
        if self.require_captcha_for_public_forms:
            if not self.recaptcha_site_key or not self.recaptcha_secret_key:
                frappe.throw("CAPTCHA is enabled but site key or secret key is missing.")

    def on_update(self):
        frappe.cache.delete_keys("forms_pro_settings:*")
        if hasattr(frappe, "cache"):
            frappe.cache.delete_key("forms_pro_settings:main")
