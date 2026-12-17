import frappe
from frappe import _
from frappe.share import add_docshare, remove

from forms_pro.services.form_settings import public_stylesheet_url
from forms_pro.services.security import captcha as captcha_service
from forms_pro.api.user import get_user
from forms_pro.forms_pro.doctype.form.form import Form
from forms_pro.utils.constants import FORMS_PRO_SYSTEM_FIELDNAMES, UNSUPPORTED_FRAPPE_FIELDTYPES
from forms_pro.utils.permissions import require_permission

from .schema import FormSharedWithResponse


class FormArchivedError(frappe.DoesNotExistError):
    """A visitor opened an archived form (FB-08); the page shows a short notice."""


@frappe.whitelist(allow_guest=True)  # nosemgrep: frappe-semgrep-rules.rules.security.guest-whitelisted-method
def is_login_required(route: str) -> bool:
    """
    Check if login is enabled for a form.

    args:
        route: str - The route of the form to check.

    returns:
        bool - True if login is required, False otherwise.
    """
    login_enabled = frappe.db.get_value(
        doctype="Form",
        filters={"route": route},
        fieldname="login_required",
    )
    return bool(login_enabled)


@frappe.whitelist(allow_guest=True)  # nosemgrep: frappe-semgrep-rules.rules.security.guest-whitelisted-method
def get_form_by_route(route: str) -> dict:
    """
    The public form.

    Serves the published snapshot (Form.active_version) rather than the draft,
    so editing a live form does not change what visitors see until it is
    published again. Falls back to the draft only for forms published before
    versioning existed, otherwise an older form would go blank.
    """
    form_id = frappe.db.get_value("Form", {"route": route}, pluck="name")
    if not form_id:
        frappe.throw(_("Form not found"), frappe.DoesNotExistError)

    # An unpublished or archived form is not there as far as a visitor is
    # concerned. This used to serve it anyway -- the page loaded and could be
    # filled in, and only the submit was refused -- so "Open live form" on a
    # draft, or an old link to a withdrawn form, looked like a working form.
    # Answering exactly as for a route that never existed also avoids telling
    # anyone the form is there at all.
    is_published, status = frappe.db.get_value("Form", form_id, ["is_published", "status"])
    if status == "Archived":
        # FB-08: a link to a withdrawn form says so in one line, instead of
        # claiming the address is wrong. Nothing else about the form is sent.
        frappe.throw(_("This form is no longer available."), FormArchivedError)
    if not is_published:
        frappe.throw(_("Form not found"), frappe.DoesNotExistError)

    # Access Mode, enforced here and not only by the browser's router (FP-SEC-07).
    from forms_pro.services.security.access import assert_can_access

    assert_can_access(
        frappe.db.get_value("Form", form_id, ["access_mode", "login_required"], as_dict=True)
    )

    payload = _form_payload(form_id)

    active_version = payload.get("active_version")
    if active_version:
        published = _published_schema(active_version)
        if published:
            payload.update(published)

    public = _public_view(payload)
    # Lets this visitor attach files to this form -- and only this form
    # (FP-SEC-08). Handed out here because loading the form is what the
    # Access Mode check above already allowed.
    from forms_pro.services.security.upload_claims import issue

    public["upload_token"] = issue(form_id)
    public.update(_public_settings())
    return public


def _public_settings() -> dict:
    """Site-wide settings the public page needs: consent links (FB-28) and analytics (FB-32)."""
    settings = frappe.get_cached_doc("Forms Pro Settings")
    return {
        "default_consent_notice": settings.get("default_consent_notice") or "",
        "terms_url": settings.get("terms_url") or "",
        "privacy_url": settings.get("privacy_url") or "",
        "gtm_container_id": (settings.get("gtm_container_id") or "").strip(),
        "ga_measurement_id": (settings.get("ga_measurement_id") or "").strip(),
    }


#: What a visitor has no need to see: who built the form and how, and where
#: the answers go. None of it is used by the public page.
_PRIVATE_FORM_KEYS = (
    "owner",
    "modified_by",
    "creation",
    "modified",
    "linked_team_id",
    "linked_team_name",
    "primary_team_name",
    "record_strategy",
    "match_field",
    "target_doctype",
    "target_doctype_module",
    "owns_target_doctype",
    "naming_pattern",
    "create_target_fields",
    "notify_on_submission",
    "notification_recipients",
    "notify_record_owner",
    "folder",
)

#: How each field maps onto the target record -- internal plumbing.
_PRIVATE_FIELD_KEYS = ("target_field", "source_type", "mapping_type")


