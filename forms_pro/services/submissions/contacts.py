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
