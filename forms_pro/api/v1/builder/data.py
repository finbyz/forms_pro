import frappe
from frappe import _
from frappe.share import add_docshare

from forms_pro.services.submissions import listing
from forms_pro.utils.permissions import require_answer_access, require_permission


@frappe.whitelist()
@require_permission("Form", "read", param="form_name")
@require_answer_access(param="form_name")
def get_submissions(
    form_name,
    limit=listing.DEFAULT_PAGE_LENGTH,
    offset=0,
    filters=None,
    answer_filters=None,
    search=None,
    order_by=None,
    include_payload=True,
):
    """One page of a form's submissions for the builder's Submissions tab.

    ``frappe.has_permission("Form", ptype="read")`` used to guard this: a
    DocType-level check that every Forms Pro user passes, so any form id
    returned any other team's submissions. The check is now on the specific
    form, and the query is pinned to it.

    Filtering and sorting run in SQL. The tab previously filtered the loaded
    page in the browser, which searched the first fifty rows and presented the
    answer as if it had searched them all.
    """
    page = listing.list_form_submissions(
        form_name,
        filters=filters,
        answer_filters=answer_filters,
        search=search,
        order_by=order_by or "submitted_at desc",
        limit_start=offset,
        limit_page_length=limit,
        include_payload=include_payload,
    )
    return {
        "submissions": page["rows"],
        "total": page["total"],
        "limit": page["limit_page_length"],
        "offset": page["limit_start"],
        "has_more": page["has_more"],
        "page_lengths": page["page_lengths"],
    }


@frappe.whitelist()
@require_permission("Form", "read", param="form_name")
def get_versions(form_name):
    """Fetch all immutable published versions for a form."""

    versions = frappe.get_all(
        "FP Form Version",
        filters={"form": form_name},
        fields=[
            "name",
            "version_number",
            "published_at",
            "published_by",
            "schema_hash",
        ],
        order_by="version_number desc",
    )

    return {"versions": versions}


@frappe.whitelist(methods=["POST"])
@require_permission("Form", "read", param="form_name")
def duplicate_form(form_name):
    """Duplicate a form as a new Draft.

    Creating needs the DocType permission, but copying also reads the source,
    so the caller must hold ``read`` on that specific form -- otherwise a
    duplicate is a way to read a form you were never given.
    """
    # FB-37: Forms Pro users create forms through their role, not a DocType
    # permission (see form_generator.create_form), so they may duplicate too.
    from forms_pro.utils.form_generator import FORMS_PRO_ROLE

    if FORMS_PRO_ROLE not in frappe.get_roles() and not frappe.has_permission("Form", ptype="create"):
        frappe.throw(_("You are not allowed to create forms."), frappe.PermissionError)

    source = frappe.get_doc("Form", form_name)
    source.check_permission("read")

    new_doc = frappe.copy_doc(source)
    new_doc.title = _("{0} (Copy)").format(source.title)
    new_doc.status = "Draft"
    new_doc.is_published = 0
    new_doc.active_version = None
    new_doc.route = ""  # before_insert gives the copy its own route
    if source.owns_target_doctype():
        # A form that owns its DocType rewrites that DocType's columns on every
        # save. Sharing it would let the copy's author change the original's
        # records, so the copy gets a DocType of its own (review M2).
        new_doc.target_doctype = _new_owned_doctype(new_doc.title, source.linked_team_id)
    new_doc.insert(ignore_permissions=True)
    # The person who made the copy must be able to open it, as with a new form.
    add_docshare(
        "Form", new_doc.name, user=frappe.session.user, read=1, write=1, share=1,
        flags={"ignore_share_permission": True},
    )
    frappe.db.commit()

    return {"name": new_doc.name, "title": new_doc.title}


