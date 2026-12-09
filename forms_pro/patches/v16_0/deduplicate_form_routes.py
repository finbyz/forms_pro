import frappe


def execute():
    """Deduplicate Form.route values before adding a unique index.

    Routes are compared in lowercase, because the MariaDB unique index is case-insensitive
    and a case-only duplicate would make migrate fail when the index is added.

    The oldest form keeps the route; later ones become `route-2`, `route-3`.

    No Website Settings redirect is added for a renamed form. Before this patch the same
    /forms/p/<route> URL already pointed at one of the duplicates, and the oldest form keeps
    it, so a redirect from the old route to `-2` would take over the link of the form that
    kept the route. The old link of a renamed form therefore opens the kept form.
    """
    forms = frappe.get_all(
        "Form",
        fields=["name", "route"],
        order_by="creation asc, name asc",
    )
    seen: set[str] = set()
    for row in forms:
        route = (row.get("route") or "").strip()
        if not route:
            if row.get("route") == "":
                frappe.db.set_value("Form", row["name"], "route", None, update_modified=False)
            continue
        if route.lower() not in seen:
            seen.add(route.lower())
            continue

        n = 2
        candidate = f"{route}-{n}"
        while candidate.lower() in seen or frappe.db.exists("Form", {"route": candidate}):
            n += 1
            candidate = f"{route}-{n}"
        frappe.db.set_value("Form", row["name"], "route", candidate, update_modified=False)
        seen.add(candidate.lower())