def _public_view(payload: dict) -> dict:
    """The form as a visitor receives it: content and display settings only."""
    from forms_pro.services.field_settings import public_settings

    public = {k: v for k, v in payload.items() if k not in _PRIVATE_FORM_KEYS}
    fields = []
    for f in payload.get("fields") or []:
        row = {k: v for k, v in (f.as_dict() if hasattr(f, "as_dict") else dict(f)).items()
               if k not in _PRIVATE_FIELD_KEYS}
        # Answer-to-value maps and update rules are mapping too (FB-12, FB-23).
        if row.get("field_settings"):
            row["field_settings"] = public_settings(row["field_settings"])
        fields.append(row)
    public["fields"] = fields
    return public


def _published_schema(version_name: str) -> dict | None:
    """Unpack a version snapshot into the shape the renderer expects."""
    version = frappe.db.get_value(
        "FP Form Version", version_name, ["schema_json", "theme_json"], as_dict=True
    )
    schema_json = version.schema_json if version else None
    if not schema_json:
        return None

    try:
        schema = frappe.parse_json(schema_json)
    except Exception:
        frappe.log_error(f"Unreadable schema_json on {version_name}", "Forms Pro publishing")
        return None

    if not schema.get("fields"):
        return None

    return {
        "title": schema.get("title"),
        "description": schema.get("description"),
        "fields": schema.get("fields"),
        "success_title": schema.get("success_title"),
        "success_description": schema.get("success_description"),
        "allow_incomplete": schema.get("allow_incomplete"),
        "login_required": schema.get("login_required"),
        # A version published before these were snapshotted has neither, so
        # fall back to the draft's value rather than dropping the redirect.
        **{
            key: schema[key]
            for key in ("success_mode", "success_redirect_url")
            if key in schema
        },
        # Visitors get the theme that was live when this version was published,
        # not whatever the builder happens to be editing.
        "theme_overrides_json": version.theme_json or None,
        "stylesheet_url": schema.get("stylesheet_url") or "",
        # Published with the version from FB-22/FB-28 on; older versions fall
        # back to the draft's values.
        **{
            key: schema[key]
            for key in (
                "show_consent_notice", "consent_notice", "default_language", "languages", "translations_json",
            )
            if key in schema
        },
    }


@frappe.whitelist()
@require_permission("Form", "read", param="form_id")
def get_form(form_id: str) -> dict:
    """
    The whole form, for people allowed to read it.

    This used to be open to guests, so anyone could ask for any form by id --
    including an unpublished draft -- and get every field, mapping, owner, team
    and setting. Visitors now go through `get_form_by_route`, which serves only
    what the published form needs.
    """
    return _form_payload(form_id)


def _get_form_assigned_team_names(form_or_id: "Form | str") -> str | None:
    """Return comma-separated string of assigned teams for the form.
    E.g. 'Decision Team, Kid Team'.
    """
    if isinstance(form_or_id, str):
        form = frappe.get_doc("Form", form_or_id)
    else:
        form = form_or_id

    teams = []
    seen_ids = set()

    primary_id = getattr(form, "linked_team_id", None)
    if primary_id and frappe.db.exists("FP Team", primary_id):
        primary_name = frappe.db.get_value("FP Team", primary_id, "team_name")
        if primary_name:
            teams.append(primary_name)
            seen_ids.add(primary_id)

    metadata_val = getattr(form, "metadata", None)
    if metadata_val:
        try:
            import json
            meta = json.loads(metadata_val) if isinstance(metadata_val, str) else metadata_val
            extra_ids = meta.get("additional_teams", [])
            for tid in extra_ids:
                if tid and tid not in seen_ids and frappe.db.exists("FP Team", tid):
                    tname = frappe.db.get_value("FP Team", tid, "team_name")
                    if tname:
                        teams.append(tname)
                        seen_ids.add(tid)
        except Exception:
            pass

    return ", ".join(teams) if teams else None


def _form_permissions(form_id: str) -> dict:
    """What the caller may actually do with this form, from the server's own
    checks -- not the data state (published/archived) the screen used before.

    The caller already passed a read check to reach `_form_payload`.
    """
    from forms_pro.utils.permissions import can_read_answers

    can_write = bool(frappe.has_permission("Form", "write", doc=form_id))

    return {
        "read": True,
        "write": can_write,
        "share": bool(frappe.has_permission("Form", "share", doc=form_id)),
        "delete": bool(frappe.has_permission("Form", "delete", doc=form_id)),
        "publish": can_write,
        # export_submissions is gated on Form "write" (see api/export/endpoints.py).
        "export": can_write,
        # Viewing answers (the submissions list) uses the wider can_read_answers
        # rule: an explicit share, team membership, or edit rights on the form.
        "view_answers": can_read_answers(form_id),
    }


