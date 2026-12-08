import frappe
from frappe import _

@frappe.whitelist()
def inspect_doctype(doctype):
    """
    Returns the capabilities of the selected target DocType.
    """
    from forms_pro.utils.form_generator import FORMS_PRO_ROLE

    if FORMS_PRO_ROLE not in frappe.get_roles(frappe.session.user):
        # This is an authoring tool (choosing a form's target DocType) with no
        # check at all before: any logged-in user could probe any DocType on
        # the site for its shape, "User" and "Salary Slip" included.
        frappe.throw(
            _("You need the Forms Pro User role to do this."),
            frappe.PermissionError,
        )

    if not frappe.db.exists("DocType", doctype):
        frappe.throw(f"DocType {doctype} does not exist.")

    meta = frappe.get_meta(doctype)
    
    # System/Security-Sensitive DocTypes
    denylist = ["User", "Role", "System Settings", "DocType", "Custom Field", "Server Script", "OAuth Client"]
    if doctype in denylist:
        return {
            "supported": False,
            "reason": "This is a system/security-sensitive DocType and cannot be used as a public form target."
        }
        
    capabilities = {
        "supported": True,
        "is_submittable": meta.is_submittable,
        "issingle": meta.issingle,
        "istable": meta.istable,
        "is_virtual": meta.is_virtual,
        "can_create": not meta.issingle and not meta.istable,
        "can_update": True,
        "supports_attachments": True,
    }
    
    return capabilities
