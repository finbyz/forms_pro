"""Files a visitor attaches to an Attach field, a table column or a rich-text
field (FB-17, FB-30).

None of these go through Frappe's own `upload_file`:

* Frappe only lets a guest upload JPG, PNG, GIF, PDF, TXT, CSV and Office
  files, so HEIC, DWG, DXF and ZIP (the client's list) were impossible, while
  nothing per form restricted the rest.
* Form uploads had to be public, so anyone with the link could download them.

Here every upload is checked against the field's own rules (allowed types,
size, number of files), ZIP archives are opened and refused when they carry
executables, a damaged PDF gets a plain message, and the file is stored
**private**, attached to the form until the answer is submitted. On submit the
files move to the submission and the record it created (see
``attach_submitted_files``). A rich-text answer only moves to the submission,
since it embeds the file itself rather than mapping to one of the record's own
fields; reading it back goes through ``api.v1.public.uploads.view_form_file``,
because a private file is never served to a guest at all. Files nobody
submitted are removed after three days (``delete_abandoned_uploads``).
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import zipfile

import frappe
from frappe import _
from frappe.query_builder.functions import Sum
from frappe.utils import add_to_date, now_datetime

from forms_pro.services.field_settings import attach_answers, file_urls, rich_text_file_names, upload_rules

#: Where a pending upload is attached until its answer is submitted.
PENDING_DOCTYPE = "Form"
#: Abandoned uploads older than this are deleted.
ABANDONED_AFTER_HOURS = 72
#: Review M4: bytes one visitor (IP) may upload per hour across all forms, and
#: the total that may wait for a submit on the whole site.
UPLOAD_BYTES_PER_IP_PER_HOUR = 500 * 1024 * 1024
MAX_PENDING_BYTES = 5 * 1024 * 1024 * 1024

#: Never accepted, whatever a form allows, and refused inside a ZIP too.
BLOCKED_EXTENSIONS = {
    "exe", "msi", "bat", "cmd", "com", "scr", "pif", "cpl", "dll", "sys", "ps1", "psm1",
    "vbs", "vbe", "js", "jse", "wsf", "wsh", "hta", "jar", "sh", "app", "apk", "lnk", "reg",
    "html", "htm", "svg", "xhtml", "xml",
}
#: A ZIP that unpacks to more than this is refused (zip bomb).
MAX_ZIP_UNPACKED = 1024 * 1024 * 1024
MAX_ZIP_ENTRIES = 2000

#: The first bytes of formats whose content can be checked cheaply.
_SIGNATURES = {
    "pdf": (b"%PDF",),
    "png": (b"\x89PNG",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
    "gif": (b"GIF87a", b"GIF89a"),
    "webp": (b"RIFF",),
    "webm": (b"\x1a\x45\xdf\xa3",),
    "mp3": (b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"),
    "zip": (b"PK\x03\x04", b"PK\x05\x06"),
}


def extension_of(file_name: str) -> str:
    return os.path.splitext(file_name or "")[1].lstrip(".").lower()


def check_file(file_name: str, content: bytes, rules: dict) -> None:
    """Refuse a file the field does not accept. Messages are written for the visitor."""
    ext = extension_of(file_name)
    allowed = rules["file_types"]
    if not ext or ext in BLOCKED_EXTENSIONS or ext not in allowed:
        frappe.throw(
            _("{0} cannot be uploaded here. Allowed file types: {1}.").format(
                file_name, ", ".join(t.upper() for t in allowed)
            ),
            title=_("File type not allowed"),
        )
    if content[:2] == b"MZ":
        frappe.throw(_("{0} is a program and cannot be uploaded.").format(file_name))
    if len(content) > rules["max_size"]:
        frappe.throw(
            _("{0} is larger than {1} MB.").format(file_name, round(rules["max_size"] / 1048576, 1)),
            title=_("File too large"),
        )
    signatures = _SIGNATURES.get(ext)
    if signatures and not content.startswith(signatures):
        frappe.throw(_("{0} is not a valid {1} file.").format(file_name, ext.upper()))
    if ext == "webp" and content[8:12] != b"WEBP":
        # RIFF alone also starts WAV and AVI files.
        frappe.throw(_("{0} is not a valid {1} file.").format(file_name, ext.upper()))
    if ext in ("mp4", "mov") and content[4:8] != b"ftyp":
        frappe.throw(_("{0} is not a valid {1} file.").format(file_name, ext.upper()))
    if ext == "zip":
        _check_zip(file_name, content)
    if ext == "pdf":
        _check_pdf(file_name, content)
    _virus_scan(file_name, content)


def _check_zip(file_name: str, content: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ZIP_ENTRIES:
                frappe.throw(_("{0} contains too many files.").format(file_name))
            if sum(e.file_size for e in entries) > MAX_ZIP_UNPACKED:
                frappe.throw(_("{0} is too large once unpacked.").format(file_name))
            for entry in entries:
                if entry.flag_bits & 0x1:
                    frappe.throw(_("{0} is password protected. Upload it without a password.").format(file_name))
                inner = extension_of(entry.filename)
                if inner in BLOCKED_EXTENSIONS or inner == "zip" and entry.filename.count("/") > 20:
                    frappe.throw(
                        _("{0} contains {1}, which is not allowed.").format(file_name, os.path.basename(entry.filename))
                    )
    except zipfile.BadZipFile:
        frappe.throw(_("{0} is damaged and cannot be opened. Please check the file and upload it again.").format(file_name))


def _check_pdf(file_name: str, content: bytes) -> None:
    """A damaged PDF used to fail with "pypdf.errors.PdfReadError: startxref not found"."""
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            return
        len(reader.pages)
    except (PyPdfError, ValueError, KeyError, TypeError, OSError):
        frappe.throw(
            _("{0} is damaged and cannot be opened. Please save the PDF again and upload it once more.").format(file_name),
            title=_("Damaged PDF"),
        )


def _virus_scan(file_name: str, content: bytes) -> None:
    """Scan with ClamAV when the server has it (``clamdscan``); see Forms Pro Settings.

    Server configuration this depends on:

    * Install ``clamav-daemon`` (``clamdscan``) or at least ``clamav`` (``clamscan``)
      on the bench host, so one of the two is on the ``PATH`` of the user `bench`
      runs as. ``clamdscan`` talks to the running ``clamd`` daemon and is far
      faster; ``clamscan`` works standalone but loads the virus database on
      every call, which is slow enough to time out on a large file.
    * Keep ``clamd``/``freshclam`` running and the database current (a stale
      database still "passes" a scan).
    * Turn on "Require Virus Scan" in Forms Pro Settings once a scanner is
      confirmed working, so an upload is refused rather than silently let
      through if the scanner later goes missing or starts erroring.

    Without a scanner present, an upload is accepted unscanned when "Require
    Virus Scan" is off -- but that is logged (throttled to avoid flooding the
    Error Log), so it stays visible rather than being mistaken for a clean
    scan; see ``_warn_scan_unavailable``.
    """
    settings = frappe.get_cached_doc("Forms Pro Settings")
    scanner = shutil.which("clamdscan") or shutil.which("clamscan")
    if not scanner:
        if settings.get("require_virus_scan"):
            frappe.log_error("Forms Pro: virus scan required but clamdscan/clamscan is not installed", "Forms Pro uploads")
            frappe.throw(_("Uploads are not available right now. Please try again later."))
        _warn_scan_unavailable()
        return
    try:
        result = subprocess.run(
            [scanner, "--no-summary", "-"], input=content, capture_output=True, timeout=120, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        frappe.log_error(frappe.get_traceback(), "Forms Pro virus scan failed")
        frappe.throw(_("{0} could not be checked for viruses. Please try again later.").format(file_name))
    if result.returncode == 1:
        frappe.log_error(f"{file_name}: {result.stdout.decode(errors='replace')[:500]}", "Forms Pro upload: virus found")
        frappe.throw(_("{0} was refused by the virus scan.").format(file_name))
    if result.returncode not in (0, 1):
        frappe.log_error(result.stderr.decode(errors="replace")[:1000], "Forms Pro virus scan error")
        frappe.throw(_("{0} could not be checked for viruses. Please try again later.").format(file_name))


def _warn_scan_unavailable() -> None:
    """One Error Log entry an hour, not one per upload, while no scanner is installed (FB-30)."""
    cache_key = "forms_pro:virus_scan_unavailable_warned"
    if frappe.cache.get_value(cache_key):
        return
    frappe.cache.set_value(cache_key, 1, expires_in_sec=3600)
    frappe.log_error(
        "Forms Pro: clamdscan/clamscan is not installed, so uploads are being accepted without a virus "
        "scan. Install ClamAV, or turn on 'Require Virus Scan' in Forms Pro Settings to refuse uploads "
        "instead of accepting them unscanned.",
        "Forms Pro uploads: virus scan unavailable",
    )


def save_upload(form, fieldname: str, field, file_name: str, content: bytes):
    """Check and store one upload, private and attached to the form until submit."""
    from forms_pro.services.uploads.guest_files import public_upload_name

    rules = upload_rules(field)
    check_file(file_name, content, rules)
    check_upload_budget(len(content))
    file_doc = frappe.get_doc(
        {
            "doctype": "File",
            "file_name": public_upload_name(os.path.basename(file_name)),
            "attached_to_doctype": PENDING_DOCTYPE,
            "attached_to_name": form.name,
            "attached_to_field": fieldname,
            "folder": "Home/Attachments",
            "is_private": 1,
            "content": content,
        }
    )
    file_doc.flags.ignore_permissions = True
    file_doc.insert(ignore_permissions=True)
    return file_doc


def check_upload_budget(size: int) -> None:
    """Refuse an upload that would let one visitor, or all of them, fill the disk (review M4).

    The per-request limit is not enough on its own: 30 uploads a minute of up
    to 25 MB each, kept for 72 hours before the clean-up, is a lot of disk.
    """
    from forms_pro.services.security.rate_limit import spend

    file = frappe.qb.DocType("File")
    pending = (
        frappe.qb.from_(file)
        .select(Sum(file.file_size))
        .where(
            (file.attached_to_doctype == PENDING_DOCTYPE)
            & file.attached_to_field.isnotnull()
            & (file.is_private == 1)
            & (file.folder == "Home/Attachments")
        )
        .run()
    )
    if int((pending[0][0] if pending else 0) or 0) + size > MAX_PENDING_BYTES:
        frappe.log_error(title="Forms Pro: pending upload space is full", message=f"Refused {size} bytes")
        frappe.throw(_("Uploads are not possible right now. Please try again later."), frappe.PermissionError)

    ip = getattr(frappe.local, "request_ip", None) or "unknown"
    if not spend(f"upload_bytes:{ip}", size, UPLOAD_BYTES_PER_IP_PER_HOUR, window_seconds=3600):
        frappe.throw(_("You have uploaded too much in the last hour. Please try again later."), frappe.PermissionError)


def pending_files(form_name: str, fieldname: str, urls: list[str]) -> list[str]:
    """Which of ``urls`` are uploads waiting for this form field (anything else is refused)."""
    if not urls:
        return []
    pending = frappe.get_all(
        "File",
        filters={
            "file_url": ["in", urls],
            "attached_to_doctype": PENDING_DOCTYPE,
            "attached_to_name": form_name,
            "attached_to_field": fieldname,
        },
        pluck="file_url",
    )
    # A submission edited later keeps the files it was given.
    submitted = frappe.get_all(
        "File",
        filters={"file_url": ["in", urls], "attached_to_doctype": "FP Form Submission"},
        fields=["file_url", "attached_to_name"],
    )
    forms = {
        row.attached_to_name: frappe.db.get_value("FP Form Submission", row.attached_to_name, "form")
        for row in submitted
    }
    return pending + [row.file_url for row in submitted if forms.get(row.attached_to_name) == form_name]


def attach_submitted_files(form_name: str, fields, form_data: dict, submission: str, target_doc=None) -> None:
    """Move a submission's uploads from the form to the submission and its record (FB-17)."""
    for field in fields:
        if field.fieldtype != "Text Editor":
            continue
        names = rich_text_file_names(form_data.get(field.fieldname))
        if not names:
            continue
        # The embedded link proves access (view_form_file checks its own
        # token); only reparent files this form's draft actually holds.
        frappe.db.set_value(
            "File",
            {"name": ["in", names], "attached_to_doctype": PENDING_DOCTYPE, "attached_to_name": form_name},
            {"attached_to_doctype": "FP Form Submission", "attached_to_name": submission},
            update_modified=False,
        )

    for _field, value in attach_answers(fields, form_data):
        urls = file_urls(value)
        if not urls:
            continue
        rows = frappe.get_all(
            "File",
            filters={
                "file_url": ["in", urls],
                "attached_to_doctype": PENDING_DOCTYPE,
                "attached_to_name": form_name,
            },
            fields=["name", "file_url"],
        )
        for row in rows:
            frappe.db.set_value(
                "File",
                row.name,
                {"attached_to_doctype": "FP Form Submission", "attached_to_name": submission},
                update_modified=False,
            )
            already_there = target_doc is not None and frappe.db.exists(
                "File",
                {
                    "file_url": row.file_url,
                    "attached_to_doctype": target_doc.doctype,
                    "attached_to_name": target_doc.name,
                },
            )
            # Review M8: when the record has an Attach column, Frappe's own
            # on_update hook already attached this file; a twin would list it twice.
            if target_doc is not None and not already_there:
                copy = frappe.get_doc("File", row.name)
                twin = frappe.copy_doc(copy)
                twin.update(
                    {
                        "attached_to_doctype": target_doc.doctype,
                        "attached_to_name": target_doc.name,
                        "attached_to_field": None,
                        "file_url": copy.file_url,
                    }
                )
                twin.flags.copy_from_existing_file = True
                twin.flags.ignore_permissions = True
                twin.insert(ignore_permissions=True)