def _new_owned_doctype(title: str, team_id: str | None) -> str:
    """Create an empty "User Forms" DocType for a copied form, named after its title."""
    import re

    from forms_pro.utils.form_generator import FormGenerator

    # DocType names allow letters, digits, spaces, "_" and "-" and start with a letter.
    base = " ".join(re.sub(r"[^\w -]+", " ", title or "").split())[:55].strip()
    if not base or not base[0].isalpha():
        base = f"Form {base}".strip()
    name, n = base, 2
    while frappe.db.exists("DocType", name):
        name, n = f"{base} {n}", n + 1
    generator = FormGenerator(team_id=team_id, form_name=name)
    generator._initialize_doctype()
    return generator.doctype.name


@frappe.whitelist(methods=["POST"])
@require_permission("Form", "write", param="form_name")
def restore_form(form_name):
    """FB-08: bring an archived form back as a Draft. Publish it again to reopen it."""
    if frappe.db.get_value("Form", form_name, "status") != "Archived":
        frappe.throw(_("Only an archived form can be restored."))
    frappe.db.set_value("Form", form_name, {"status": "Draft", "is_published": 0})
    frappe.db.commit()
    return {"status": "Draft", "form": form_name}


@frappe.whitelist(methods=["POST"])
@require_permission("Form", "delete", param="form_name")
def delete_form(form_name):
    """
    FB-38: delete a form that never collected an answer.

    A form with submissions is archived instead: deleting it would orphan the
    answers and the records they created.
    """
    if frappe.db.exists("FP Form Submission", {"form": form_name}):
        frappe.throw(
            _("This form has submissions, so it cannot be deleted. Archive it instead."),
            title=_("Form has submissions"),
        )
    for version in frappe.get_all("FP Form Version", filters={"form": form_name}, pluck="name"):
        frappe.delete_doc("FP Form Version", version, ignore_permissions=True, force=True)
    frappe.db.delete("FP Form View Stat", {"form": form_name})
    form = frappe.get_doc("Form", form_name)
    # Only a DocType generated for this form (module "User Forms", custom) may go
    # with it. Contact, Lead and other app DocTypes are never deleted, and neither
    # is a generated DocType another form still targets.
    generated_doctype = form.target_doctype if form.owns_target_doctype() else None
    if generated_doctype and frappe.db.exists(
        "Form", {"target_doctype": generated_doctype, "name": ("!=", form_name)}
    ):
        generated_doctype = None
    frappe.delete_doc("Form", form_name)
    if generated_doctype:
        frappe.delete_doc("DocType", generated_doctype, ignore_permissions=True, force=True)
    return {"deleted": form_name}


@frappe.whitelist(methods=["POST"])
@require_permission("Form", "write", param="form_name")
def archive_form(form_name):
    """Archive a form - soft-delete that hides from public routes.

    Sets both ``status`` and ``is_published`` so the form is completely
    offline: the public load endpoint rejects it on ``is_published``, and the
    submit endpoint rejects it on ``status == 'Archived'``.
    """

    frappe.db.set_value("Form", form_name, {"status": "Archived", "is_published": 0})
    frappe.db.commit()

    return {"status": "Archived", "form": form_name}


#: Everything a version snapshot records about one field. Kept in step with
#: `FormCompiler.SCHEMA_FIELD_PROPS`; a property missing here is a property the
#: revert silently drops.
_REVERTED_FIELD_PROPS = (
    "field_key",
    "fieldname",
    "label",
    "fieldtype",
    "reqd",
    "hidden",
    "read_only",
    "options",
    "default",
    "placeholder",
    "max_length",
    "description",
    "conditional_logic",
    "allow_negative",
    "field_settings",
    "row_index",
    "column_index",
    "cell_index",
)

#: Form-level properties the snapshot carries, under the names the Form uses.
_REVERTED_FORM_PROPS = (
    "title",
    "description",
    "success_title",
    "success_description",
    "allow_incomplete",
    "login_required",
    "stylesheet_url",
    "show_consent_notice",
    "consent_notice",
    "default_language",
    "languages",
    "translations_json",
)