def _form_payload(form_id: str) -> dict:
    from forms_pro.services.form_settings import public_watermark

    form: Form = frappe.get_doc(
        "Form",
        form_id,
    )
    return {
        "name": form.name,
        "permissions": _form_permissions(form_id),
        "stylesheet_url": form.get("stylesheet_url") or "",
        "match_field": form.get("match_field"),
        "watermark": public_watermark(),
        "title": form.title,
        "description": form.description,
        "fields": form.fields,
        "route": form.route,
        "is_published": form.is_published,
        "allow_incomplete": form.allow_incomplete,
        "target_doctype": form.target_doctype,
        # Whether this form generated its own DocType or was pointed at one the
        # site already had. The builder says so plainly, because what is safe to
        # change differs entirely between the two: a generated DocType belongs
        # to the form, while Contact or Supplier is shared with the whole site.
        "target_doctype_module": (
            frappe.db.get_value("DocType", form.target_doctype, "module")
            if form.target_doctype and frappe.db.exists("DocType", form.target_doctype)
            else None
        ),
        "owns_target_doctype": bool(form.owns_target_doctype()),
        "success_title": form.success_title,
        "success_description": form.success_description,
        # The Design and Success tabs write these; without them in the payload
        # the builder reloads to defaults and the work looks unsaved.
        "theme_overrides_json": form.get("theme_overrides_json"),
        "success_schema_json": form.get("success_schema_json"),
        "success_redirect_url": form.get("success_redirect_url"),
        # Public key only - the browser needs it to execute reCAPTCHA. The
        # secret never leaves the server.
        "captcha_enabled": captcha_service.is_enabled(),
        "captcha_site_key": captcha_service.get_site_key(),
        "creation": str(form.creation) if getattr(form, "creation", None) else None,
        "modified": str(form.modified) if getattr(form, "modified", None) else None,
        "owner": getattr(form, "owner", None),
        "modified_by": getattr(form, "modified_by", None),
        "status": getattr(form, "status", "Published" if form.is_published else "Draft"),
        "access_mode": getattr(form, "access_mode", "Public"),
        "record_strategy": getattr(form, "record_strategy", "Create New"),
        "create_target_fields": getattr(form, "create_target_fields", 0),
        "naming_pattern": getattr(form, "naming_pattern", ""),
        "login_required": getattr(form, "login_required", 0),
        "linked_team_id": getattr(form, "linked_team_id", None),
        "linked_team_name": _get_form_assigned_team_names(form),
        "primary_team_name": (
            frappe.db.get_value("FP Team", form.linked_team_id, "team_name")
            if getattr(form, "linked_team_id", None)
            else None
        ),
        "theme": getattr(form, "theme", None),
        "active_version": getattr(form, "active_version", None),
        "success_mode": getattr(form, "success_mode", "Designed Page"),
        "notify_on_submission": form.get("notify_on_submission") or 0,
        "notification_recipients": form.get("notification_recipients") or "",
        "notify_record_owner": form.get("notify_record_owner") or 0,
        "show_consent_notice": form.get("show_consent_notice") or 0,
        "consent_notice": form.get("consent_notice") or "",
        "default_language": form.get("default_language") or "",
        "languages": form.get("languages") or "",
        "translations_json": form.get("translations_json") or "",
        "folder": form.get("folder"),
    }


@frappe.whitelist()
@require_permission("Form", "read", param="form_id")
def get_form_for_view(form_id: str) -> dict:
    """Return the form document for the Manage Form page along with overview statistics.

    Requires ``read`` permission on the Form. Returns HTTP 404 when the
    form does not exist and HTTP 403 when the user lacks permission.
    """
    form_data = _form_payload(form_id)

    total_submissions = 0
    submissions_this_week = 0
    recent_submissions = []

    try:
        total_submissions = frappe.db.count("FP Form Submission", {"form": form_id})
    except Exception:
        total_submissions = 0

    try:
        seven_days_ago = frappe.utils.add_days(frappe.utils.now(), -7)
        submissions_this_week = frappe.db.count(
            "FP Form Submission",
            {"form": form_id, "creation": [">=", seven_days_ago]},
        )
    except Exception:
        submissions_this_week = 0

    try:
        subs = frappe.get_all(
            "FP Form Submission",
            filters={"form": form_id},
            fields=["name", "creation", "modified", "status", "owner", "target_doctype", "target_name"],
            order_by="creation desc",
            limit=5,
        )
        for s in subs:
            recent_submissions.append({
                "name": s.name,
                "creation": str(s.creation) if s.get("creation") else None,
                "modified": str(s.modified) if s.get("modified") else None,
                "status": s.get("status") or "Submitted",
                "owner": s.get("owner"),
                "target_doctype": s.get("target_doctype"),
                "target_name": s.get("target_name"),
            })
    except Exception:
        recent_submissions = []

    latest_submission_date = recent_submissions[0]["creation"] if recent_submissions else None
    # Who submitted and which record it made are answers too; a read-only
    # viewer (e.g. a Sales User) keeps the counts but not the list.
    from forms_pro.utils.permissions import can_read_answers

    if not can_read_answers(form_id):
        recent_submissions = []

    form_data["overview_stats"] = {
        "total_submissions": total_submissions,
        "submissions_this_week": submissions_this_week,
        "total_fields": len(form_data.get("fields") or []),
        "latest_submission_date": latest_submission_date,
        "recent_submissions": recent_submissions,
    }

    return form_data


