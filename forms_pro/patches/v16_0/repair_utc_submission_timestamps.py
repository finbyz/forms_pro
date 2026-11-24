"""Repair only legacy timestamps whose converted value matches the insertion time."""
import frappe
from frappe.utils import convert_utc_to_system_timezone, get_datetime


def corrected_timestamp(submitted_at, creation):
    if not submitted_at or not creation:
        return None
    submitted, created = get_datetime(submitted_at), get_datetime(creation)
    # Already local, or UTC site: never shift a row twice.
    if abs((submitted - created).total_seconds()) <= 5:
        return None
    converted = convert_utc_to_system_timezone(submitted).replace(tzinfo=None)
    # The old processor assigned utcnow() immediately before insert(). Imported
    # and edited dates without that signature are deliberately left alone.
    return converted if abs((converted - created).total_seconds()) <= 5 else None


def execute():
    after = ""
    while True:
        rows = frappe.get_all("FP Form Submission", filters={"name": [">", after]},
            fields=["name", "submitted_at", "creation"], order_by="name asc", limit_page_length=500)
        for row in rows:
            corrected = corrected_timestamp(row.submitted_at, row.creation)
            if corrected is not None:
                frappe.db.set_value("FP Form Submission", row.name, "submitted_at", corrected, update_modified=False)
        if len(rows) < 500:
            return
        after = rows[-1].name
