"""Upload endpoint for Attach fields on a public form (FB-17, FB-30)."""

import frappe
from frappe import _

from forms_pro.services.field_settings import upload_rules
from forms_pro.services.uploads.form_files import save_upload


@frappe.whitelist(allow_guest=True, methods=["POST"])  # nosemgrep: frappe-semgrep-rules.rules.security.guest-whitelisted-method
def upload_form_file():
    """
    Store one file for an Attach field of a published form.

    The request carries the form's upload claim (``fp_form``, ``fp_upload_token``,
    ``fp_field``) like Frappe's own upload did, and a ``file`` part. The file
    is checked against the field's rules and stored private; the visitor gets
    back its name, size and URL (the URL is only readable by desk users).
    """
    from forms_pro.services.publishing.published_fields import published_fields
    from forms_pro.services.visitor_language import apply_visitor_language

    # FB-22: a rejected file is explained in the language the visitor reads the form in.
    apply_visitor_language(frappe.form_dict.get("fp_lang"))
    from forms_pro.services.security.upload_claims import assert_upload_claim

    form = assert_upload_claim()
    fieldname = (frappe.form_dict.get("fp_field") or "").strip()
    field = next(
        (f for f in published_fields(form) if f.fieldname == fieldname and f.fieldtype == "Attach"), None
    )
    if field is None:
        frappe.throw(_("This upload is not attached to a form you can fill in. Reload the form and try again."), frappe.PermissionError)

    upload = frappe.request.files.get("file") if frappe.request else None
    if not upload or not upload.filename:
        frappe.throw(_("Choose a file to upload."))

    rules = upload_rules(field)
    content = upload.stream.read(rules["max_size"] + 1)
    file_doc = save_upload(form, fieldname, field, upload.filename, content)
    return {
        "name": file_doc.name,
        "file_name": file_doc.file_name,
        "file_size": file_doc.file_size,
        "file_url": file_doc.file_url,
        "is_private": 1,
    }