@frappe.whitelist(methods=["POST"])
@require_permission("Form", "write", param="form_id")
def toggle_form_published(form_id: str, is_published: bool | None = None) -> dict:
    """Toggle or set the published status of a form."""
    form = frappe.get_doc("Form", form_id)
    if is_published is None:
        form.is_published = 0 if form.is_published else 1
    else:
        form.is_published = 1 if is_published else 0

    if form.is_published:
        from forms_pro.services.publishing.restrictions import assert_target_allowed

        assert_target_allowed(form.target_doctype)

    form.status = "Published" if form.is_published else "Draft"
    form.save(ignore_permissions=True)

    # Publishing from the overview used to flip the flag and nothing else. A
    # form that had never been published through the builder then had no
    # version at all, so visitors were served the live draft, and the builder
    # reported "Publish changes" for a form that was already up. Republishing
    # an existing version keeps it, the same as the builder's own unpublish
    # and publish do.
    if form.is_published and not form.active_version:
        from forms_pro.services.publishing.compiler import FormCompiler

        FormCompiler(form.name).publish()

    return {
        "is_published": form.is_published,
        "status": form.status,
    }


#: ERPNext DocTypes whose naming is chosen in a settings page, not by the
#: DocType definition. Supplier's definition says "naming series", but ERPNext
#: names suppliers by whatever Buying Settings says -- here, the supplier's name
#: -- so reading only the definition would describe a rule that is never used.
_NAMING_SETTINGS = {
    "Supplier": ("Buying Settings", "supp_master_name", "Buying Settings → Supplier Naming By"),
    "Customer": ("Selling Settings", "cust_master_name", "Selling Settings → Customer Naming By"),
    "Item": ("Stock Settings", "item_naming_by", "Stock Settings → Item Naming By"),
}

#: Frappe's own naming rules, in words an author can act on.
_NAMING_RULE_WORDS = {
    "hash": "A random ID",
    "Random": "A random ID",
    "autoincrement": "An increasing number",
    "Autoincrement": "An increasing number",
    "Prompt": "Typed in by whoever creates the record",
    "By script": "Decided by the DocType's own code",
}


def describe_naming(doctype: str) -> dict:
    """
    How records of an existing DocType are named, as ERPNext actually does it.

    A form never changes this -- the naming belongs to the DocType and every
    other way of creating its records -- so the builder shows it instead of
    offering a pattern that would be ignored.
    """
    meta = frappe.get_meta(doctype)
    series_field = meta.get_field("naming_series")
    series = [s for s in (series_field.options or "").split("\n") if s.strip()] if series_field else []
    configured_in = None
    rule = meta.autoname or ""

    if doctype in _NAMING_SETTINGS:
        settings, fieldname, configured_in = _NAMING_SETTINGS[doctype]
        chosen = frappe.db.get_single_value(settings, fieldname)
        if chosen and chosen != "Naming Series":
            return {
                "summary": f"By {chosen}",
                "series": [],
                "configured_in": configured_in,
            }
        return {"summary": "By naming series", "series": series, "configured_in": configured_in}

    if rule.startswith("naming_series:"):
        return {"summary": "By naming series", "series": series, "configured_in": None}
    if rule.startswith("field:"):
        field = meta.get_field(rule.split(":", 1)[1])
        return {
            "summary": f"By the value of {field.label if field else rule.split(':', 1)[1]}",
            "series": [],
            "configured_in": None,
        }
    if rule.startswith("format:"):
        return {"summary": "By pattern", "series": [rule.split(":", 1)[1]], "configured_in": None}
    if rule and "." in rule and "#" in rule:
        return {"summary": "By pattern", "series": [rule], "configured_in": None}

    words = _NAMING_RULE_WORDS.get(rule) or _NAMING_RULE_WORDS.get(meta.naming_rule or "")
    return {"summary": words or "A random ID", "series": [], "configured_in": None}