@frappe.whitelist(methods=["POST"])
@require_permission("Form", "write", param="form_name")
def revert_to_version(form_name, version_name):
    """
    Put the draft back the way it was when this version was published.

    Restores the fields and their layout, the form's own text, the theme, the
    success page and the runtime settings -- everything the snapshot holds.

    Two things are deliberately left alone:

    * The route. It is the form's address, not its content: links, embeds and
      QR codes already out in the world point at it, and quietly moving them is
      a worse outcome than a route that no longer matches the version.
    * Publication. Visitors keep getting the version that is live until the
      author publishes again, so reverting the draft is never a way to take a
      form down by accident.

    This used to read the snapshot, discard it, and flip the form to Draft --
    which reported success while changing nothing the author could see, and
    made a published form look unpublished in the builder.
    """

    version_doc = frappe.get_doc("FP Form Version", version_name)

    if version_doc.form != form_name:
        frappe.throw(_("Version does not belong to this form."))

    schema = frappe.parse_json(version_doc.schema_json or "{}")
    if not schema.get("fields"):
        frappe.throw(
            _("Version {0} has no readable snapshot to restore.").format(
                version_doc.version_number
            )
        )

    mapping = frappe.parse_json(version_doc.mapping_json or "{}")
    runtime = frappe.parse_json(version_doc.runtime_settings_json or "{}")

    # How each field reached the target record lives in the mapping half of the
    # snapshot, keyed by field_key, not in the schema half.
    mapped = {
        row.get("field_key"): row
        for row in (mapping.get("fields") or [])
        if row.get("field_key")
    }

    form_doc = frappe.get_doc("Form", form_name)

    for prop in _REVERTED_FORM_PROPS:
        if prop in schema:
            form_doc.set(prop, schema[prop])

    form_doc.theme_overrides_json = version_doc.theme_json or "{}"
    form_doc.success_schema_json = version_doc.success_schema_json or "{}"

    for prop in ("access_mode", "record_strategy", "success_mode", "match_field"):
        if prop in runtime:
            form_doc.set(prop, runtime[prop])
    form_doc.stylesheet_url = schema.get("stylesheet_url") or ""
    if "match_field" not in runtime:
        form_doc.match_field = None

    # The snapshot is the whole field list, so the draft's rows are replaced
    # rather than merged: a field added since the version has to disappear.
    form_doc.set("fields", [])
    for position, snapshot in enumerate(
        sorted(schema["fields"], key=lambda f: f.get("idx") or 0), start=1
    ):
        row = {prop: snapshot.get(prop) for prop in _REVERTED_FIELD_PROPS}
        row["idx"] = position

        mapping_row = mapped.get(snapshot.get("field_key"))
        if "target_field" in snapshot:
            # Snapshots carry each field's mapping themselves now; the mapping
            # half is keyed by field_key, which older rows never received.
            for prop in ("target_field", "source_type", "mapping_type"):
                row[prop] = snapshot.get(prop)
            row["source_type"] = row["source_type"] or "Form Field"
            row["mapping_type"] = row["mapping_type"] or "Direct"
        elif mapping_row:
            row["source_type"] = "Target Field"
            row["target_field"] = mapping_row.get("target_fieldname")
            row["mapping_type"] = mapping_row.get("mapping_type") or "Direct"
        else:
            # Only Target Field rows are recorded in the mapping, so anything
            # absent from it was not bound to a column.
            row["source_type"] = "Form Field"

        form_doc.append("fields", row)

    # No explicit commit: Frappe commits the request once it succeeds, so the
    # whole revert lands or none of it does. Committing here would also escape
    # the rollback tests rely on, leaving rows behind between runs.
    form_doc.save(ignore_permissions=True)

    return {
        "message": _("Draft reverted to version {0}").format(version_doc.version_number),
        "version_number": version_doc.version_number,
        "field_count": len(form_doc.fields),
    }
