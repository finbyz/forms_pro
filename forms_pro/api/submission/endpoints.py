import json
import re
from typing import Any

from urllib.parse import urlparse

import frappe
from frappe import _
from forms_pro.services.field_settings import attach_answers
from forms_pro.services.publishing.published_fields import published_fields, resolve_version
from forms_pro.services.submissions.processor import SubmissionProcessor
from frappe.share import add_docshare

from forms_pro.forms_pro.doctype.form.form import Form
from forms_pro.forms_pro.doctype.form_field.form_field import _DISPLAY_ONLY_FIELDTYPES
from forms_pro.utils.form_generator import SubmissionStatus
from forms_pro.utils.permissions import require_answer_access, require_permission
from forms_pro.api.v1.public.security import check_rate_limit, verify_captcha
from forms_pro.services.submissions import listing

from .schema import UserSubmissionResponse


_BOOLEAN_FIELDTYPES = ("Switch", "Checkbox", "Consent", "Check")
#: Required means "must be ticked" for these.
_MUST_TICK_FIELDTYPES = ("Checkbox", "Consent", "Check")


def _coerce_boolean(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "checked", "on")
    return bool(value)


def _label(field: Any) -> str:
    from forms_pro.services.visitor_language import translated_label

    return translated_label(field)


def _visible_label(field: Any) -> str:
    """A consent label reads "I accept the {link}"; name it as the visitor sees it."""
    from forms_pro.services.visitor_language import translated_label

    label = translated_label(field)
    if "{link}" not in (label or ""):
        return label
    from forms_pro.services.field_settings import settings_of

    consent = settings_of(field).get("consent") or {}
    link_text = consent.get("link_text") or consent.get("link_url") or ""
    return " ".join(label.replace("{link}", str(link_text).strip()).split())


def _attachment_error(form: "Form", field: Any, value: Any) -> str | None:
    """
    An Attach answer may only name files uploaded for this form field (FB-17,
    FB-30), and no more of them than the field allows.
    """
    from forms_pro.services.field_settings import file_urls, upload_rules
    from forms_pro.services.uploads.form_files import pending_files

    urls = file_urls(value)
    if not urls:
        return None
    rules = upload_rules(field)
    if len(urls) > rules["max_files"]:
        return _("{0}: upload at most {1} files.").format(_label(field), rules["max_files"])
    known = set(pending_files(getattr(form, "name", None), field.fieldname, urls))
    if any(url not in known for url in urls):
        return _("{0}: a file is missing. Please upload it again.").format(_label(field))
    return None


def _coerce_field_value(value: Any, fieldtype: str) -> Any:
    """Coerce a submitted value to its comparable type, matching frontend conditionals.ts logic."""
    if value is None or value == "":
        return None
    # Matches isBoolean types in the frontend registry (Switch, Checkbox, Consent, Check)
    if fieldtype in _BOOLEAN_FIELDTYPES:
        if isinstance(value, str):
            v = value.strip().lower()
            return v in ("1", "true", "yes", "checked", "on")
        return bool(value)
    if fieldtype in ("Number", "Currency", "Float", "Int", "Percent"):
        try:
            if isinstance(value, str):
                value = value.replace(",", "").strip()
            return float(value)
        except (TypeError, ValueError):
            return None
    return str(value).strip()