@frappe.whitelist()
@require_permission("Form", "read", param="form_id")
def get_target_doctype_info(form_id: str, doctype: str | None = None) -> dict:
    """
    Whether a form generated its target DocType or was pointed at one.

    The builder loads the Form through Frappe's own document fetch, not
    through `get_form`, so values added to that payload never reached it --
    every form was labelled "Existing DocType", including ones whose DocType
    the form itself had created.
    """
    form = frappe.get_doc("Form", form_id)
    target = doctype or form.target_doctype
    exists = bool(target and frappe.db.exists("DocType", target))
    owned = (
        bool(form.owns_target_doctype())
        if exists and target == form.target_doctype
        else bool(exists and frappe.db.get_value("DocType", target, "module") == "User Forms")
    )
    return {
        "doctype": target,
        "module": frappe.db.get_value("DocType", target, "module") if exists else None,
        "owned": owned,
        # Only an existing DocType's naming is described; a form-owned one is
        # named by the form's own pattern, which the builder lets you edit.
        "naming": describe_naming(target) if exists and not owned else None,
    }


@frappe.whitelist()
@require_permission("Form", "write", param="form_id")
def get_form_for_edit(form_id: str) -> dict:
    """Return the form document for the Edit Form page.

    Requires ``write`` permission on the Form. Returns HTTP 404/403 accordingly.
    """
    return _form_payload(form_id)


#: Nobody needs more than this to pick a value, and it stops one request
#: walking a whole table.
_MAX_LINK_OPTIONS = 100


def _public_form_field_options(fieldtypes: tuple[str, ...]) -> set[str]:
    """The `options` of the given field types across published, guest-facing forms."""
    rows = frappe.db.sql(
        """
        SELECT DISTINCT ff.options
        FROM `tabForm Field` ff
        INNER JOIN `tabForm` f ON f.name = ff.parent
        WHERE ff.parenttype = 'Form'
          AND ff.fieldtype IN %(fieldtypes)s
          AND ff.hidden = 0
          AND f.is_published = 1
          AND f.login_required = 0
        """,
        {"fieldtypes": fieldtypes},
    )
    return {row[0] for row in rows if row[0]}


def guest_visible_child_tables() -> set[str]:
    """Child DocTypes a published, guest-facing form asks visitors to fill in."""
    return _public_form_field_options(("Table",))


def _guest_readable_link_targets() -> set[str]:
    """
    Every DocType a visitor is genuinely being asked to choose from.

    A public form with a "Company" Link field has to show company names -- that
    is the field doing its job. So does a Company column *inside* a table on
    that form: the row cannot be filled in without it, and restricting this to
    the form's own fields left those dropdowns empty.

    Anything else is not the visitor's business, and the DocType arrives from
    the browser, so it cannot be taken on trust.
    """
    targets = _public_form_field_options(("Link", "Language"))

    for child in guest_visible_child_tables():
        if not frappe.db.exists("DocType", child):
            continue
        for df in frappe.get_meta(child).fields:
            if df.fieldtype in ("Link", "Table MultiSelect") and df.options:
                targets.add(df.options)
                # A Table MultiSelect stores its choices in a child table of
                # its own, whose single Link column names the real DocType.
                if df.fieldtype == "Table MultiSelect" and frappe.db.exists("DocType", df.options):
                    for inner in frappe.get_meta(df.options).fields:
                        if inner.fieldtype == "Link" and inner.options:
                            targets.add(inner.options)

    return targets


def _doctype_is_offered_by_a_public_form(doctype: str) -> bool:
    return doctype in _guest_readable_link_targets()


@frappe.whitelist(allow_guest=True)  # nosemgrep: frappe-semgrep-rules.rules.security.guest-whitelisted-method
def get_link_field_options(
    doctype: str,
    filters: dict | None = None,
    page_length: int = 20,
) -> list[str]:
    """
    The choices behind a Link field.

    The DocType comes from the browser, so this used to be an open door: the
    endpoint allows guests and `frappe.get_all` does not check permissions, so
    anyone could ask for `User` and read every account on the site. Two things
    close it -- a guest may only list a DocType that a published, guest-facing
    form actually links to, and a signed-in user goes through `get_list`, which
    applies that user's own read permissions.
    """
    if not doctype or not frappe.db.exists("DocType", doctype):
        return []

    is_guest = frappe.session.user == "Guest"

    if is_guest and not _doctype_is_offered_by_a_public_form(doctype):
        frappe.throw(
            _("You are not permitted to list {0}.").format(doctype),
            frappe.PermissionError,
        )

    if is_guest:
        # `for_link_search` was defined for exactly this endpoint but never
        # called, so a guest could hit it without limit. Keyed by IP, not by
        # form route (none is passed here), same budget as before.
        from forms_pro.services.security.rate_limit import for_link_search

        if not for_link_search(frappe.local.request_ip):
            frappe.throw(
                _("Too many requests. Please try again later."),
                frappe.PermissionError,
            )

    meta = frappe.get_meta(doctype)
    title_field = meta.title_field or "name"
    page_length = min(frappe.utils.cint(page_length) or 20, _MAX_LINK_OPTIONS)

    # Filters are a query the caller writes. A visitor filling in a form has no
    # business writing one, so theirs is dropped rather than trusted.
    if is_guest:
        filters = {}
    elif isinstance(filters, str):
        filters = frappe.parse_json(filters)

    query = frappe.get_all if is_guest else frappe.get_list
    return query(
        doctype=doctype,
        filters=filters or {},
        page_length=page_length,
        fields=["name as value", f"{title_field} as label"],
        order_by="modified desc",
    )