def delete_abandoned_uploads() -> None:
    """Daily: remove visitor uploads that were never submitted (FB-30)."""
    cutoff = add_to_date(now_datetime(), hours=-ABANDONED_AFTER_HOURS)
    candidates = frappe.get_all(
        "File",
        # Only visitor uploads: private, in Attachments, attached to a form field.
        filters={
            "attached_to_doctype": PENDING_DOCTYPE,
            "attached_to_field": ["is", "set"],
            "is_private": 1,
            "folder": "Home/Attachments",
            "creation": ["<", cutoff],
            "is_folder": 0,
        },
        fields=["name", "file_url", "attached_to_name"],
        limit=5000,
    )
    # Review M6: a saved draft keeps its files until it is submitted.
    draft_payloads: dict[str, str] = {}
    for form in {row.attached_to_name for row in candidates}:
        payloads = frappe.get_all(
            "FP Form Submission", filters={"form": form, "status": "Processing"}, pluck="payload"
        )
        draft_payloads[form] = "\n".join(p or "" for p in payloads)
    for row in candidates:
        payload_text = draft_payloads.get(row.attached_to_name, "")
        if row.file_url and row.file_url in payload_text:
            continue
        if row.name and f"fp_file={row.name}" in payload_text:
            continue
        name = row.name
        try:
            frappe.delete_doc("File", name, ignore_permissions=True, force=True)
        except Exception:
            frappe.log_error(frappe.get_traceback(), "Forms Pro: could not delete abandoned upload")
    frappe.db.commit()
