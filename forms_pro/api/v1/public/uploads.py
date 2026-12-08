"""Upload endpoints for Attach and rich-text fields on a public form (FB-17, FB-30)."""

import hashlib
import hmac

import frappe
from frappe import _

from forms_pro.services.field_settings import table_attach_columns, upload_rules
from forms_pro.services.uploads.form_files import PENDING_DOCTYPE, save_upload


def _file_fields(fields) -> list:
    """Every field (or table column) of a form an upload may be stored under."""
    candidates = [f for f in fields if f.fieldtype in ("Attach", "Text Editor")]
    candidates += [column for f in fields for column in table_attach_columns(f)]
    return candidates


def _view_token(file_name: str) -> str:
    """A capability token tied to one File's own name, not a session or a login.

    Unlike the form's upload claim (``upload_claims.issue``), this does not
    expire: it is embedded in the rich-text answer itself once the visitor
    submits, and has to keep resolving for whoever is allowed to read that
    answer afterwards (see ``view_form_file``).
    """
    from frappe.utils.password import get_encryption_key

    key = get_encryption_key().encode()
    return hmac.new(key, f"forms-pro-file-view:{file_name}".encode(), hashlib.sha256).hexdigest()[:32]


def view_url(file_name: str) -> str:
    """The address a rich-text answer embeds for one of its uploads (FB-30)."""
    import urllib.parse

    query = urllib.parse.urlencode({"fp_file": file_name, "fp_token": _view_token(file_name)})
    return f"/api/method/forms_pro.api.v1.public.uploads.view_form_file?{query}"


@frappe.whitelist(allow_guest=True, methods=["POST"])  # nosemgrep: frappe-semgrep-rules.rules.security.guest-whitelisted-method
def upload_form_file():
    """
    Store one file for an Attach field, a table's Attach column, or a rich-text
    field of a published form.

    The request carries the form's upload claim (``fp_form``, ``fp_upload_token``,
    ``fp_field``) like Frappe's own upload did, and a ``file`` part. The file
    is checked against the field's rules and stored private. An Attach answer
    gets back the file's own (private) URL -- only a desk user can read it,
    which is all an Attach field needs (FB-30). A rich-text answer embeds the
    file itself, which a private file never serves to a guest at all, so it
    gets back a capability URL through ``view_form_file`` instead.
    """
    from forms_pro.services.publishing.published_fields import published_fields
    from forms_pro.services.visitor_language import apply_visitor_language

    # FB-22: a rejected file is explained in the language the visitor reads the form in.
    apply_visitor_language(frappe.form_dict.get("fp_lang"))
    from forms_pro.services.security.upload_claims import assert_upload_claim

    form = assert_upload_claim()
    fieldname = (frappe.form_dict.get("fp_field") or "").strip()
    fields = published_fields(form)
    field = next((f for f in _file_fields(fields) if f.fieldname == fieldname), None)
    if field is None:
        frappe.throw(_("This upload is not attached to a form you can fill in. Reload the form and try again."), frappe.PermissionError)

    upload = frappe.request.files.get("file") if frappe.request else None
    if not upload or not upload.filename:
        frappe.throw(_("Choose a file to upload."))

    rules = upload_rules(field)
    content = upload.stream.read(rules["max_size"] + 1)
    file_doc = save_upload(form, fieldname, field, upload.filename, content)
    file_url = view_url(file_doc.name) if field.fieldtype == "Text Editor" else file_doc.file_url
    return {
        "name": file_doc.name,
        "file_name": file_doc.file_name,
        "file_size": file_doc.file_size,
        "file_url": file_url,
        "is_private": 1,
    }


_INLINE_MEDIA_EXTENSIONS = frozenset({"png", "jpg", "jpeg", "gif", "webp", "mp4", "webm", "mov", "mp3"})


@frappe.whitelist(allow_guest=True, methods=["GET"])  # nosemgrep: frappe-semgrep-rules.rules.security.guest-whitelisted-method
def view_form_file():
    """
    Stream back one visitor upload embedded in a rich-text answer (FB-30).

    Frappe refuses a private file to a guest outright (see
    ``services.uploads.guest_files``), so the inline preview and the embed in
    the saved answer both go through here instead of ``/private/files/...``.
    Proof of access is a token tied to this one file's own name -- not a form's
    upload claim, which expires, or a session, which a visitor filling in a
    public form does not have.
    """
    from forms_pro.services.security.rate_limit import check

    ip = getattr(frappe.local, "request_ip", None) or "unknown"
    if not check(f"view:{ip}", max_requests=120, window_seconds=60):
        frappe.throw(_("Too many requests. Please try again later."), frappe.PermissionError)

    file_name = (frappe.form_dict.get("fp_file") or "").strip()
    token = (frappe.form_dict.get("fp_token") or "").strip()
    not_found = _("File not found.")
    if not file_name or not hmac.compare_digest(token.encode("utf-8"), _view_token(file_name).encode("utf-8")):
        frappe.throw(not_found, frappe.PermissionError)

    if not frappe.db.exists("File", file_name):
        frappe.throw(not_found, frappe.PermissionError)
    file_doc = frappe.get_doc("File", file_name)
    if not file_doc.is_private or file_doc.attached_to_doctype not in (PENDING_DOCTYPE, "FP Form Submission"):
        frappe.throw(not_found, frappe.PermissionError)

    ext = (file_doc.file_name or "").rsplit(".", 1)[-1].lower() if "." in (file_doc.file_name or "") else ""
    frappe.local.response.filename = file_doc.file_name
    frappe.local.response.filecontent = file_doc.get_content()
    frappe.local.response.type = "download"
    # An <img>/<video> embed, and the fallback link media_links.py adds for the
    # desk, both want to display the file, not save it to disk.
    frappe.local.response.display_content_as = "inline" if ext in _INLINE_MEDIA_EXTENSIONS else "attachment"