def _evaluate_conditions(conditions: list[dict], form_data: dict, field_map: dict) -> bool:
    """Evaluate AND-joined conditions against submitted form data."""
    for condition in conditions:
        fieldname = condition.get("fieldname")
        operator = condition.get("operator")
        expected_raw = condition.get("value")
        field = field_map.get(fieldname)
        if not field:
            return False

        actual = _coerce_field_value(form_data.get(fieldname), field.fieldtype)
        expected = _coerce_field_value(expected_raw, field.fieldtype)

        is_bool = field.fieldtype in _BOOLEAN_FIELDTYPES
        is_num = isinstance(actual, (int, float)) and isinstance(expected, (int, float))

        if operator == "Is":
            if is_bool or is_num:
                if actual != expected:
                    return False
            else:
                if str(actual or "").strip().lower() != str(expected or "").strip().lower():
                    return False
        elif operator == "Is Not":
            if is_bool or is_num:
                if actual == expected:
                    return False
            else:
                if str(actual or "").strip().lower() == str(expected or "").strip().lower():
                    return False
        elif operator == "Is Empty":
            if actual is not None and actual != "" and actual is not False:
                return False
        elif operator in ("Is Not Empty", "Is Set"):
            if actual is None or actual == "" or actual is False:
                return False
        elif operator == "Contains":
            if actual is None:
                return False
            if str(expected or "").lower() not in str(actual).lower():
                return False
        elif operator == "Does Not Contain":
            if actual is not None and str(expected or "").lower() in str(actual).lower():
                return False
        elif operator == "Is Less Than":
            if actual is None or expected is None or not (actual < expected):
                return False
        elif operator == "Is Less Than Or Equal To":
            if actual is None or expected is None or not (actual <= expected):
                return False
        elif operator == "Is Greater Than":
            if actual is None or expected is None or not (actual > expected):
                return False
        elif operator == "Is Greater Than Or Equal To":
            if actual is None or expected is None or not (actual >= expected):
                return False
        elif operator == "Starts With":
            if actual is None or not str(actual).lower().startswith(str(expected or "").lower()):
                return False
        elif operator == "Does Not Start With":
            if actual is not None and str(actual).lower().startswith(str(expected or "").lower()):
                return False
        elif operator == "Ends With":
            if actual is None or not str(actual).lower().endswith(str(expected or "").lower()):
                return False
        elif operator == "Does Not End With":
            if actual is not None and str(actual).lower().endswith(str(expected or "").lower()):
                return False
    return True


# Format checks mirror the client, because submit_form_response is public and a
# direct API call never runs the browser validation.


def _format_error(field, value) -> str | None:
    if value in (None, "", []):
        return None

    text = str(value).strip()

    if field.fieldtype == "Email":
        # Use Frappe's own validator so a form accepts exactly what the rest of
        # the framework does (requires an @ and a dotted domain).
        from frappe.utils import validate_email_address

        if not validate_email_address(text):
            return _("{0} must be a valid email address").format(_label(field))

    if field.fieldtype == "Phone":
        from frappe.utils import validate_phone_number_with_country_code

        try:
            validate_phone_number_with_country_code(text, _label(field))
        except Exception as e:
            msg = str(e).replace("<strong>", "").replace("</strong>", "").strip()
            return msg or _("Phone Number {0} set in field {1} is not valid.").format(
                text, _label(field)
            )

    limit = int(getattr(field, "max_length", 0) or 0)
    if limit and len(text) > limit:
        return _("{0} must be {1} characters or fewer").format(_label(field), limit)

    if field.fieldtype == "Currency":
        try:
            num = float(text.replace(",", ""))
        except (TypeError, ValueError):
            return _("{0} must be an amount").format(_label(field))

        allow_neg = getattr(field, "allow_negative", 0) if not isinstance(field, dict) else field.get("allow_negative", 0)
        if isinstance(allow_neg, str):
            allow_neg = allow_neg in ("1", "true", "True")
        if not allow_neg and num < 0:
            return _("{0} cannot be negative").format(_label(field))

    if field.fieldtype == "URL":
        # Permissive on the scheme -- people type "example.com" -- but the host
        # has to look like a host. The client checks the same shape.
        candidate = text if "://" in text else f"https://{text}"
        parsed = urlparse(candidate)
        if not parsed.netloc or "." not in parsed.netloc:
            return _("{0} must be a valid URL").format(_label(field))

    if field.fieldtype == "Number":
        try:
            num = float(text)
        except (TypeError, ValueError):
            return _("{0} must be a number").format(_label(field))

        allow_neg = getattr(field, "allow_negative", 0) if not isinstance(field, dict) else field.get("allow_negative", 0)
        if isinstance(allow_neg, str):
            allow_neg = allow_neg in ("1", "true", "True")
        if not allow_neg and num < 0:
            return _("{0} cannot be negative").format(_label(field))

    return None


def _is_step_separator(fieldtype: str) -> bool:
    return fieldtype in ("Page Break", "Tab Break", "Section Break")


