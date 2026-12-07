import re

import frappe

OLD_RANDOM_ROUTE_RE = re.compile(r"^forms_pro_[A-Za-z0-9]+$")


def execute():
    """Migrate legacy random form routes (forms_pro_XXXX) to readable title-based routes.

    Preserves custom/already-readable routes, deduplicates collisions, and creates
    Website Route Redirect records so existing links do not break.
    """
    forms = frappe.get_all("Form", fields=["name", "title", "route"], order_by="creation asc")
    has_redirect_doctype = frappe.db.exists("DocType", "Website Route Redirect")

    for row in forms:
        old_route = (row.get("route") or "").strip()
        if not old_route or not OLD_RANDOM_ROUTE_RE.match(old_route):
            continue

        doc = frappe.get_doc("Form", row["name"])
        new_route = doc.generate_initial_route()
        if not new_route or new_route == old_route:
            continue

        frappe.db.set_value("Form", doc.name, "route", new_route, update_modified=False)

        if has_redirect_doctype:
            source = f"/forms/p/{old_route}"
            target = f"/forms/p/{new_route}"
            if not frappe.db.exists("Website Route Redirect", {"source": source}):
                frappe.get_doc({
                    "doctype": "Website Route Redirect",
                    "source": source,
                    "target": target,
                    "redirect_http_status": 301,
                }).insert(ignore_permissions=True)
