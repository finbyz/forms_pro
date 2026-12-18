"""Work done once a submission's record is saved.

* ``record_subscriptions`` (FB-28): the "Subscriptions (opt-in)" field stores
  each ticked mailing type in the Compliance Center (finbyzreach Email
  Subscription Preference) and sends one double opt-in e-mail for the types
  that need it. Whether a type needs it is the Subscription Topic's own
  "Double Opt-in" setting (off for Pressemitteilungen on UAT).
* ``notify_team`` (FB-27): an internal e-mail with the answers and links to
  the record and the submission, to the form's recipients and, when asked,
  to the record's owner and assignees.

Both are called by ``SubmissionProcessor._after_submit``, which logs and
swallows any error: the visitor's record is already saved.
"""

from __future__ import annotations

import json
from typing import Any

import frappe
from frappe import _
from frappe.utils import escape_html, get_url_to_form, validate_email_address

from forms_pro.services.field_settings import file_urls

SUBSCRIPTIONS_FIELDTYPE = "Subscriptions"


def selected_topics(field: Any, value: Any) -> list[str]:
    """The ticked mailing types of a Subscriptions answer, limited to the field's options."""
    if isinstance(value, str):
        try:
            value = json.loads(value) if value.strip().startswith("[") else [value]
        except ValueError:
            value = [value]
    if not isinstance(value, list):
        return []
    offered = [o.strip() for o in (field.options or "").splitlines() if o.strip()]
    return [topic for topic in offered if topic in value]


def record_subscriptions(processor, submission_name: str, email: Any) -> list[str]:
    email = str(email or "").strip().lower()
    fields = [f for f in processor.fields if f.fieldtype == SUBSCRIPTIONS_FIELDTYPE]
    topics: list[str] = []
    for field in fields:
        for topic in selected_topics(field, processor.form_data.get(field.fieldname)):
            if topic not in topics:
                topics.append(topic)
    if not topics or not email:
        return []
    if "finbyzreach" not in frappe.get_installed_apps():
        frappe.log_error(
            f"Form {processor.form_id}: subscriptions {topics} not stored, finbyzreach is not installed",
            "Forms Pro subscriptions",
        )
        return []

    from finbyzreach.subscription_preferences import (
        _queue_confirmation,
        languages,
        request_subscription,
    )

    language = getattr(processor, "_resolved_language", None) or processor._language()
    if language and language not in languages():
        language = None
    source = _("Form: {0}").format(processor.form_doc.title or processor.form_id)[:140]
    # A public form lets anyone type any address, so a request never undoes an
    # opt-out (finbyzreach keeps such a row Unsubscribed until the mailbox owner
    # confirms). Whether a ticked mailing type needs the confirmation e-mail is
    # that type's own "Double opt-in" setting, as on finbyzreach's sign-up page.
    user = frappe.session.user
    own_address = user != "Guest" and (frappe.db.get_value("User", user, "email") or "").strip().lower() == email
    batch: list[tuple[str, str]] = []
    results = []
    for topic in topics:
        if not frappe.db.exists("Subscription Topic", {"name": topic, "disabled": 0}):
            continue
        results.append(
            request_subscription(
                email, topic, source, language=language, confirmation_batch=batch, unverified=not own_address
            )
        )
    if batch:
        # One confirmation e-mail for every type that needs it.
        _queue_confirmation(email, batch[0][0], "<hr>".join(message for _subject, message in batch))
    return results


def _recipients(form, target_doc: Any) -> list[str]:
    raw = form.get("notification_recipients") or ""
    recipients: list[str] = []
    for entry in raw.replace(",", "\n").replace(";", "\n").splitlines():
        entry = entry.strip()
        if not entry:
            continue
        if frappe.db.exists("User", entry):
            entry = frappe.db.get_value("User", entry, "email") or entry
        if validate_email_address(entry) and entry not in recipients:
            recipients.append(entry)
    if form.get("notify_record_owner") and target_doc is not None:
        users = set(
            frappe.get_all(
                "ToDo",
                filters={
                    "reference_type": target_doc.doctype,
                    "reference_name": target_doc.name,
                    "status": "Open",
                },
                pluck="allocated_to",
            )
        )
        for fieldname in ("lead_owner", "contact_owner"):
            if target_doc.get(fieldname):
                users.add(target_doc.get(fieldname))
        for user in users:
            email = frappe.db.get_value("User", {"name": user, "enabled": 1}, "email")
            if email and email not in recipients:
                recipients.append(email)
    return recipients


def _display(field: Any, value: Any) -> str:
    if value in (None, "", []):
        return "-"
    if field.fieldtype in ("Switch", "Checkbox", "Consent"):
        return _("Yes") if value not in (False, 0, "0", "false") else _("No")
    if field.fieldtype == "Attach":
        return ", ".join(url.rsplit("/", 1)[-1] for url in file_urls(value)) or "-"
    if isinstance(value, str) and value.startswith("["):
        try:
            value = json.loads(value)
        except ValueError:
            pass
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    if isinstance(value, dict):
        return json.dumps(value)
    return str(value)


def notification_html(processor, submission_name: str, target_doc: Any, contact: str | None) -> str:
    from forms_pro.forms_pro.doctype.form_field.form_field import _DISPLAY_ONLY_FIELDTYPES

    rows = []
    for field in processor.fields:
        if field.fieldtype in _DISPLAY_ONLY_FIELDTYPES:
            continue
        value = processor.form_data.get(field.fieldname)
        rows.append(
            "<tr><td style='padding:4px 12px 4px 0;vertical-align:top;color:#555'>{}</td>"
            "<td style='padding:4px 0'>{}</td></tr>".format(
                escape_html(field.label or field.fieldname), escape_html(_display(field, value))
            )
        )
    links = [
        f"<a href='{get_url_to_form('FP Form Submission', submission_name)}'>{escape_html(_('Open the submission'))}</a>"
    ]
    if target_doc is not None:
        links.insert(
            0,
            f"<a href='{get_url_to_form(target_doc.doctype, target_doc.name)}'>"
            f"{escape_html(_('Open {0} {1}').format(_(target_doc.doctype), target_doc.name))}</a>",
        )
    if contact:
        links.append(
            f"<a href='{get_url_to_form('Contact', contact)}'>{escape_html(_('Open Contact {0}').format(contact))}</a>"
        )
    source = processor.metadata.get("source_url")
    return (
        "<p>{intro}</p><table>{rows}</table><p>{links}</p>{source}".format(
            intro=escape_html(
                _("A new answer was submitted to the form {0}.").format(processor.form_doc.title or processor.form_id)
            ),
            rows="".join(rows),
            links=" | ".join(links),
            source=f"<p style='color:#777'>{escape_html(_('Page'))}: {escape_html(source)}</p>" if source else "",
        )
    )


def notify_team(processor, submission_name: str, target_doc: Any, contact: str | None) -> list[str]:
    form = processor.form_doc
    if not form.get("notify_on_submission"):
        return []
    recipients = _recipients(form, target_doc)
    if not recipients:
        return []
    frappe.sendmail(
        recipients=recipients,
        subject=_("New submission: {0}").format(form.title or form.name),
        message=notification_html(processor, submission_name, target_doc, contact),
        reference_doctype="FP Form Submission",
        reference_name=submission_name,
        header=[_("Form submission"), "blue"],
    )
    return recipients