def _get_governed_fieldnames(separator_fieldname: str, fields: list, trigger_fieldnames: list[str]) -> list[str]:
    """
    The fields a rule reaches when it points at a step / section.

    Targeting a step means the whole step. A rule triggered from inside the
    step it targets is self-referential -- answering the question would hide
    the question -- so it governs nothing. Kept in step with
    `getGovernedFieldnames` in frontend/src/utils/conditionals.ts; the two
    disagreeing means a field the visitor never saw is demanded on submit.
    """
    in_section = False
    fields_in_section = []
    for f in fields:
        ftype = getattr(f, "fieldtype", None) or (f.get("fieldtype") if isinstance(f, dict) else "")
        fname = getattr(f, "fieldname", None) or (f.get("fieldname") if isinstance(f, dict) else "")
        if _is_step_separator(ftype):
            if fname == separator_fieldname:
                in_section = True
                continue
            elif in_section:
                break
        elif in_section:
            fields_in_section.append(fname)

    if any(t in fields_in_section for t in trigger_fieldnames):
        return []

    return fields_in_section


#: How much text each Frappe column type can actually hold. A Data column is
#: varchar(140); Text is a 64KB TEXT. Going over does not fail politely -- it
#: reaches MySQL, which answers "Data too long for column", and the visitor
#: gets a 500 with no idea which answer was too long.
_COLUMN_LIMITS = {
    "Data": 140,
    "Link": 140,
    "Select": 140,
    "Password": 140,
    "Phone": 140,
    "Read Only": 140,
    "Small Text": 65535,
    "Text": 65535,
}


def _length_error(form_field, target_meta, value) -> str | None:
    """Whether this answer is too long for the column it is headed for."""
    if value in (None, "") or not isinstance(value, str):
        return None

    target = getattr(form_field, "target_field", None) or form_field.fieldname
    column = target_meta.get_field(target) if target_meta else None
    if not column:
        return None

    limit = _COLUMN_LIMITS.get(column.fieldtype)
    # MySQL counts bytes, not characters, so an accented or non-Latin answer
    # can exceed the column while looking short enough.
    if limit and len(value.encode("utf-8")) > limit:
        return _("{0} is too long. Please keep it to {1} characters or fewer.").format(
            _label(form_field), limit
        )
    return None


def _validate_form_response(form: "Form", form_data: dict, fields: list | None = None) -> None:
    """
    Validate required and conditionally-required fields server-side.

    Mirrors the shouldFieldBeVisible / shouldFieldBeRequired logic in
    frontend/src/utils/conditionals.ts so that direct API calls cannot
    bypass frontend validation.

    `fields` is the published version's field list the visitor filled in;
    without it the form's own fields are used.
    """
    fields = form.fields if fields is None else fields
    field_map = {f.fieldname: f for f in fields}
    errors: list[str] = []
    # `getattr`, not attribute access: this runs against a form stub in tests
    # and against forms that have no target at all.
    target_doctype = getattr(form, "target_doctype", None)
    target_meta = (
        frappe.get_meta(target_doctype)
        if target_doctype and frappe.db.exists("DocType", target_doctype)
        else None
    )

    for field in fields:
        if field.fieldtype in _DISPLAY_ONLY_FIELDTYPES:
            continue
        targeting_rules = []
        for other in fields:
            if not other.conditional_logic:
                continue
            try:
                logic = json.loads(other.conditional_logic)
            except (json.JSONDecodeError, TypeError):
                continue

            raw_target = logic.get("target_field") or other.fieldname
            targets = raw_target if isinstance(raw_target, list) else [raw_target]
            trigger_fields = [c.get("fieldname") for c in logic.get("conditions", []) if c.get("fieldname")]

            is_targeted = field.fieldname in targets
            if not is_targeted:
                for tgt in targets:
                    governed = _get_governed_fieldnames(tgt, fields, trigger_fields)
                    if field.fieldname in governed:
                        is_targeted = True
                        break

            if is_targeted:
                targeting_rules.append(logic)

        show_rules = [r for r in targeting_rules if r.get("action") == "Show Field"]
        hide_rules = [r for r in targeting_rules if r.get("action") == "Hide Field"]
        require_rules = [r for r in targeting_rules if r.get("action") == "Require Answer"]

        # Base visibility from field.hidden
        is_visible = not field.hidden

        # 1. Any Hide Field rule satisfied -> hide the field
        for rule in hide_rules:
            if _evaluate_conditions(rule.get("conditions", []), form_data, field_map):
                is_visible = False
                break
        else:
            # 2. If Show Field rules target this field, it is ONLY visible if at least one Show rule passes
            if show_rules:
                is_visible = any(
                    _evaluate_conditions(rule.get("conditions", []), form_data, field_map)
                    for rule in show_rules
                )

        if not is_visible:
            continue

        # A read-only field is displayed but not editable, so it can never be
        # something the visitor failed to fill in.
        is_required = bool(field.reqd) and not getattr(field, "read_only", 0)
        for rule in require_rules:
            if _evaluate_conditions(rule.get("conditions", []), form_data, field_map):
                is_required = True
                break

        value = form_data.get(field.fieldname)
        is_empty = value is None or value == "" or value == []
        # FB-13/FB-18: a required checkbox (a consent above all) must be ticked;
        # an unticked one arrives as False / 0, which is not "empty" above.
        # A Switch stays a yes/no answer where "no" is a valid answer.
        if field.fieldtype in _MUST_TICK_FIELDTYPES and not is_empty:
            is_empty = not _coerce_boolean(value)
        if is_required and is_empty:
            errors.append(_("{0} is required").format(_visible_label(field)))
            continue

        # Attach fields, and the Attach cells of a table.
        problems = [_attachment_error(form, f, v) for f, v in attach_answers([field], form_data)]
        problem = next((p for p in problems if p), None)
        if problem:
            errors.append(problem)
            continue

        problem = _format_error(field, value) or _length_error(field, target_meta, value)
        if problem:
            errors.append(problem)

    if errors:
        frappe.throw("\n".join(errors), frappe.ValidationError)


