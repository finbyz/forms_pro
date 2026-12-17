"""Lead submissions also keep a Contact (FB-23).

A form that targets Lead matches the Lead by e-mail (see ``rules.matching_field``).
The person behind it is a Contact: this finds the Contact with that e-mail, or
creates one, links it to the Lead, and writes the answers mapped to Contact
fields (``target_field = "contact.<fieldname>"``), such as the interest
fields, which exist on Contact only.
"""

from __future__ import annotations

from typing import Any

import frappe
from frappe.query_builder.functions import Lower, Trim

from forms_pro.services.field_settings import UPDATE_ADD, UPDATE_FILL_EMPTY, UPDATE_OVERWRITE

CONTACT_PREFIX = "contact."

#: Contact's own derived columns (Ch.17 FB-10). The builder marks a form field
#: imported from a read-only target column as author-controlled, correctly so
#: for a column fetched from elsewhere (a Supplier's Mobile fetched from its
#: primary Contact, say) -- a visitor's answer there would be pointless, since
#: Frappe recomputes it anyway. But these three are read-only on Contact for a
#: different reason: Contact derives them from its own email_ids/phone_nos
#: child tables, which a form aimed at Contact is exactly how a visitor's
#: answer reaches them (see ``mirror_contact_channels``). Treating them as
#: author-only here discarded every visitor's answer before mapping ever ran.
CONTACT_CHANNEL_FIELDS = frozenset({"email_id", "phone", "mobile_no"})


def is_contact_channel_field(doctype: str | None, target_field: str | None) -> bool:
    """Whether ``target_field`` is one of Contact's own derived channel columns."""
    return doctype == "Contact" and target_field in CONTACT_CHANNEL_FIELDS


def contact_target(target_field: str | None) -> str | None:
    """The Contact fieldname of a ``contact.<fieldname>`` target, else None."""
    if target_field and target_field.startswith(CONTACT_PREFIX):
        return target_field[len(CONTACT_PREFIX) :] or None
    return None


def find_contact_by_email(email: str) -> str | None:
    """The oldest Contact that has this address in its e-mail list."""
    email = (email or "").strip().lower()
    if not email:
        return None
    row = frappe.qb.DocType("Contact Email")
    contact = frappe.qb.DocType("Contact")
    names = (
        frappe.qb.from_(row)
        .join(contact)
        .on(contact.name == row.parent)
        .select(contact.name)
        .where((row.parenttype == "Contact") & (Lower(Trim(row.email_id)) == email))
        .orderby(contact.creation)
        .limit(1)
        .run(pluck=True)
    )
    return names[0] if names else None


def _is_empty(value: Any) -> bool:
    return value in (None, "", [], ())


def apply_values(doc, values: dict[str, Any], rules: dict[str, str], is_new: bool) -> None:
    """Write mapped answers onto ``doc`` following each field's update rule."""
    meta = frappe.get_meta(doc.doctype)
    for fieldname, value in values.items():
        df = meta.get_field(fieldname)
        if not df or _is_empty(value):
            continue
        rule = rules.get(fieldname) or (UPDATE_ADD if df.fieldtype == "Table MultiSelect" else UPDATE_FILL_EMPTY)
        if df.fieldtype == "Table MultiSelect":
            from forms_pro.services.mapping.rules import multiselect_link

            link = multiselect_link(df)
            if not link:
                continue
            rows = value if isinstance(value, list) else [value]
            wanted = [r.get(link.fieldname) if isinstance(r, dict) else r for r in rows]
            wanted = [w for w in wanted if w]
            if rule == UPDATE_OVERWRITE:
                doc.set(fieldname, [])
            elif rule == UPDATE_FILL_EMPTY and doc.get(fieldname) and not is_new:
                continue
            have = {r.get(link.fieldname) for r in doc.get(fieldname) or []}
            for item in wanted:
                if item not in have:
                    doc.append(fieldname, {link.fieldname: item})
                    have.add(item)
            continue
        if isinstance(value, (list, dict)):
            value = frappe.as_json(value)
        if is_new or rule == UPDATE_OVERWRITE or _is_empty(doc.get(fieldname)):
            doc.set(fieldname, value)


def sync_lead_contact(
    lead,
    email: str,
    values: dict[str, Any],
    rules: dict[str, str],
    language: str | None = None,
) -> str | None:
    """Find or create the Contact for ``email``, link it to ``lead`` and write ``values``."""
    email = (email or "").strip().lower()
    if not email:
        return None

    name = find_contact_by_email(email)
    is_new = name is None
    if is_new:
        contact = frappe.new_doc("Contact")
        contact.first_name = lead.get("first_name") or lead.get("lead_name") or email.split("@")[0]
        contact.last_name = lead.get("last_name")
        contact.company_name = lead.get("company_name")
        contact.append("email_ids", {"email_id": email, "is_primary": 1})
        if lead.get("phone"):
            contact.append("phone_nos", {"phone": lead.phone, "is_primary_phone": 1})
        if lead.get("mobile_no"):
            contact.append("phone_nos", {"phone": lead.mobile_no, "is_primary_mobile_no": 1})
    else:
        contact = frappe.get_doc("Contact", name)

    if not any(l.link_doctype == "Lead" and l.link_name == lead.name for l in contact.get("links") or []):
        contact.append("links", {"link_doctype": "Lead", "link_name": lead.name})

    apply_values(contact, values, rules, is_new)

    if language and contact.meta.has_field("custom_preferred_language") and not contact.get(
        "custom_preferred_language"
    ) and frappe.db.exists("Language", language):
        contact.custom_preferred_language = language

    contact.flags.ignore_mandatory = True
    if is_new:
        contact.insert(ignore_permissions=True)
    else:
        contact.save(ignore_permissions=True)
    return contact.name


def mirror_contact_channels(contact) -> None:
    """
    Keep a Contact's email_id/phone/mobile_no from being wiped by its own save.

    Contact derives these three columns from its own ``email_ids``/``phone_nos``
    child tables every time it is saved (``set_primary_email``/``set_primary``
    in core Frappe): if those tables are empty, the column is reset to "". A
    form that maps straight onto ``email_id``, ``phone`` or ``mobile_no`` (a
    form whose target is Contact itself, rather than the Lead's own Contact
    that ``sync_lead_contact`` already handles) never touches those tables, so
    the visitor's address or number was silently discarded once the record
    was saved (Ch.17 FB-10).

    Mirrors the same single-row pattern ``sync_lead_contact`` already uses:
    the first address/number becomes primary, and an address or number
    already present is never duplicated.
    """
    email = (contact.get("email_id") or "").strip()
    if email and not any(
        (row.email_id or "").strip().lower() == email.lower() for row in contact.get("email_ids") or []
    ):
        contact.append("email_ids", {"email_id": email, "is_primary": 0 if contact.get("email_ids") else 1})

    phone = (contact.get("phone") or "").strip()
    if phone and not any(
        (row.phone or "").strip() == phone and row.get("is_primary_phone") for row in contact.get("phone_nos") or []
    ):
        contact.append("phone_nos", {"phone": phone, "is_primary_phone": 1})

    mobile_no = (contact.get("mobile_no") or "").strip()
    if mobile_no and not any(
        (row.phone or "").strip() == mobile_no and row.get("is_primary_mobile_no")
        for row in contact.get("phone_nos") or []
    ):
        contact.append("phone_nos", {"phone": mobile_no, "is_primary_mobile_no": 1})
