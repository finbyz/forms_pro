import frappe


def execute():
    """Deduplicate Form.route values before adding a unique index."""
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
        if route not in seen:
            seen.add(route)
            continue

        n = 2
        candidate = f"{route}-{n}"
        while candidate in seen or frappe.db.exists("Form", {"route": candidate}):
            n += 1
            candidate = f"{route}-{n}"
        frappe.db.set_value("Form", row["name"], "route", candidate, update_modified=False)
        seen.add(candidate)