@frappe.whitelist()
@require_permission("Form", "read", param="form_id")
def get_form_shared_with(form_id: str) -> list[frappe.Any]:
    """Get list of users with whom a form is shared.

    Requires ``read`` permission on the Form (HTTP 403 otherwise, HTTP 404
    when the form does not exist).
    """
    form: Form = frappe.get_doc("Form", form_id)
    shared_with = form.shared_with()

    shared_with_responses = []

    # Always include the form owner first
    if form.owner:
        owner_user = get_user(form.owner) or {"full_name": form.owner, "user_image": None}
        shared_with_responses.append({
            "email": form.owner,
            "full_name": owner_user.get("full_name") or form.owner,
            "user_image": owner_user.get("user_image"),
            "read": True,
            "write": True,
            "share": True,
            "submit": True,
        })

    for user in shared_with:
        if user["user"] == form.owner:
            continue
        _user = get_user(user["user"])
        if _user is None:
            continue
        user.update(_user)
        shared_with_responses.append(FormSharedWithResponse.model_validate(user).model_dump())

    return shared_with_responses


@frappe.whitelist(methods=["POST"])
@require_permission("Form", "write", param="form_id")
def remove_form_access(form_id: str, user_email: str) -> None:
    """Remove access to a form for a user.

    Requires ``write`` permission on the Form (HTTP 403 otherwise, HTTP 404
    when the form does not exist).

    NOTE (review finding 6, pending client decision): this disagrees with
    ``add_form_access``, which requires ``share`` -- a write-but-not-share
    user can revoke access they could never grant. Which right should control
    sharing is the sharing-permission policy question the review leaves open;
    left as-is rather than deciding it here. See
    reviews/FORMS_PRO_PERMISSIONS_REVIEW_2026-12-08.md.

    Args:
        form_id: The ID of the form to remove access from.
        user_email: The email of the user whose access is being removed.
    """
    return remove(doctype="Form", name=form_id, user=user_email, flags={"ignore_permissions": True})


@frappe.whitelist(methods=["POST"])
@require_permission("Form", "share", param="form_id")
def add_form_access(
    form_id: str,
    user: str,
    read: bool = True,
    write: bool = False,
    share: bool = False,
    submit: bool = False,
) -> None:
    """Grant a user access to a form with the specified permissions.

    Uses ``ignore_share_permission`` so the record can be shared regardless of
    the caller's role-level DocShare permissions - the ``@require_permission``
    decorator enforces that only users with share access on this particular form
    can invoke this endpoint.

    Args:
        form_id: Name of the Form document to share.
        user: Email of the user to grant access to.
        read: Allow the user to read the form (default True).
        write: Allow the user to edit the form (default False).
        share: Allow the user to share the form with others (default False).
        submit: Allow the user to submit the form (default False).

    Raises:
        frappe.PermissionError: HTTP 403, when the caller lacks share access.
        frappe.DoesNotExistError: HTTP 404, when the form does not exist.
    """
    add_docshare(
        doctype="Form",
        name=form_id,
        user=user,
        read=int(read),
        write=int(write),
        share=int(share),
        submit=int(submit),
        flags={"ignore_share_permission": True},
    )


@frappe.whitelist(methods=["POST"])
@require_permission("Form", "share", param="form_id")
def set_form_permission(
    form_id: str,
    user: str,
    permission_to: str,
    value: bool,
) -> None:
    """Toggle a single permission bit for a user on a form.

    Designed for per-toggle updates from the sharing UI - only the specified
    permission field is changed; all other existing permissions are preserved by
    Frappe's ``add_docshare`` merge behaviour.

    Args:
        form_id: Name of the Form document.
        user: Email of the user whose permission is being updated.
        permission_to: Which permission to update. Must be one of:
            ``"read"``, ``"write"``, ``"share"``, ``"submit"``.
        value: ``True`` to grant the permission, ``False`` to revoke it.

    Raises:
        frappe.PermissionError: HTTP 403, when the caller lacks share access.
        frappe.DoesNotExistError: HTTP 404, when the form does not exist.
        frappe.ValidationError: If ``permission_to`` is not a recognised
            permission type.
    """
    # Guard against arbitrary kwargs being forwarded to add_docshare
    allowed_permissions = {"read", "write", "share", "submit"}
    if permission_to not in allowed_permissions:
        frappe.throw(_("Invalid permission type"), frappe.ValidationError)

    add_docshare(
        doctype="Form",
        name=form_id,
        user=user,
        **{permission_to: int(bool(value))},
        flags={"ignore_share_permission": True},
    )


