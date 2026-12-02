import frappe
from frappe import _

DISPLAY_FIELDS = {"Heading 1", "Heading 2", "Heading 3", "Page Break", "Paragraph"}
#: Answers Forms Pro handles itself instead of writing them to a target column (FB-28).
SELF_HANDLED_FIELDS = {"Subscriptions"}
MATCH_FIELD_TYPES = {"Data", "Link", "Select", "Phone", "Int"}
#: Choice fields that may fill a multi-value (Table MultiSelect) target (FB-12).
CHOICE_FIELDS = {"Multiselect", "Select", "Radio"}


def effective_target(field, meta):
    if field.fieldtype in DISPLAY_FIELDS:
        return None
    target = field.get("target_field") or field.fieldname
    if meta.has_field(target) and (field.get("mapping_type") or "Direct") in ("Direct", "Constant"):
        definition = meta.get_field(target)
        if definition.fieldtype == "Table" and field.fieldtype != "Table":
            return None
        if definition.fieldtype == "Table MultiSelect" and not (
            field.fieldtype == "Table"
            or (field.fieldtype in CHOICE_FIELDS and field.get("target_field"))
        ):
            return None
        return target
    return None



def multiselect_link(definition):
    child = frappe.get_meta(definition.options)
    return next((df for df in child.fields if df.fieldtype == "Link" and df.options), None)


def multiselect_rows(definition, field, value):
    """Turn allowed form choices into child rows for a Table MultiSelect."""
    link = multiselect_link(definition)
    if not link:
        frappe.throw(_("Configure a Link field for {0}.").format(definition.label))
    from forms_pro.services.field_settings import settings_of

    if isinstance(value, str) and value.startswith("["):
        try:
            value = frappe.parse_json(value)
        except Exception:
            pass
    values = value if isinstance(value, list) else [value]
    offered = {option.strip() for option in (field.options or "").splitlines() if option.strip()}
    # An answer mapped to another value (FB-12) arrives here already mapped.
    value_map = settings_of(field).get("value_map") or {}
    if isinstance(value_map, dict):
        offered |= {str(v).strip() for v in value_map.values() if str(v or "").strip()}
    selected = {}
    for item in values:
        if field.fieldtype == "Table" and isinstance(item, dict):
            item = item.get(link.fieldname)
        if not isinstance(item, str) or not item.strip():
            if item in (None, ""):
                continue
            frappe.throw(_("Choose a valid option for {0}.").format(field.label))
        item = item.strip()
        if field.fieldtype in CHOICE_FIELDS and item not in offered:
            frappe.throw(_("Choose an offered option for {0}.").format(field.label))
        selected[item] = None
    if not selected:
        return []

    available = set(frappe.get_all(link.options, filters={"name": ["in", list(selected)]}, pluck="name"))
    if selected.keys() - available:
        frappe.throw(_("An option for {0} no longer exists.").format(field.label))
    return [{link.fieldname: item} for item in selected]


def mapping_warnings(form, fields=None, payload=None, strategy=None):
    if (strategy or form.record_strategy) == "Collect Submission Only" or not form.target_doctype:
        return []
    meta = frappe.get_meta(form.target_doctype)
    warnings = []
    for field in fields if fields is not None else form.fields:
        if field.fieldtype in DISPLAY_FIELDS or field.fieldtype in SELF_HANDLED_FIELDS or effective_target(field, meta):
            continue
        if form.target_doctype == "Lead" and (field.get("target_field") or "").startswith("contact."):
            # Written to the Lead's Contact (FB-23).
            continue
        if payload is not None:
            value = field.get("default") if field.get("hidden") or field.get("read_only") or field.get("mapping_type") == "Constant" else payload.get(
                field.fieldname, payload.get(field.get("field_key"))
            )
            if value in (None, "", []):
                continue
        warnings.append({
            "fieldname": field.fieldname,
            "label": field.label or field.fieldname,
            "message": _("{0}: answer is saved only in the submission, not in {1}.").format(
                field.label or field.fieldname, form.target_doctype
            ),
        })
    return warnings


def matching_field(form, fields, strategy, configured=None):
    if strategy == "Collect Submission Only":
        return None
    if form.target_doctype == "Lead":
        target = "email_id"
    elif strategy == "Update Existing":
        target = configured if configured is not None else form.get("match_field")
        if not target:
            frappe.throw(_("Choose a target field for matching existing records."))
    else:
        return None
    meta = frappe.get_meta(form.target_doctype)
    definition = meta.get_field(target)
    if not definition or definition.fieldtype not in MATCH_FIELD_TYPES:
        frappe.throw(_("Choose a valid target field for matching existing records."))
    if not any(effective_target(field, meta) == target for field in fields):
        if form.target_doctype == "Lead":
            frappe.throw(_(
                "Add the Email field from the DocType tab, or map an existing form field to Lead's Email, "
                "then publish again. Email is required to match existing Leads and avoid duplicates."
            ), title=_("Email field is missing"))
        frappe.throw(_(
            "Add or map a form field to {0} on {1} before publishing. "
            "This field is needed to match existing records."
        ).format(definition.label or target, form.target_doctype), title=_("Matching field is missing"))
    return target
