"""Submission processing pipeline.

Creates FP Form Submission records and executes the target mapping
through the TargetAdapter interface.
"""
from __future__ import annotations

import json
import re
from contextlib import nullcontext
from typing import Any

import frappe
from frappe import _

from forms_pro.services.authoring.target_fields import build_links
from forms_pro.services.field_settings import (
    UPDATE_FILL_EMPTY,
    UPDATE_OVERWRITE,
    file_urls,
    map_value,
    update_rule,
)
from forms_pro.services.mapping.adapters import get_adapter
from forms_pro.services.mapping.rules import effective_target, mapping_warnings, matching_field, multiselect_rows
from forms_pro.services.submissions.contacts import contact_target, is_contact_channel_field, sync_lead_contact
from forms_pro.utils.form_generator import (
    LINKED_FORM_FIELDOPTIONS,
    SUBMISSION_STATUS_FIELDOPTIONS,
)
from forms_pro.services.publishing.compiler import FormCompiler
from forms_pro.services.publishing.published_fields import published_fields, resolve_version

#: Records in these states are finished with: a public form may not reopen them.
#: Visitor-supplied UTM values that may become a new UTM Source / Medium / Campaign.
_UTM_VALUE = re.compile(r"[\w][\w .\-]{0,99}")

def _is_blank_choice(value: Any) -> bool:
    """True for an unanswered multi-value question: None, "", [] or a JSON "[]"."""
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return True
        try:
            value = json.loads(text)
        except ValueError:
            return False
    return value in (None, [], ())


def _utm_link_value(link_doctype: str, value: str) -> str | None:
    """The UTM Source, Medium or Campaign to link for a value from the visitor's URL.

    Plain names ("google", "bipv-2026", "solarcolor.ch") are used as they are.
    Other values ("Stammtisch/2026", "mail:news") are cleaned to a plain name.
    A signed-in user's value becomes a new record when none exists, and a
    parallel submission that creates the same record is no error. A Guest's
    value is linked only to a record that exists, so anonymous traffic cannot
    fill the UTM lists. The submission keeps the raw value in every case.
    """
    if frappe.db.exists(link_doctype, value):
        return value
    if not _UTM_VALUE.fullmatch(value):
        value = re.sub(r"[^\w .\-]+", "-", value).strip(" .-")[:100]
        if not value or not _UTM_VALUE.fullmatch(value):
            return None
        if frappe.db.exists(link_doctype, value):
            return value
    if frappe.session.user == "Guest":
        return None
    frappe.get_doc({"doctype": link_doctype, "name": value}).insert(
        ignore_permissions=True, ignore_if_duplicate=True
    )
    return value


PROTECTED_STATUSES = {
    "Lead": ("Converted", "Do Not Contact", "Lost Quotation"),
}


