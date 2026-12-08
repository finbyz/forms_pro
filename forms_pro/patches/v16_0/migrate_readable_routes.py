import re

import frappe

OLD_RANDOM_ROUTE_RE = re.compile(r"^forms_pro_[A-Za-z0-9]+$")


def execute():
    """Migrate legacy random form routes (forms_pro_XXXX) to readable title-based routes.

    Preserves custom/already-readable routes, deduplicates collisions, and creates
    Website Route Redirect records so existing links do not break.
    """
    forms = frappe.get_all("Form", fields=["name", "title", "route"], order_by="creation asc")
    # Website Route Redirect is a child table of Website Settings (route_redirects), not a standalone DocType,
    # so a redirect is added as a row of Website Settings. Inserting it alone fails on the missing parent.
    settings = frappe.get_doc("Website Settings") if frappe.db.exists("DocType", "Website Settings") else None
    known_sources = {row.source for row in settings.route_redirects} if settings else set()
    redirects_added = False

    for row in forms:
        old_route = (row.get("route") or "").strip()
        if not old_route or not OLD_RANDOM_ROUTE_RE.match(old_route):
            continue

        doc = frappe.get_doc("Form", row["name"])
        new_route = doc.generate_initial_route()
        if not new_route or new_route == old_route or new_route.startswith("forms_pro_"):
            continue

        frappe.db.set_value("Form", doc.name, "route", new_route, update_modified=False)

        if settings:
            source = f"/forms/p/{old_route}"
            if source not in known_sources:
                settings.append(
                    "route_redirects",
                    {
                        "source": source,
                        "target": f"/forms/p/{new_route}",
                        "redirect_http_status": 301,
                        "forward_query_parameters": 1,
                    },
                )
                known_sources.add(source)
                redirects_added = True

    if redirects_added:
        settings.save(ignore_permissions=True)
