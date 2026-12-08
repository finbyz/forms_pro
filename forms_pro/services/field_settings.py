"""Per-field settings kept in `Form Field.field_settings` (JSON).

One JSON column carries the options that only some field types need, so the
Form Field table does not grow a column per feature:

- ``help_style``    {"color", "size", "font"} for the help text (FB-16)
- ``upload``        {"file_types": [...], "max_size_mb", "max_files"} (FB-17)
- ``consent``       {"link_text", "link_url"} for a Consent checkbox (FB-18)
- ``value_map``     {"answer option": "target value"} (FB-12)
- ``update_rule``   "Add", "Fill if empty" or "Overwrite" (FB-23)
- ``translations``  {"de": {"label", "description", "placeholder", "options", "link_text"}} (FB-22)

``rich_text_file_names`` picks a visitor's uploads back out of a Text Editor
answer's HTML, so they can be moved to the submission on submit the same way
an Attach field's files are (FB-30; see ``forms_pro.api.v1.public.uploads``).

``value_map`` and ``update_rule`` decide where answers go, so they are kept
from visitors like the rest of the mapping (see ``public_settings``).
"""

from __future__ import annotations

import json
import re
from typing import Any

#: A rich-text answer embeds a visitor's upload as a link to
#: ``view_form_file`` (FB-30), carrying the File's own name in ``fp_file``.
_RICH_TEXT_FILE_RE = re.compile(r"(?:[?&]|&amp;)fp_file=([A-Za-z0-9._%-]+)")

UPDATE_ADD = "Add"
UPDATE_FILL_EMPTY = "Fill if empty"
UPDATE_OVERWRITE = "Overwrite"
UPDATE_RULES = (UPDATE_ADD, UPDATE_FILL_EMPTY, UPDATE_OVERWRITE)

#: Keys that describe where an answer goes; never sent to a visitor.
PRIVATE_KEYS = ("value_map", "update_rule")

#: FB-17 proposal from the client: PDF, JPG, PNG, HEIC, DWG/DXF, ZIP; 50 MB; 10 files.
DEFAULT_UPLOAD_TYPES = ("pdf", "jpg", "jpeg", "png", "heic", "dwg", "dxf", "zip")
#: FB-30: a rich-text answer embeds images and video, not CAD drawings or archives.
RICH_TEXT_UPLOAD_TYPES = ("jpg", "jpeg", "png", "gif", "webp", "heic", "mp4", "webm", "mov", "mp3")
DEFAULT_MAX_SIZE_MB = 50
DEFAULT_MAX_FILES = 10
#: Hard ceilings, whatever a form says.
MAX_SIZE_MB_CEILING = 100
MAX_FILES_CEILING = 20


def settings_of(field: Any) -> dict:
    """The parsed settings of a Form Field row or a snapshot dict; {} when unset or unreadable."""
    raw = (
        field.get("field_settings")
        if hasattr(field, "get")
        else getattr(field, "field_settings", None)
    )
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def public_settings(raw: Any) -> str | None:
    """``field_settings`` as a visitor may see it: mapping keys removed."""
    if not raw:
        return raw
    value = settings_of({"field_settings": raw})
    for key in PRIVATE_KEYS:
        value.pop(key, None)
    return json.dumps(value) if value else None


def map_value(field: Any, value: Any) -> Any:
    """Translate answer options into the target's values (FB-12). Unmapped options pass through."""
    mapping = settings_of(field).get("value_map") or {}
    if not isinstance(mapping, dict) or not mapping:
        return value

    def one(item):
        if isinstance(item, str):
            mapped = mapping.get(item.strip())
            if mapped not in (None, ""):
                return mapped
        return item

    if isinstance(value, list):
        out = []
        for item in value:
            mapped = one(item)
            if mapped not in out:
                out.append(mapped)
        return out
    if isinstance(value, str) and value.startswith("["):
        try:
            parsed = json.loads(value)
        except ValueError:
            return one(value)
        if isinstance(parsed, list):
            return map_value(field, parsed)
    return one(value)