def _allows_partial_submissions(form) -> bool:
    """The setting as visitors are held to it: from the published version."""
    if form.active_version:
        schema_json = frappe.db.get_value("FP Form Version", form.active_version, "schema_json")
        if schema_json:
            return bool(frappe.parse_json(schema_json).get("allow_incomplete"))
    return bool(form.allow_incomplete)


_TRACKING_URL_MAX_LEN = 2048
_TRACKING_PARAM_MAX_LEN = 140
_TRACKING_PARAM_KEYS = (
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "gclid",
)


def _safe_tracking_url(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    parsed = urlparse(text)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return None
    return text[:_TRACKING_URL_MAX_LEN]


def _sanitize_metadata(raw: dict[str, Any] | str | None) -> dict[str, str]:
    if isinstance(raw, str):
        try:
            raw = frappe.parse_json(raw)
        except Exception:
            return {}
    if not isinstance(raw, dict):
        return {}

    cleaned: dict[str, str] = {}
    source_url = _safe_tracking_url(raw.get("source_url") or raw.get("page_url"))
    if source_url:
        cleaned["source_url"] = source_url

    referrer = _safe_tracking_url(raw.get("referrer"))
    if referrer:
        cleaned["referrer"] = referrer

    # FB-22: the language the visitor read the form in, a short code only.
    language = str(raw.get("language") or "").strip().lower()[:10]
    if re.fullmatch(r"[a-z]{2,3}(-[a-z0-9]{2,8})?", language):
        cleaned["language"] = language

    for key in _TRACKING_PARAM_KEYS:
        val = raw.get(key)
        if val is None:
            continue
        text = str(val).strip()
        if text:
            cleaned[key] = text[:_TRACKING_PARAM_MAX_LEN]

    return cleaned


@frappe.whitelist(allow_guest=True, methods=["POST"])  # nosemgrep: frappe-semgrep-rules.rules.security.guest-whitelisted-method
def submit_form_response(
    form_id: str,
    form_data: list[dict],
    submission_status: str = SubmissionStatus.SUBMITTED.value,
    captcha_token: str | None = None,
    form_version: str | None = None,
    metadata: dict[str, Any] | str | None = None,
) -> str:
    """
    Submit a form response

    Args:
        form_id: The ID of the form
        form_data: The data of the form
        submission_status: The status of the submission: Default is `Submitted`
        form_version: The published version the visitor's page was rendered from

    Returns:
        The name of the submission
    """
    from forms_pro.services.visitor_language import apply_visitor_language

    # FB-22: answer in the language the visitor read the form in.
    prev_lang = getattr(frappe.local, "lang", None)
    apply_visitor_language(_sanitize_metadata(metadata).get("language"))

    try:
        status = SubmissionStatus(submission_status)
    except ValueError:
        frappe.throw(
            _("Invalid submission status: {0}").format(submission_status),
            frappe.ValidationError,
        )

    try:
        form: Form = frappe.get_doc("Form", form_id)

        if not form.is_published:
            frappe.throw(
                _("This form is un-published, so responses are no longer being collected."),
                frappe.PermissionError,
            )

        from forms_pro.services.publishing.restrictions import assert_target_allowed
        from forms_pro.services.security.access import assert_can_access

        assert_target_allowed(form.target_doctype)
        # Drafts included: saving progress is still writing to the form.
        assert_can_access(form)

        if form.status == "Archived":
            frappe.throw(
                _("This form has been archived and is no longer accepting responses."),
                frappe.PermissionError,
            )

        # Guard before any work happens, so a rejected request never creates a
        # submission row or touches the target DocType. A saved draft is the
        # user's own in-progress work, so only real submissions are checked.
        # A draft is only allowed where the form allows partial submissions.
        # The builder hides the "Save draft" button otherwise, but the server
        # took a draft from anyone who sent one. What visitors are held to is
        # the published version, so that is where the setting is read from.
        if status == SubmissionStatus.DRAFT and not _allows_partial_submissions(form):
            frappe.throw(
                _("This form does not accept partial submissions."),
                frappe.PermissionError,
            )

        check_rate_limit(form.route or form_id)
        verify_captcha(captcha_token, action="submit", form_captcha=form.get("require_captcha"))

        if len(json.dumps(form_data, default=str).encode("utf-8")) > 256 * 1024:
            frappe.throw(_("Submission payload is too large."), frappe.ValidationError)

        form_data_dict = {item["fieldname"]: item["value"] for item in form_data}

        # The visitor filled in the published version, so that is what the
        # answers are whitelisted, validated and mapped against -- never the
        # draft the author may be part-way through editing.
        version = resolve_version(form, form_version)
        fields = published_fields(form, version)

        # Whitelist to declared form fields only
        allowed_fieldnames = {f.fieldname for f in fields}
        form_data_dict = {k: v for k, v in form_data_dict.items() if k in allowed_fieldnames}

        if status == SubmissionStatus.SUBMITTED:
            _validate_form_response(form, form_data_dict, fields)

        # Restore site/staff language before post-submit work (e.g. staff notification emails).
        if prev_lang is not None:
            frappe.local.lang = prev_lang

        processor = SubmissionProcessor(
            form_id=form_id,
            form_data=form_data_dict,
            metadata=_sanitize_metadata(metadata),
            status=status.value,
            version=version,
            fields=fields,
        )
        result = processor.process()

        return result["submission_id"]
    except frappe.LinkValidationError as exc:
        # A subclass of ValidationError, so it has to be caught first. Its own
        # wording names the DocType and the missing id, which means nothing to
        # someone who picked from a dropdown.
        _rethrow_for_the_visitor(exc, form_id)
    except frappe.ValidationError:
        # Already phrased for the visitor; let it through untouched.
        raise
    except Exception as exc:
        _rethrow_for_the_visitor(exc, form_id)


#: Failures that come from the database or from the target DocType's own rules
#: rather than from anything the visitor can see. Each used to travel to the
#: browser as a 500 carrying only a class name -- "OperationalError" -- which
#: told the person filling the form nothing and left no Error Log entry when
#: the database itself was the thing that failed.
_RETRYABLE_DB_ERRORS = ("1205", "1213", "2006", "2013", "1040")


def _rethrow_for_the_visitor(exc: Exception, form_id: str) -> None:
    """Report a submission failure in terms the person filling the form can use."""
    text = str(exc)
    name = type(exc).__name__

    frappe.log_error(
        title=f"Forms Pro: submission failed for {form_id}",
        message=frappe.get_traceback(with_context=True),
    )

    if any(code in text for code in _RETRYABLE_DB_ERRORS):
        # A lock timeout, a deadlock or a dropped connection: the transaction is
        # already rolled back, so nothing was half-saved and trying again is
        # safe. Deliberately not retried here -- a second automatic attempt is
        # how one click becomes two records.
        frappe.throw(
            _("The server was busy and could not save your response. Please submit again."),
            frappe.ValidationError,
        )

    if "1406" in text or name in ("DataError", "CharacterLengthExceededError"):
        frappe.throw(
            _("One of your answers is longer than this form can store. Please shorten it."),
            frappe.ValidationError,
        )

    if name == "LinkValidationError":
        frappe.throw(
            _("One of your selections is no longer available. Please re-pick it and submit again."),
            frappe.ValidationError,
        )

    raise exc


@frappe.whitelist()
@require_permission("Form", "read", param="form_id")
def get_user_submissions(form_id: str) -> list[UserSubmissionResponse]:
    """
    Get the submissions for a user

    Args:
        form_id: The ID of the form

    Returns:
        A list of submissions for the user
    """
    return _list_submissions(form_id, owner=frappe.session.user)


@frappe.whitelist()
def get_submission_response(submission_id: str, doctype: str | None = None) -> dict[str, Any]:
    """
    Return one submission with its answers.

    Answers live on FP Form Submission.payload - including fields that are not
    mapped onto the target DocType (notes, ratings, repeating tables), which the
    old target-DocType lookup could never show.

    `doctype` is accepted for backwards compatibility and ignored.
    """
    submission = frappe.get_doc("FP Form Submission", submission_id)

    # Was "write on the form's FP Team", which every Forms Pro User passed for
    # every team through the role (review H2).
    from forms_pro.utils.permissions import can_read_answers

    if not can_read_answers(submission.form):
        frappe.throw(
            _("You do not have permission to read this form's submissions."),
            frappe.PermissionError,
        )

    try:
        answers = frappe.parse_json(submission.payload) or {}
    except Exception:
        answers = {}

    return {
        **answers,
        "name": submission.name,
        "creation": submission.creation,
        "modified": submission.modified,
        "owner": submission.owner,
        "status": submission.status,
        "target_doctype": submission.target_doctype,
        "target_name": submission.target_name,
        "mapping_warnings": submission.get("mapping_warnings") or "[]",
    }


@frappe.whitelist()
def get_submission(submission_doctype: str, submission_name: str) -> dict[str, Any]:
    """
    Get a submission by name. Used usually by the form owner to view the submission details.

    Args:
        submission_name: The name of the submission

    Returns:
        The submission
    """
    submission = frappe.get_doc(submission_doctype, submission_name)

    if not frappe.has_permission(doctype=submission.doctype, ptype="read", doc=submission.name):
        frappe.throw(
            _("You do not have permission to read this submission."),
            frappe.PermissionError,
        )

    return submission.as_dict()


@frappe.whitelist()
@require_permission("Form", "read", param="form_id")
@require_answer_access(param="form_id")
def get_all_submissions(form_id: str) -> list[UserSubmissionResponse]:
    """
    Get a form's most recent submissions.

    Kept for callers that only need a compact recent list. It is capped, because
    a form that has collected for a year must not be able to hand the browser
    every row it holds. Paged and filtered reads go through
    :func:`list_submissions`.

    Args:
        form_id: The ID of the form

    Returns:
        A list of submissions for the form
    """
    return _list_submissions(form_id, limit=listing.MAX_PAGE_LENGTH)


@frappe.whitelist()
@require_permission("Form", "read", param="form_id")
@require_answer_access(param="form_id")
def list_submissions(
    form_id: str,
    filters=None,
    answer_filters=None,
    search: str | None = None,
    order_by: str | None = None,
    limit_start=0,
    limit_page_length=listing.DEFAULT_PAGE_LENGTH,
    fields=None,
    include_payload=False,
) -> dict:
    """One page of a form's submissions, filtered and sorted in SQL.

    ``filters`` apply to the submission's own columns, ``answer_filters`` to the
    form's questions inside the stored payload. The page is always bounded and
    ``total`` counts the filtered set, so the pager stays honest.

    Requires ``read`` on the Form; the query is pinned to it.
    """
    return listing.list_form_submissions(
        form_id,
        filters=filters,
        answer_filters=answer_filters,
        search=search,
        order_by=order_by,
        limit_start=limit_start,
        limit_page_length=limit_page_length,
        fields=fields,
        include_payload=include_payload,
    )


@frappe.whitelist()
@require_permission("Form", "read", param="form_id")
def get_submission_filter_fields(form_id: str) -> dict:
    """Every field an operator may filter this form's submissions by."""
    return listing.submission_filter_fields(form_id)


def _list_submissions(
    form_id: str, owner: str | None = None, limit: int = listing.MAX_PAGE_LENGTH
) -> list[UserSubmissionResponse]:
    """
    Read a form's submissions from FP Form Submission.

    These listings used to query the target DocType for `fp_submission_status`,
    which raises OperationalError whenever that legacy custom field is absent
    (a form pointed at Contact, or at a generated placeholder DocType) and,
    worse, returned every record of that DocType instead of this form's.
    """
    filters: dict = {"form": form_id}
    if owner:
        filters["owner"] = owner

    submissions = frappe.get_all(
        "FP Form Submission",
        filters=filters,
        fields=["name", "creation", "modified", "status", "owner"],
        order_by="creation desc",
        limit=listing.coerce_page_length(limit),
    )

    return [
        UserSubmissionResponse.model_validate(
            {
                "name": s.name,
                "creation": s.creation,
                "modified": s.modified,
                "fp_submission_status": s.status or SubmissionStatus.SUBMITTED.value,
                "owner": s.owner,
            }
        ).model_dump()
        for s in submissions
    ]


@frappe.whitelist()
def get_submission_for_document(doctype: str, docname: str) -> dict | None:
    """
    Find the form submission that produced a given document.

    Someone looking at a Contact in the desk has no way to tell it came from a
    form, let alone see the answers that were not mapped onto the record. This
    resolves the record back to its submission so the desk can link across to
    the Forms Pro submission view, where the full set of answers lives.

    Returns None when the document did not come from a form.
    """
    if not (doctype and docname):
        return None

    if not frappe.has_permission(doctype, "read", docname):
        frappe.throw(_("You do not have read access to this document"), frappe.PermissionError)

    if not frappe.get_meta(doctype).has_field("fp_linked_form"):
        return None

    form_id = frappe.db.get_value(doctype, docname, "fp_linked_form")
    if not form_id or not frappe.db.exists("Form", form_id):
        return None

    submission = frappe.db.get_value(
        "FP Form Submission",
        {"target_doctype": doctype, "target_name": docname},
        ["name", "submitted_at"],
        as_dict=True,
        order_by="creation desc",
    )

    return {
        "form": form_id,
        "form_title": frappe.db.get_value("Form", form_id, "title"),
        "submission": submission.name if submission else None,
        "submitted_at": submission.submitted_at if submission else None,
    }


_SUMMARY_FIELDS = (
    "name", "form", "submitted_at", "source_url", "referrer", "utm_source", "utm_medium",
    "utm_campaign", "utm_term", "utm_content", "gclid", "language", "payload", "form_version",
    "target_doctype", "target_name",
)


@frappe.whitelist()
def get_submission_summary(doctype: str, docname: str) -> dict | None:
    """
    FB-24: every form submission of a Lead or Contact, with where the person
    first came from, where they came from last, and what they asked for last.

    A Contact also sees the submissions of the Leads it is linked to.
    """
    if doctype not in ("Lead", "Contact") or not docname:
        return None
    if not frappe.has_permission(doctype, "read", docname):
        frappe.throw(_("You do not have read access to this document"), frappe.PermissionError)

    sub = frappe.qb.DocType("FP Form Submission")
    condition = (sub.target_doctype == doctype) & (sub.target_name == docname)
    if doctype == "Contact":
        leads = frappe.get_all(
            "Dynamic Link",
            filters={"parenttype": "Contact", "parent": docname, "link_doctype": "Lead"},
            pluck="link_name",
        )
        condition = condition | (sub.contact == docname)
        if leads:
            condition = condition | ((sub.target_doctype == "Lead") & sub.target_name.isin(leads))
    rows = (
        frappe.qb.from_(sub)
        .select(*[sub[f] for f in _SUMMARY_FIELDS])
        .where(condition & (sub.status == "Success"))
        .orderby(sub.submitted_at, order=frappe.qb.desc)
        .limit(50)
        .run(as_dict=True)
    )
    if not rows:
        return None

    titles = {
        r.name: r.title
        for r in frappe.get_all("Form", filters={"name": ["in", list({row.form for row in rows})]}, fields=["name", "title"])
    }

    def source(row):
        return {
            "submission": row.name,
            "form": row.form,
            "form_title": titles.get(row.form) or row.form,
            "submitted_at": row.submitted_at,
            "page_url": row.source_url,
            "referrer": row.referrer,
            "utm_source": row.utm_source,
            "utm_medium": row.utm_medium,
            "utm_campaign": row.utm_campaign,
            "utm_term": row.utm_term,
            "utm_content": row.utm_content,
            "gclid": row.gclid,
            "language": row.language,
        }

    latest = rows[0]
    return {
        "count": len(rows),
        "original": source(rows[-1]),
        "latest": source(latest),
        "request": _answers_of(latest),
        "submissions": [source(row) for row in rows],
    }


def _answers_of(row) -> list[dict]:
    """The latest submission's answers, labelled, for the summary."""
    from forms_pro.services.submissions.after_submit import _display

    try:
        payload = frappe.parse_json(row.payload or "{}") or {}
    except Exception:
        payload = {}
    form = frappe.get_doc("Form", row.form)
    fields = published_fields(form, row.form_version)
    answers = []
    for field in fields:
        if field.fieldtype in _DISPLAY_ONLY_FIELDTYPES or field.fieldtype == "Password":
            continue
        value = payload.get(field.fieldname)
        if value in (None, "", [], False):
            continue
        answers.append({"label": field.label or field.fieldname, "value": _display(field, value)[:500]})
    return answers


def _form_writes_password_to(form: str, fieldname: str) -> bool:
    """Whether a Password field of this form is stored in ``fieldname`` of its target."""
    for row in frappe.get_all(
        "Form Field",
        filters={"parent": form, "parenttype": "Form", "fieldtype": "Password"},
        fields=["fieldname", "target_field"],
    ):
        if (row.target_field or row.fieldname) == fieldname:
            return True
    return False


@frappe.whitelist(methods=["POST"])
def reveal_password_field(doctype: str, docname: str, fieldname: str) -> str:
    """
    Show the value a visitor typed into a Password field.

    Frappe stores a Password field encrypted and hands the desk `***`, and its
    eye icon only unmasks what is being typed -- so an answer already submitted
    could not be read back at all. Storing it as plain text instead would fix
    the symptom by removing the protection, so the value stays encrypted and is
    decrypted only on request, by someone who may already read the record.

    Every reveal is written to the Access Log, because reading someone's
    submitted secret should leave a trace.
    """
    if not (doctype and docname and fieldname):
        frappe.throw(_("Document and field are required"), frappe.ValidationError)

    if not frappe.has_permission(doctype, "read", docname):
        frappe.throw(_("You do not have read access to this document"), frappe.PermissionError)

    meta = frappe.get_meta(doctype)
    field = meta.get_field(fieldname)
    if not field or field.fieldtype != "Password":
        frappe.throw(_("{0} is not a password field").format(fieldname), frappe.ValidationError)

    # Review C1: this used to decrypt any Password field on any DocType for
    # anyone with read on the record -- e.g. a Connected App's client secret.
    # Only a value a visitor typed into a form may be shown, and only to someone
    # who may read that form's answers.
    from forms_pro.utils.permissions import can_read_answers

    form = frappe.db.get_value(doctype, docname, "fp_linked_form") if meta.has_field("fp_linked_form") else None
    if not (
        form
        and frappe.session.user != "Guest"
        and frappe.get_cached_value("User", frappe.session.user, "user_type") == "System User"
        and _form_writes_password_to(form, fieldname)
        and can_read_answers(form)
    ):
        frappe.throw(_("This value can only be shown for a form's answer you may read."), frappe.PermissionError)

    from frappe.core.doctype.access_log.access_log import make_access_log
    from frappe.utils.password import get_decrypted_password

    make_access_log(
        doctype=doctype,
        document=docname,
        columns=fieldname,
        method="forms_pro.api.submission.reveal_password_field",
    )

    return get_decrypted_password(doctype, docname, fieldname, raise_exception=False) or ""
