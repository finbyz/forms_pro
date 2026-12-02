import functools
from collections.abc import Callable

import frappe
from frappe import _


def can_read_answers(form_name: str, user: str | None = None) -> bool:
    """Whether a user may read the answers visitors gave on this form.

    Read on Form is not enough: since FB-38 every Sales User has role-level
    read on all forms (to see the Forms list, as with Reach Segments), and the
    answers hold the visitors' personal data. Answers need edit rights on the
    form (its builders, Marketing Manager), an explicit share of this form, or
    membership of its team -- the same people who could read them before.
    """
    user = user or frappe.session.user
    if user == "Administrator" or "System Manager" in frappe.get_roles(user):
        return True
    if frappe.has_permission("Form", ptype="write", doc=form_name, user=user):
        return True
    shared = frappe.get_all(
        "DocShare",
        filters={"share_doctype": "Form", "share_name": form_name, "read": 1},
        or_filters={"user": user, "everyone": 1},
        limit=1,
        pluck="name",
    )
    if shared:
        return True
    team = frappe.db.get_value("Form", form_name, "linked_team_id")
    return bool(team) and frappe.get_doc("FP Team", team).is_team_member(user)


def require_answer_access(param: str = "form_id") -> Callable:
    """Refuse the call unless the user may read the form's answers (see can_read_answers)."""

    def decorator(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def wrapper(**kwargs):
            form_name = kwargs.get(param)
            if not form_name or not can_read_answers(form_name):
                frappe.throw(
                    _("You do not have permission to read this form's submissions."),
                    frappe.PermissionError,
                    title=_("Access Denied"),
                )
            return fn(**kwargs)

        return wrapper

    return decorator


def require_permission(doctype: str, ptype: str = "read", param: str = "name") -> Callable:
    """Enforce frappe.has_permission(doctype, ptype, kwargs[param]) before fn runs.

    Raises:
        frappe.DoesNotExistError (HTTP 404): when ptype != "create" and the
            referenced document does not exist.
        frappe.PermissionError (HTTP 403): when the user lacks the permission.

    Args:
        doctype: DocType to check against.
        ptype:   Permission type ("read", "write", "share", "delete", "create").
        param:   Keyword-argument name carrying the docname. Ignored for "create".
    """

    def decorator(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def wrapper(**kwargs):
            doc_name = kwargs.get(param) if ptype != "create" else None

            if ptype != "create" and doc_name and not frappe.db.exists(doctype, doc_name):
                frappe.throw(
                    _("{0} {1} not found").format(_(doctype), doc_name),
                    frappe.DoesNotExistError,
                    title=_("Not Found"),
                )

            allowed = frappe.has_permission(doctype=doctype, ptype=ptype, doc=doc_name)
            if not allowed:
                frappe.throw(
                    _("You do not have {0} permission on {1}").format(_(ptype), _(doctype)),
                    frappe.PermissionError,
                    title=_("Access Denied"),
                )

            return fn(**kwargs)

        return wrapper

    return decorator
