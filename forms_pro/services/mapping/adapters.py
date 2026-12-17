"""Target Adapter interface and GenericAdapter for mapping form data to target DocTypes.

Each adapter encapsulates how a specific category of DocType receives mapped
form data. The GenericAdapter handles standard/custom DocTypes with ordinary
fields (Data, Text, Numeric, Select, Check, Link, Attach, child tables).

Specialized adapters should be added only when a DocType has non-standard
persistence semantics.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any

import hashlib
import json

import frappe
from frappe.model.document import Document
from frappe.utils.synchronization import filelock
from pypika.functions import Lower, Trim

from forms_pro.utils.media_links import add_media_links

MAX_MATCHES = 20
MATCH_LOCK_BUCKETS = 64


def _as_json_column(value: Any) -> str | None:
    """
    A value fit for a JSON column.

    MariaDB gives a JSON column a `CHECK (json_valid(...))` constraint, and it
    rejects anything that is not valid JSON -- including the empty string a
    Multiselect sends when the visitor picks nothing. That came back as
    `OperationalError (4025) CONSTRAINT ... failed`, a 500 with nothing in it
    for the person filling the form, and no submission saved.

    Blank means no answer, so the column is left NULL, which the constraint
    allows. Anything else is stored as JSON: already-encoded JSON is passed
    through unchanged rather than being encoded a second time.
    """
    if value is None or value == "" or value == []:
        return None

    if isinstance(value, (list, dict)):
        return json.dumps(value)

    if isinstance(value, str):
        try:
            json.loads(value)
        except (TypeError, ValueError):
            # A bare answer like "ERP" is one choice, not malformed JSON.
            return json.dumps([value])
        return value

    return json.dumps(value)


class TargetAdapter:
    """Abstract interface for form-to-target mapping adapters."""

    supports_create: bool = True
    supports_update: bool = False
    supports_submit: bool = False

    def __init__(self, doctype: str) -> None:
        self.target_doctype = doctype
        self.target_meta = frappe.get_meta(doctype)

    def inspect_capabilities(self) -> dict[str, Any]:
        return {
            "target_doctype": self.target_doctype,
            "supports_create": self.supports_create,
            "supports_update": self.supports_update,
            "supports_submit": self.supports_submit,
            "is_submittable": self.target_meta.is_submittable,
            "issingle": self.target_meta.issingle,
            "mandatory_fields": self._get_mandatory_fieldnames(),
        }

    def validate_mapping(self, mapped_fields: list[dict[str, Any]]) -> list[str]:
        errors: list[str] = []
        mandatory_fields = self._get_mandatory_fieldnames()
        mapped_fieldnames = {f.get("target_fieldname") for f in mapped_fields if f.get("target_fieldname")}
        for mf in mandatory_fields:
            if mf not in mapped_fieldnames:
                df = self.target_meta.get_field(mf)
                label = df.label if df else mf
                errors.append(f"Mandatory target field '{label}' ({mf}) is not mapped.")
        return errors

    def prepare_document(
        self,
        mapped_data: dict[str, Any],
        existing: Document | None = None,
        *,
        form_name: str | None = None,
        submission_date: Any = None,
    ) -> Document:
        doc = existing if existing is not None else frappe.new_doc(self.target_doctype)
        for fieldname, value in mapped_data.items():
            if existing is not None and value in (None, "", []):
                continue
            if self.target_meta.has_field(fieldname):
                df = self.target_meta.get_field(fieldname)
                if df.fieldtype == "Table" and isinstance(value, list):
                    self._set_child_rows(doc, fieldname, value, df.options)
                elif df.fieldtype == "Table MultiSelect" and isinstance(value, list):
                    self._append_multiselect(
                        doc, df, value, form_name=form_name, submission_date=submission_date
                    )
                elif df.fieldtype == "JSON":
                    doc.set(fieldname, _as_json_column(value))
                elif df.fieldtype in ("Text Editor", "HTML Editor"):
                    # A video stored here is dropped by the desk's own editor,
                    # so a plain link to the same file goes in beside it.
                    doc.set(fieldname, add_media_links(value))
                elif isinstance(value, (list, dict)):
                    # Frappe refuses a list on anything but a Table field
                    # ("Value for X cannot be a list"), so serialise it here --
                    # the one place that knows the column's real type.
                    doc.set(fieldname, json.dumps(value))
                else:
                    doc.set(fieldname, value)
        return doc

    def after_mapping(self, doc: Document, mapped_data: dict[str, Any]) -> None:
        pass

    def persist(self, doc: Document, strategy: str) -> Document:
        ignore_perms = True
        if strategy == "Create New":
            doc.insert(ignore_permissions=ignore_perms)
        elif strategy == "Update Existing":
            doc.save(ignore_permissions=ignore_perms)
        return doc

    def find_existing(self, match_rules: dict[str, Any]) -> Document | None:
        from forms_pro.services.mapping.rules import MATCH_FIELD_TYPES

        if len(match_rules) != 1:
            frappe.throw("Configure exactly one matching field.")
        fieldname, value = next(iter(match_rules.items()))
        definition = self.target_meta.get_field(fieldname)
        if not definition or definition.fieldtype not in MATCH_FIELD_TYPES:
            frappe.throw("Invalid matching field.")
        if value in (None, "", []):
            frappe.throw(f"{definition.label or fieldname} is required to match existing records.")
        target = frappe.qb.DocType(self.target_doctype)
        column = target[fieldname]
        is_email = definition.options == "Email" or fieldname in ("email", "email_id")
        condition = Lower(Trim(column)) == str(value).strip().lower() if is_email else column == value
        # Records that already share the value (duplicates from before the rule)
        # must not block a visitor: the oldest one is updated, and `match_count`
        # lets the caller tell the form owner about the rest.
        names = (
            frappe.qb.from_(target).select(target.name).where(condition)
            .orderby(target.creation).orderby(target.name).limit(MAX_MATCHES).for_update().run(pluck=True)
        )
        self.match_count = len(names)
        return frappe.get_doc(self.target_doctype, names[0]) if names else None

    @contextmanager
    def match_lock(self, value: Any):
        """
        Serialise submissions that carry the same matching value.

        Two visitors using one address must not both create a record. The lock
        is keyed on the value (hashed into a fixed number of buckets, so the
        lock folder stays small) instead of on the whole DocType, so unrelated
        submissions never wait for each other. Work is committed before the
        lock is released, otherwise the next visitor would not see the record.
        """
        digest = hashlib.sha1(f"{self.target_doctype}:{str(value).strip().lower()}".encode()).hexdigest()
        bucket = int(digest, 16) % MATCH_LOCK_BUCKETS
        with filelock(f"fp_match_{bucket}", timeout=30):
            yield
            frappe.db.commit()

    def _get_mandatory_fieldnames(self) -> set[str]:
        return {
            df.fieldname
            for df in self.target_meta.fields
            if df.reqd and not df.default and df.fieldtype not in (
                "Section Break", "Column Break", "Tab Break",
                "Table", "HTML", "Button", "Image",
            )
        }

    def _append_multiselect(
        self,
        parent: Document,
        definition,
        rows: list[dict[str, Any]],
        *,
        form_name: str | None = None,
        submission_date: Any = None,
    ) -> None:
        from forms_pro.services.mapping.rules import multiselect_link

        link = multiselect_link(definition)
        if not link:
            return
        fieldname = definition.fieldname
        child_meta = frappe.get_meta(definition.options) if getattr(definition, "options", None) else None
        has_date = bool(child_meta and child_meta.has_field("date"))
        has_form = bool(child_meta and child_meta.has_field("fp_linked_form"))
        resolved_date = submission_date if submission_date is not None else (frappe.utils.today() if has_date else None)

        existing = {row.get(link.fieldname) for row in parent.get(fieldname) or []}
        for row in rows:
            value = row.get(link.fieldname)
            if value and value not in existing:
                row_data: dict[str, Any] = {link.fieldname: value}
                if has_date:
                    row_data["date"] = resolved_date
                if has_form and form_name:
                    row_data["fp_linked_form"] = form_name
                parent.append(fieldname, row_data)
                existing.add(value)

    def _set_child_rows(self, parent: Document, fieldname: str, rows: list[dict[str, Any]], child_doctype: str) -> None:
        parent.set(fieldname, [])
        for row_data in rows:
            child = parent.append(fieldname, {})
            for key, val in row_data.items():
                child.set(key, val)


class GenericAdapter(TargetAdapter):
    """Default adapter for standard and custom DocTypes."""

    supports_create = True
    supports_update = True

    def __init__(self, doctype: str) -> None:
        super().__init__(doctype)
        if self.target_meta.is_submittable:
            self.supports_submit = True


class ContactAdapter(GenericAdapter):
    """
    Contact is not an ordinary DocType: it derives email_id, phone and
    mobile_no from its own email_ids/phone_nos child tables on every save, and
    wipes them back to "" when those tables are empty (Ch.17 FB-10). A form
    mapped straight onto those three columns needs the same child-row
    mirroring ``sync_lead_contact`` already does for a Lead's own Contact, or
    the visitor's address and number are silently lost.
    """

    def prepare_document(
        self,
        mapped_data: dict[str, Any],
        existing: Document | None = None,
        *,
        form_name: str | None = None,
        submission_date: Any = None,
    ) -> Document:
        doc = super().prepare_document(
            mapped_data, existing=existing, form_name=form_name, submission_date=submission_date
        )
        from forms_pro.services.submissions.contacts import mirror_contact_channels

        mirror_contact_channels(doc)
        return doc


def get_adapter(doctype: str) -> TargetAdapter:
    """Factory: returns the appropriate adapter for a target DocType."""
    if doctype == "Contact":
        return ContactAdapter(doctype)
    return GenericAdapter(doctype)