# The targets a form usually writes to. Pinned first in the list so they are
# not lost among the hundreds of other DocTypes a System Manager may see
# (Ch.17 FB-10). A name only appears if the user may actually create it.
PINNED_TARGETS = ("Lead", "Contact", "Customer")


@frappe.whitelist()
def get_doctype_list() -> list[str]:
    """
    The DocTypes this user may point a form at (Lead, Contact, Customer, ...).

    The list used to be read with the user's permission on the DocType
    DocType, which only System Managers have. Anyone else saw an empty list or
    just the DocTypes shared with them (their own generated ones), so a form
    could not be pointed at Lead or Contact. A form writes records, so the test
    is the user's permission to create records of that DocType. Restricted
    targets (User, Role, ...), Single DocTypes and child tables are left out,
    since a form can never use them. Lead, Contact and Customer, when offered
    at all, are always first.
    """
    from forms_pro.services.publishing.restrictions import RESTRICTED_TARGETS

    # Checking create permission for every DocType loads each one's meta, which
    # takes several seconds the first time. A permission change shows up within
    # ten minutes.
    cache_key = f"forms_pro:target_doctypes:{frappe.session.user}"
    if (cached := frappe.cache().get_value(cache_key)) is not None:
        return cached

    roles = frappe.get_roles()
    candidates: set[str] = set()
    shared: set[str] = set()
    if "System Manager" in roles:
        candidates.update(
            frappe.get_all(
                "DocType",
                filters={"istable": 0, "issingle": 0, "is_virtual": 0},
                pluck="name",
                limit_page_length=0,
            )
        )
    else:
        # One query on the permission rules instead of a check per DocType.
        for rule_doctype in ("DocPerm", "Custom DocPerm"):
            candidates.update(
                frappe.get_all(
                    rule_doctype,
                    filters={"role": ("in", roles), "permlevel": 0, "create": 1},
                    pluck="parent",
                    limit_page_length=0,
                    ignore_permissions=True,
                )
            )
        # DocTypes shared with the user, such as the ones their own forms generated.
        shared.update(
            frappe.get_all(
                "DocShare",
                filters={"user": frappe.session.user, "share_doctype": "DocType", "read": 1},
                pluck="share_name",
                limit_page_length=0,
                ignore_permissions=True,
            )
        )
        candidates.update(shared)

    allowed: list[str] = []
    usable = {
        row.name
        for row in frappe.get_all(
            "DocType",
            filters={"name": ("in", list(candidates)), "istable": 0, "issingle": 0, "is_virtual": 0},
            fields=["name"],
            limit_page_length=0,
        )
    } if candidates else set()
    for name in sorted(usable - RESTRICTED_TARGETS):
        if name in shared or frappe.has_permission(name, "create"):
            allowed.append(name)
    pinned = [name for name in PINNED_TARGETS if name in allowed]
    allowed = pinned + [name for name in allowed if name not in PINNED_TARGETS]
    frappe.cache().set_value(cache_key, allowed, expires_in_sec=600)
    return allowed


@frappe.whitelist(allow_guest=True)  # nosemgrep: frappe-semgrep-rules.rules.security.guest-whitelisted-method
def get_doctype_fields(doctype: str = "") -> list:
    """
    The fields of a DocType, for the builder and for rendering table rows.

    Guests reach this because a Table field on a public form draws its columns
    from the child DocType's own schema -- that is what makes linking an
    existing table work without any per-form configuration. They get *only*
    those child tables: the endpoint used to hand anyone the full schema of any
    DocType on the site, `User` and `Salary Slip` included.
    """
    if not doctype or not frappe.db.exists("DocType", doctype):
        return []

    if frappe.session.user == "Guest" and doctype not in guest_visible_child_tables():
        frappe.throw(
            _("You are not permitted to read {0}.").format(doctype),
            frappe.PermissionError,
        )

    doc = frappe.get_doc("DocType", doctype)
    fields = doc.fields

    if frappe.session.user != "Guest" and not doc.istable and not frappe.has_permission(doctype, "read"):
        # Permitted-field filtering only ran when has_permission was True; a
        # logged-in user who simply could not read this DocType fell through
        # to the unfiltered `doc.fields` below and got its full schema.
        frappe.throw(
            _("You are not permitted to read {0}.").format(_(doctype)),
            frappe.PermissionError,
        )

    if frappe.session.user != "Guest" and not doc.istable and frappe.has_permission(doctype, "read"):
        meta = frappe.get_meta(doctype)
        standard = {field.fieldname for field in doc.fields}
        readable = set(meta.get_permitted_fieldnames())
        readable_levels = set(meta.get_permlevel_access(permission_type="read"))
        fields = [
            field for field in meta.fields
            if field.fieldname in standard or (
                not field.hidden and (
                    field.fieldname in readable
                    or (field.fieldtype == "Table MultiSelect" and (field.permlevel or 0) in readable_levels)
                )
            )
        ]
    fields = [
        field
        for field in fields
        # A nested table has no renderer, and a hidden column is not the visitor's to fill in.
        if field.fieldtype not in UNSUPPORTED_FRAPPE_FIELDTYPES
        and field.fieldname not in FORMS_PRO_SYSTEM_FIELDNAMES
        and not (doc.istable and (field.fieldtype == "Table" or field.hidden))
    ]
    if frappe.session.user == "Guest":
        return fields

    from forms_pro.services.mapping.rules import multiselect_link

    result = []
    for field in fields:
        definition = field.as_dict()
        if field.fieldtype == "Table MultiSelect" and field.options:
            link = multiselect_link(field)
            choices = frappe.get_list(link.options, pluck="name", order_by="name asc", limit_page_length=100) if (
                link and frappe.has_permission(link.options, "read")
            ) else []
            definition["form_options"] = "\n".join(choices)
        result.append(definition)
    if doctype == "Lead":
        result.extend(_lead_contact_fields())
    return result