def update_rule(field: Any, target_fieldtype: str | None) -> str:
    """How an answer may change a record that already exists (FB-23)."""
    rule = settings_of(field).get("update_rule")
    if rule in UPDATE_RULES:
        return rule
    return UPDATE_ADD if target_fieldtype == "Table MultiSelect" else UPDATE_FILL_EMPTY


def upload_rules(field: Any) -> dict:
    """Allowed extensions (lower case, no dot), max size in bytes and max number of files."""
    upload = settings_of(field).get("upload") or {}
    default_types = RICH_TEXT_UPLOAD_TYPES if getattr(field, "fieldtype", None) == "Text Editor" else DEFAULT_UPLOAD_TYPES
    types = upload.get("file_types") or default_types
    types = tuple(sorted({str(t).strip().lower().lstrip(".") for t in types if str(t).strip()}))
    try:
        size_mb = float(upload.get("max_size_mb") or DEFAULT_MAX_SIZE_MB)
    except (TypeError, ValueError):
        size_mb = DEFAULT_MAX_SIZE_MB
    try:
        max_files = int(upload.get("max_files") or DEFAULT_MAX_FILES)
    except (TypeError, ValueError):
        max_files = DEFAULT_MAX_FILES
    size_mb = min(max(size_mb, 0.1), MAX_SIZE_MB_CEILING)
    max_files = min(max(max_files, 1), MAX_FILES_CEILING)
    max_size = int(size_mb * 1024 * 1024)
    try:
        from frappe.utils.file_manager import get_max_file_size

        server_max = int(get_max_file_size() or 0)
        if server_max > 0:
            max_size = min(max_size, server_max)
    except Exception:
        pass
    return {"file_types": types or default_types, "max_size": max_size, "max_files": max_files}


def table_attach_columns(field: Any) -> list:
    """
    The Attach columns of a Table field, shaped like Attach fields that take one file.

    A column belongs to the child DocType, not to the form, so it has no settings
    of its own: the default types and size apply, and a cell holds a single URL.
    """
    import frappe

    if field.fieldtype != "Table" or not field.options or not frappe.db.exists("DocType", field.options):
        return []
    return [
        frappe._dict(
            fieldname=column.fieldname,
            label=column.label,
            fieldtype="Attach",
            field_settings={"upload": {"max_files": 1}},
        )
        for column in frappe.get_meta(field.options).fields
        if column.fieldtype in ("Attach", "Attach Image") and not column.hidden
    ]


def table_rows(value: Any) -> list[dict]:
    """The rows of a Table answer: a list of dicts, or the same as JSON."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def attach_answers(fields, form_data: dict):
    """Every ``(field, value)`` of a response that names uploaded files, table cells included."""
    for field in fields:
        if field.fieldtype == "Attach":
            yield field, form_data.get(field.fieldname)
        elif field.fieldtype == "Table":
            columns = table_attach_columns(field)
            for row in table_rows(form_data.get(field.fieldname)):
                for column in columns:
                    yield column, row.get(column.fieldname)


def rich_text_file_names(html: Any) -> list[str]:
    """The names of every visitor upload embedded in a rich-text answer (FB-30)."""
    import urllib.parse

    if not isinstance(html, str) or not html:
        return []
    return [urllib.parse.unquote(name) for name in _RICH_TEXT_FILE_RE.findall(html)]


def file_urls(value: Any) -> list[str]:
    """The file URLs in an Attach answer: one URL, a JSON list, or a list."""
    if not value:
        return []
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("["):
            try:
                value = json.loads(text)
            except ValueError:
                return [text]
        else:
            return [text]
    if isinstance(value, list):
        return [str(v).strip() for v in value if isinstance(v, str) and v.strip()]
    return []