class SubmissionProcessor:
    """Orchestrates form submission: validate, map, persist target, log result."""

    def __init__(
        self,
        form_id: str,
        form_data: dict[str, Any],
        metadata: dict[str, Any] | None = None,
        status: str = "Submitted",
        version: str | None = None,
        fields: list | None = None,
    ) -> None:
        self.form_id = form_id
        self.form_data = form_data
        self.metadata = metadata or {}
        self.status = status
        self.form_doc = frappe.get_doc("Form", form_id)
        # The published version the answers were given on, and its fields.
        # Validation and mapping use these, not the draft (FB-LOG-01).
        self.version = resolve_version(self.form_doc, version)
        self.fields = fields if fields is not None else published_fields(self.form_doc, self.version)
        runtime_json = self.version and frappe.db.get_value(
            "FP Form Version", self.version, "runtime_settings_json"
        )
        self.runtime = frappe.parse_json(runtime_json or "{}")
        self.record_strategy = self.runtime.get("record_strategy") or self.form_doc.record_strategy or "Create New"
        self.warnings = []
        self.mapped_targets: set[str] = set()

    def process(self) -> dict[str, Any]:
        submission = self._create_submission_record()
        try:
            if self.status == "Draft":
                self._update_processing_status(submission.name, "Completed")
                return {"submission_id": submission.name, "status": "Draft"}

            self._update_processing_status(submission.name, "Validating")
            self._validate_form()

            self._update_processing_status(submission.name, "Mapping")
            mapped_data = self._map_to_target()

            if self.record_strategy == "Collect Submission Only":
                self._update_processing_status(submission.name, "Completed")
                self._mark_success(submission.name, mapped_data)
                self._update_target_ref(submission.name, None, "Collect Only")
                self._attach_files(submission.name, None)
                self._after_submit(submission.name, None, None, self._submitted_email())
                self._notify_submitted(submission.name, None, "Collect Only")
                return {"submission_id": submission.name, "status": "Success"}

            self._update_processing_status(submission.name, "Creating")
            adapter = get_adapter(self.form_doc.target_doctype)
            match_field = matching_field(
                self.form_doc, self.fields, self.record_strategy,
                self.runtime.get("match_field", self.form_doc.get("match_field")) or "",
            )
            match_value = None
            if match_field:
                match_value = mapped_data.get(match_field)
                definition = adapter.target_meta.get_field(match_field)
                if definition.options == "Email" or match_field in ("email", "email_id"):
                    match_value = str(match_value or "").strip().lower()
                    mapped_data[match_field] = match_value
            # One lock per matching value: concurrent visitors with the same
            # address wait for each other, everyone else carries on.
            lock = adapter.match_lock(match_value) if match_field else nullcontext()
            with lock:
                existing = adapter.find_existing({match_field: match_value}) if match_field else None
                self._warn_about_duplicate_matches(adapter, match_field, existing)
                operation = "Update" if existing is not None else "Create"
                self._update_processing_status(submission.name, "Updating" if existing is not None else "Creating")
                locked = existing is not None and self._is_protected(existing)
                if locked:
                    target_doc = existing
                else:
                    values = mapped_data if existing is None else self._values_for_update(mapped_data, existing, match_field)
                    if existing is not None:
                        # "Always overwrite" on a multi-value field replaces its rows (FB-23).
                        for key in values:
                            df = adapter.target_meta.get_field(key)
                            if df and df.fieldtype == "Table MultiSelect" and self.update_rules.get(key) == UPDATE_OVERWRITE:
                                existing.set(key, [])
                    submission_date = (
                        frappe.utils.getdate(submission.creation)
                        if getattr(submission, "creation", None)
                        else None
                    )
                    target_doc = adapter.prepare_document(
                        values,
                        existing=existing,
                        form_name=self.form_doc.name,
                        submission_date=submission_date,
                    )
                    adapter.after_mapping(target_doc, values)
                    self._stamp_tracking_fields(target_doc, submission.name, keep_existing=existing is not None)
                    self._stamp_source(target_doc, is_new=existing is None)
                    if self.form_doc.owns_target_doctype():
                        # A form-owned DocType mirrors the draft on every save, required
                        # flags included, while visitors fill in the published version.
                        # Which answers are required is the published form's call, and
                        # it was checked above -- including required-only-when-shown
                        # fields, which a column-level mandatory cannot express.
                        target_doc.flags.ignore_mandatory = True
                    target_doc = adapter.persist(target_doc, "Update Existing" if existing is not None else "Create New")

                visitor_email = self._visitor_email(target_doc, match_value)
                # Inside the lock, so the Contact and the files commit together with
                # the record: a failing Contact hook then rolls the Lead back too
                # instead of leaving it half-linked, and a second submission with the
                # same address waits and finds this Contact instead of adding another.
                # A closed Lead is left alone, its Contact included.
                contact = None if locked else self._sync_contact(submission.name, target_doc, visitor_email)
                self._attach_files(submission.name, target_doc)

            self._update_target_ref(submission.name, target_doc.name, operation)
            self._update_processing_status(submission.name, "Completed")
            self._mark_success(submission.name, mapped_data)

            self._share_documents(submission.name, target_doc if existing is None else None)
            self._after_submit(submission.name, target_doc, contact, visitor_email)
            self._notify_submitted(submission.name, target_doc, operation)

            return {
                "submission_id": submission.name,
                "status": "Success",
                "target_name": target_doc.name,
                "target_doctype": self.form_doc.target_doctype,
            }
        except Exception as e:
            self._mark_failed(submission.name, str(e))
            raise

    def _notify_submitted(self, submission_name: str, target_doc: Any, operation: str) -> None:
        """Announce a completed submission to whoever subscribed to it.

        Consumers register under the ``fp_form_submitted`` hook. Forms Pro does
        not import them, so an app can react to submissions without this one
        knowing it exists.

        This runs last, once the target record is persisted and its reference is
        written back onto the submission. A consumer that reads the submission
        therefore always sees a settled row, never a half-written one.

        A subscriber must never be able to fail a submission: the visitor's
        record is already saved, and a broken listener is our problem, not
        theirs. Every consumer is isolated and its failure is logged.
        """
        payload = {
            "form": self.form_id,
            "submission": submission_name,
            "route": self.form_doc.route,
            "operation": operation,
            "target_doctype": self.form_doc.target_doctype if target_doc else None,
            "target_name": target_doc.name if target_doc else None,
            "metadata": self.metadata,
        }
        for handler in frappe.get_hooks("fp_form_submitted") or []:
            try:
                frappe.call(handler, **payload)
            except Exception:
                frappe.log_error(
                    title=f"fp_form_submitted subscriber failed: {handler}",
                    message=frappe.get_traceback(),
                )

    def _create_submission_record(self) -> Any:
        submission = frappe.new_doc("FP Form Submission")
        submission.form = self.form_id
        submission.form_version = self._resolve_version()
        submission.route = self.form_doc.route
        submission.target_doctype = self.form_doc.target_doctype
        submission.status = "Processing" if self.status == "Draft" else "Success"
        submission.processing_status = "Pending"
        # Frappe stores naive datetimes in the site's time zone, like creation.
        submission.submitted_at = frappe.utils.now_datetime()
        submission.payload = json.dumps(self.form_data)
        submission.source_url = self._bounded_meta("source_url", 2048)
        submission.referrer = self._bounded_meta("referrer", 2048)
        submission.utm_source = self._bounded_meta("utm_source", 140)
        submission.utm_medium = self._bounded_meta("utm_medium", 140)
        submission.utm_campaign = self._bounded_meta("utm_campaign", 140)
        submission.utm_term = self._bounded_meta("utm_term", 140)
        submission.utm_content = self._bounded_meta("utm_content", 140)
        submission.gclid = self._bounded_meta("gclid", 140)
        submission.language = self._bounded_meta("language", 10)
        submission.insert(ignore_permissions=True, ignore_mandatory=True)
        return submission

    def _bounded_meta(self, key: str, max_len: int) -> str | None:
        value = self.metadata.get(key)
        if value is None:
            return None
        text = str(value).strip()
        return text[:max_len] if text else None

    def _is_protected(self, existing: Any) -> bool:
        """A closed record is left as it is; the visitor's answers stay on the submission."""
        closed = PROTECTED_STATUSES.get(self.form_doc.target_doctype, ())
        if existing.get("status") not in closed:
            return False
        self.warnings.append({
            "fieldname": "status",
            "label": "status",
            "message": _("{0} {1} is {2}, so it was not changed. The answers are kept on the submission.").format(
                self.form_doc.target_doctype, existing.name, existing.get("status")
            ),
        })
        return True

    def _values_for_update(self, mapped: dict[str, Any], existing: Any, match_field: str | None) -> dict[str, Any]:
        """
        What a public submission may write to a record that already exists.

        By default only empty scalar fields are filled and multi-value choices
        are added. A field whose author chose "Always overwrite" (FB-23) is
        replaced -- by anyone who submits with that e-mail address, since the
        address is not verified; keep that rule for fields where this is
        acceptable. Values the form's builder fixed (Constant, hidden,
        read-only) are always skipped, since the record's owner may have set
        them differently on purpose.
        """
        values = {}
        rules = getattr(self, "update_rules", {})
        for key, value in mapped.items():
            if key == match_field or key in self.fixed_targets:
                continue
            rule = rules.get(key)
            is_empty = existing.get(key) in (None, "", [], ())
            if key in getattr(self, "multiselect_targets", ()):
                # A question left blank changes nothing: under "Always overwrite"
                # it used to clear the record's rows and add none back.
                if _is_blank_choice(value):
                    continue
                # "Add" (the default) appends; "Fill if empty" only fills an empty list.
                if rule != UPDATE_FILL_EMPTY or is_empty:
                    values[key] = value
            elif rule == UPDATE_OVERWRITE or is_empty:
                values[key] = value
        return values

    def _stamp_tracking_fields(
        self, target_doc: Any, submission_id: str | None = None, keep_existing: bool = False
    ) -> None:
        """
        Record which form produced this document, on the document itself.

        `fp_linked_form` and `fp_submission_status` are created on the target
        DocType when a form is generated, but nothing ever filled them in: every
        record came out with a null form link and a status stuck at the field's
        "Draft" default. That broke two things -- CSV export filters on
        `fp_linked_form`, so it returned no rows, and someone looking at a
        Contact in the desk had no way to tell it came from a form at all.

        Only set on DocTypes that actually carry the fields, so a form pointed
        at a DocType Forms Pro never generated is unaffected.
        """
        meta = frappe.get_meta(self.form_doc.target_doctype)

        linked = LINKED_FORM_FIELDOPTIONS["fieldname"]
        if meta.has_field(linked) and not (keep_existing and target_doc.get(linked)):
            target_doc.set(linked, self.form_doc.name)

        if meta.has_field(SUBMISSION_STATUS_FIELDOPTIONS["fieldname"]):
            target_doc.set(SUBMISSION_STATUS_FIELDOPTIONS["fieldname"], self.status)

        # Links into the Forms Pro app, which shows every answer -- including
        # the ones that are not columns on this DocType.
        links = build_links(self.form_doc.name, submission_id)
        if meta.has_field("fp_form_link"):
            target_doc.set("fp_form_link", links["form_link"])
        if meta.has_field("fp_submission_link"):
            target_doc.set("fp_submission_link", links["submission_link"])

    def _resolve_version(self) -> str | None:
        return self.version

    def _validate_form(self) -> None:
        if not self.form_doc.target_doctype:
            frappe.throw(_("Form has no target DocType configured."))
        if not frappe.db.exists("DocType", self.form_doc.target_doctype):
            frappe.throw(_("Target DocType {0} does not exist.").format(self.form_doc.target_doctype))

        # Mandatory fields are checked by the API endpoints, but the processor
        # is the one place every submission path goes through, so enforce it
        # here too: a caller that reaches the processor directly must not be
        # able to write a record that the form says is incomplete. Drafts are
        # deliberately exempt -- they are in-progress work.
        if self.status == "Submitted":
            # Imported late: the validator lives in the API layer, and importing
            # it at module scope would make services depend on api at import time.
            from forms_pro.api.submission.endpoints import _validate_form_response

            _validate_form_response(self.form_doc, self.form_data, self.fields)

    def _map_to_target(self) -> dict[str, Any]:
        """
        Build the target document's values from the submission.

        A hidden field is set by whoever built the form, not by the visitor:
        "set language to German and hide it, so every contact who fills this in
        gets German". So its value comes from the field's default and the
        submitted payload is ignored for it. Previously the browser supplied
        that value, which meant an edited request could store anything, and a
        payload that simply omitted the field stored nothing at all.

        A hidden field with no default is skipped rather than written as None,
        so it cannot blank an existing value under the "Update Existing"
        strategy.
        """
        target_meta = frappe.get_meta(self.form_doc.target_doctype)
        mapped: dict[str, Any] = {}
        self.fixed_targets = set()
        self.multiselect_targets = set()
        self.update_rules = {}
        # Answers for the Lead's Contact: target_field "contact.<fieldname>" (FB-12, FB-23).
        self.contact_values = {}
        self.contact_rules = {}
        contact_meta = frappe.get_meta("Contact") if self.form_doc.target_doctype == "Lead" else None

        for field in self.fields:
            # A field added from the palette carries no `target_field`; the
            # builder only fills that in when a DocType column is picked. When
            # the form's own fieldname matches a column on the target, that is
            # plainly the column meant, so use it. Without this a hidden field
            # with a preset value was dropped on the floor -- the whole point of
            # "set it, hide it, every submission gets it" silently did nothing.
            contact_field = contact_meta and contact_target(field.get("target_field"))
            if contact_field:
                self._map_contact_answer(field, contact_meta, contact_field)
                continue
            target = effective_target(field, target_meta)
            if not target:
                continue

            mapping_type = field.mapping_type or "Direct"

            if mapping_type == "Constant":
                mapped[target] = field.default
                self.fixed_targets.add(target)
            elif mapping_type == "Direct":
                # Hidden and read-only fields are both set by whoever built the
                # form, never by the visitor, so the payload is ignored for them.
                # Except Contact's own email_id/phone/mobile_no: the builder marks
                # these read-only because they inherit that flag from Contact's
                # schema (where it means "derived from email_ids/phone_nos", not
                # "author-controlled"), but the visitor's answer is exactly how
                # those child tables get populated (see mirror_contact_channels).
                author_controlled = field.hidden or (
                    getattr(field, "read_only", 0)
                    and not is_contact_channel_field(self.form_doc.target_doctype, target)
                )
                if author_controlled:
                    self.fixed_targets.add(target)
                    if field.default not in (None, ""):
                        mapped[target] = field.default
                else:
                    val = self.form_data.get(field.fieldname)
                    if val is None and getattr(field, "field_key", None):
                        val = self.form_data.get(field.field_key)
                    if val is not None:
                        # Answer options become the target's own values (FB-12).
                        mapped[target] = map_value(field, val)
            definition = target_meta.get_field(target)
            self.update_rules[target] = update_rule(field, definition.fieldtype)
            if target in mapped and field.fieldtype == "Attach" and definition.fieldtype in ("Attach", "Attach Image"):
                # Several files (FB-17): the column holds the first; all of them
                # are attached to the record by _attach_files.
                urls = file_urls(mapped[target])
                mapped[target] = urls[0] if urls else None
            if target in mapped and definition.fieldtype == "Table MultiSelect":
                mapped[target] = multiselect_rows(definition, field, mapped[target])
                if field.fieldtype != "Table":
                    self.multiselect_targets.add(target)
        self.mapped_targets = set(mapped)
        self.warnings = mapping_warnings(
            self.form_doc, self.fields, self.form_data, strategy=self.record_strategy
        )
        return mapped

    def _map_contact_answer(self, field, contact_meta, fieldname: str) -> None:
        """Keep an answer for the Lead's Contact (``contact.<fieldname>``)."""
        definition = contact_meta.get_field(fieldname)
        if not definition or (field.get("mapping_type") or "Direct") not in ("Direct", "Constant"):
            return
        if field.get("mapping_type") == "Constant" or field.hidden or field.get("read_only"):
            value = field.default
        else:
            value = self.form_data.get(field.fieldname)
            value = map_value(field, value) if value not in (None, "") else value
        if value in (None, "", []):
            return
        if definition.fieldtype == "Table MultiSelect":
            value = multiselect_rows(definition, field, value)
        self.contact_values[fieldname] = value
        self.contact_rules[fieldname] = update_rule(field, definition.fieldtype)

    def _submitted_email(self) -> str | None:
        """The visitor's e-mail: the first Email answer."""
        for field in self.fields:
            if field.fieldtype == "Email":
                value = str(self.form_data.get(field.fieldname) or "").strip().lower()
                if value:
                    return value
        return None

    def _visitor_email(self, target_doc: Any = None, match_value: Any = None) -> str | None:
        """The visitor's e-mail address, for the Contact and the opt-ins.

        The target's e-mail, then the first Email answer, then the match value.
        Only a valid address is returned, since a form may match on nothing
        (Create New) or on a phone number.
        """
        candidates = (
            getattr(target_doc, "email_id", None),
            self._submitted_email(),
            match_value,
        )
        for candidate in candidates:
            value = str(candidate or "").strip().lower()
            if value and frappe.utils.validate_email_address(value):
                return value
        return None

    def _language(self) -> str | None:
        language = (getattr(self, "metadata", None) or {}).get("language") or ""
        language = str(language).strip().lower()
        return language if language and frappe.db.exists("Language", language) else None

    def _stamp_source(self, target_doc: Any, is_new: bool = False) -> None:
        """
        Fill the record's Source, Medium, Campaign and Language from the visit (FB-24, FB-25).

        Only empty fields are filled, so a Lead keeps its original source and
        the submissions list keeps every later one.
        """
        meta = frappe.get_meta(target_doc.doctype)
        metadata = getattr(self, "metadata", None) or {}
        source = metadata.get("utm_source")
        if not source:
            from urllib.parse import urlsplit

            for key in ("referrer", "source_url"):
                host = urlsplit(metadata.get(key) or "").hostname
                if host:
                    source = host.removeprefix("www.")
                    break
        candidates = {
            "utm_source": ("UTM Source", source),
            "utm_medium": ("UTM Medium", metadata.get("utm_medium")),
            "utm_campaign": ("UTM Campaign", metadata.get("utm_campaign")),
        }
        for fieldname, (link_doctype, value) in candidates.items():
            value = (value or "").strip()[:100]
            df = meta.get_field(fieldname)
            if not value or not df or target_doc.get(fieldname):
                continue
            if df.fieldtype == "Link":
                if df.options != link_doctype or not frappe.db.exists("DocType", link_doctype):
                    continue
                value = _utm_link_value(link_doctype, value)
                if not value:
                    continue
            target_doc.set(fieldname, value)
        if meta.has_field("utm_content") and not target_doc.get("utm_content") and metadata.get("utm_content"):
            target_doc.set("utm_content", str(metadata["utm_content"])[:140])
        # A new record gets the visitor's language even over the DocType's
        # default ("en" on Lead); an existing one keeps the language it has.
        # A language the form sets itself -- a hidden field with a fixed value
        # ("de" on the German form), or an answer -- is the author's choice and
        # stays; the page language only fills a record the form left blank (FB-14).
        form_sets_language = "language" in self.mapped_targets
        language = self._language()
        if (
            language
            and meta.has_field("language")
            and not form_sets_language
            and (is_new or not target_doc.get("language"))
        ):
            target_doc.set("language", language)

    def _sync_contact(self, submission_name: str, target_doc: Any, email: Any) -> str | None:
        """A Lead submission also finds or creates the person's Contact (FB-23)."""
        if self.form_doc.target_doctype != "Lead" or not email:
            return None
        if getattr(self, "contact_values", None) is None:
            self.contact_values, self.contact_rules = {}, {}
        # The Contact speaks the language on the Lead (whether set by the form
        # or the page), falling back to the page language.
        language = target_doc.get("language") or self._language()
        self._resolved_language = language
        contact = sync_lead_contact(
            target_doc, str(email), self.contact_values, self.contact_rules, language
        )
        if contact:
            frappe.db.set_value("FP Form Submission", submission_name, "contact", contact, update_modified=False)
        return contact

    def _attach_files(self, submission_name: str, target_doc: Any) -> None:
        """Uploaded files go to the submission and to the record it made (FB-17)."""
        from forms_pro.services.uploads.form_files import attach_submitted_files

        attach_submitted_files(self.form_id, self.fields, self.form_data, submission_name, target_doc)

    def _after_submit(self, submission_name: str, target_doc: Any, contact: str | None, email: Any) -> None:
        """Subscriptions (FB-28) and the internal notification (FB-27). Never fails the submission."""
        from forms_pro.services.submissions.after_submit import notify_team, record_subscriptions

        for step in (
            lambda: record_subscriptions(self, submission_name, email),
            lambda: notify_team(self, submission_name, target_doc, contact),
        ):
            try:
                step()
            except Exception:
                # The record is saved; a refused subscription or a mail error
                # must not show the visitor a failure.
                frappe.clear_last_message()
                frappe.log_error(title="Forms Pro: after-submit step failed", message=frappe.get_traceback())

    def _warn_about_duplicate_matches(self, adapter, match_field, existing) -> None:
        """Tell the form owner when more than one record shared the matching value."""
        count = getattr(adapter, "match_count", None)
        if existing is None or not isinstance(count, int) or count < 2:
            return
        self.warnings.append({
            "fieldname": match_field,
            "label": match_field,
            "message": _(
                "{0} records already share this value. The oldest one, {1}, was updated. "
                "Merge the duplicates in {2}."
            ).format(count, existing.name, self.form_doc.target_doctype),
        })

    def _mark_success(self, submission_name: str, mapped_data: dict[str, Any]) -> None:
        frappe.db.set_value("FP Form Submission", submission_name, {
            "status": "Success",
            "response_json": json.dumps(mapped_data),
            "mapping_warnings": json.dumps(self.warnings),
        })

    def _mark_failed(self, submission_name: str, error: str) -> None:
        error_code = "SUBMISSION_FAILED"
        frappe.db.set_value("FP Form Submission", submission_name, {
            "status": "Failed",
            "processing_status": "Failed",
            "error_code": error_code,
            "error_summary": str(error)[:140],
        })

    def _update_processing_status(self, submission_name: str, status: str) -> None:
        frappe.db.set_value("FP Form Submission", submission_name, "processing_status", status)

    def _update_target_ref(self, submission_name: str, target_name: str | None, operation: str) -> None:
        values: dict[str, Any] = {"operation": operation}
        if target_name:
            values["target_document"] = target_name
            values["target_name"] = target_name
        frappe.db.set_value("FP Form Submission", submission_name, values)

    def _share_documents(self, submission_name: str, target_doc: Any) -> None:
        from frappe.share import add_docshare

        # Every anonymous visitor is the same user, "Guest". Sharing with it
        # does not give this visitor their response back -- it gives every
        # anonymous visitor read and write access to it, and to the record it
        # created. Only a real account gets a share.
        if frappe.session.user == "Guest":
            return

        add_docshare(
            doctype="FP Form Submission",
            name=submission_name,
            user=frappe.session.user,
            read=1,
            write=1,
            flags={"ignore_share_permission": True},
        )
        if target_doc and target_doc.name:
            add_docshare(
                doctype=target_doc.doctype,
                name=target_doc.name,
                user=frappe.session.user,
                read=1,
                write=1,
                flags={"ignore_share_permission": True},
            )
