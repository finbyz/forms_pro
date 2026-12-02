"""Public form views (FB-33, FB-34)."""

import frappe
from frappe.query_builder.functions import Min, Sum
from frappe.utils import getdate, nowdate

#: A visitor reloading the page counts once per form and hour.
VIEW_DEDUP_SECONDS = 60 * 60


@frappe.whitelist(allow_guest=True, methods=["POST"])  # nosemgrep: frappe-semgrep-rules.rules.security.guest-whitelisted-method
def record_view(route: str) -> bool:
    """Count one view of a published form. Silent: a failed count never blocks the visitor."""
    form = frappe.db.get_value("Form", {"route": route}, ["name", "is_published", "status"], as_dict=True)
    if not form or not form.is_published or form.status == "Archived":
        return False
    ip = getattr(frappe.local, "request_ip", None) or "unknown"
    key = f"forms_pro_view:{form.name}:{ip}"
    if frappe.cache.get_value(key):
        return False
    frappe.cache.set_value(key, 1, expires_in_sec=VIEW_DEDUP_SECONDS)
    add_view(form.name)
    return True


def add_view(form_name: str, day=None, count: int = 1) -> None:
    """Atomically add views to the form's row for that day."""
    day = getdate(day or nowdate())
    name = f"{form_name}-{day}"
    now = frappe.utils.now()
    frappe.db.sql(
        """
        insert into `tabFP Form View Stat`
            (name, form, view_date, views, creation, modified, owner, modified_by, docstatus)
        values (%(name)s, %(form)s, %(day)s, %(count)s, %(now)s, %(now)s, 'Guest', 'Guest', 0)
        on duplicate key update views = views + %(count)s, modified = %(now)s
        """,
        {"name": name, "form": form_name, "day": day, "count": count, "now": now},
    )


def views_between(form_name: str, start_date=None, end_date=None) -> int:
    stat = frappe.qb.DocType("FP Form View Stat")
    query = frappe.qb.from_(stat).select(Sum(stat.views)).where(stat.form == form_name)
    if start_date and end_date:
        query = query.where(stat.view_date[getdate(start_date) : getdate(end_date)])
    total = query.run()
    return int((total[0][0] if total else 0) or 0)


def first_view_date(form_name: str):
    """The first day a view was counted for this form (views are only counted since FB-33)."""
    stat = frappe.qb.DocType("FP Form View Stat")
    first = frappe.qb.from_(stat).select(Min(stat.view_date)).where(stat.form == form_name).run()
    return getdate(first[0][0]) if first and first[0][0] else None