#: Contact columns a Lead form never offers: Forms Pro fills them from the Lead.
_CONTACT_SKIP = {"email_id", "phone", "mobile_no", "first_name", "last_name", "full_name", "status", "user"}


def _lead_contact_fields() -> list[dict]:
    """
    FB-12 / FB-23: a Lead form may also fill the person's Contact, e.g. the
    multi-value interest fields, which only Contact has. They are offered as
    ``contact.<fieldname>`` and labelled "Contact: ...".
    """
    if not frappe.has_permission("Contact", "read"):
        return []
    from forms_pro.services.mapping.rules import multiselect_link

    meta = frappe.get_meta("Contact")
    readable = set(meta.get_permitted_fieldnames())
    readable_levels = set(meta.get_permlevel_access(permission_type="read"))
    fields = []
    for df in meta.fields:
        can_read = df.fieldname in readable or (
            # get_permitted_fieldnames leaves out table fields; same rule as above.
            df.fieldtype == "Table MultiSelect" and (df.permlevel or 0) in readable_levels
        )
        if (
            df.fieldtype in UNSUPPORTED_FRAPPE_FIELDTYPES
            or df.fieldtype in ("Table", "Read Only", "Attach Image", "Image")
            or df.hidden
            or df.read_only
            or df.fieldname in _CONTACT_SKIP
            or not can_read
        ):
            continue
        definition = df.as_dict()
        definition["fieldname"] = f"contact.{df.fieldname}"
        definition["label"] = _("Contact: {0}").format(_(df.label or df.fieldname))
        definition["reqd"] = 0
        if df.fieldtype == "Table MultiSelect" and df.options:
            link = multiselect_link(df)
            choices = frappe.get_list(link.options, pluck="name", order_by="name asc", limit_page_length=100) if (
                link and frappe.has_permission(link.options, "read")
            ) else []
            definition["form_options"] = "\n".join(choices)
        fields.append(definition)
    return fields


@frappe.whitelist(allow_guest=True)  # nosemgrep: frappe-semgrep-rules.rules.security.guest-whitelisted-method
def get_languages() -> list[dict]:
    """
    Enabled languages, for the Language field.

    Frappe autonames Language by `language_code`, so `value` is the code that
    gets stored (matching how `User.language` works) and `label` is the native
    name a visitor recognises. Guest-accessible because public forms need it.
    """
    languages = frappe.get_all(
        "Language",
        filters={"enabled": 1},
        fields=["name", "language_name"],
        order_by="language_name asc",
        limit_page_length=0,
    )
    return [
        {"value": lang.name, "label": lang.language_name or lang.name} for lang in languages
    ]


@frappe.whitelist(allow_guest=True)  # nosemgrep: frappe-semgrep-rules.rules.security.guest-whitelisted-method
def validate_phone(phone_number: str = "", label: str = "") -> dict:
    """
    Validate a phone number using Frappe's exact country-code validator.
    Called by multi-step form navigation and field blur to ensure the validation
    error appears on the specific page where the field is located, not on final submit.
    """
    if not phone_number or not str(phone_number).strip():
        return {"valid": True}

    from frappe.utils import validate_phone_number_with_country_code

    phone = str(phone_number).strip()
    try:
        validate_phone_number_with_country_code(phone, label or "phone")
        return {"valid": True}
    except Exception as e:
        msg = str(e).replace("<strong>", "").replace("</strong>", "").strip()
        if not msg:
            msg = frappe._("Phone Number {0} set in field {1} is not valid.").format(
                phone, label or "phone"
            )
        return {"valid": False, "message": msg}

