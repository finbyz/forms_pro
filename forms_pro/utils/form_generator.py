import re
import unicodedata
from enum import Enum

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import CustomField
from frappe.share import add_docshare

FORMS_PRO_ROLE = "Forms Pro User"


@frappe.whitelist(methods=["POST"])
def create_form_with_doctype(
    team_id: str | None = None,
    doctype: str | None = None,
    form_name: str | None = None,
    folder: str | None = None,
    pages: str | None = None,
):
    roles = frappe.get_roles(frappe.session.user)
    if FORMS_PRO_ROLE not in roles:
        frappe.throw(
            _("You need the Forms Pro User role to create forms. Ask your administrator."),
            frappe.PermissionError,
        )

    if not doctype:
        frappe.throw(_("Select a DocType for the form."))
    _require_target_access(doctype)
    team_id = team_id or default_team_id()
    if not team_id:
        frappe.throw(_("No Forms Pro team is available for your user."))
    _require_team_membership(team_id)
    folder = folder or None
    if folder and not frappe.db.exists("FP Form Folder", folder):
        frappe.throw(_("Folder {0} does not exist").format(folder))

    try:
        form_generator = FormGenerator(
            team_id=team_id,
            target_doctype=doctype,
            form_name=form_name,
            folder=folder,
            pages=pages,
        )
        form_generator.generate()
    except (frappe.DuplicateEntryError, frappe.ValidationError):
        raise
    except Exception as e:
        frappe.log_error(f"Error creating form with doctype: {doctype} - {e}")
        frappe.throw(
            _("Error creating form with doctype: {0} - {1}").format(doctype, str(e)),
        )

    return {
        "doctype": form_generator.doctype.name,
        "form_document": form_generator.form_document.name,
    }


def default_team_id() -> str | None:
    """The user's current Forms Pro team, so a create dialog need not ask for one."""
    from forms_pro.utils.teams import get_user_teams

    teams = get_user_teams(create_if_empty=True)
    current = next((team for team in teams if team.get("is_current")), teams[0] if teams else None)
    return current and current["name"]


def _require_team_membership(team_id: str) -> None:
    """A form can only be planted in a team the caller actually belongs to.

    `team_id` used to be taken from the request with no check: anyone who knew
    or guessed another team's id could create a form in it.
    """
    from forms_pro.utils.team_access import require_member

    require_member(team_id)


def _require_target_access(doctype: str) -> None:
    """A form may only be pointed at a DocType its author may create records in.

    The create dialog only offers such DocTypes (see get_doctype_list), but the
    method is callable on its own, so the same rule is checked here. A DocType
    shared with the author, such as one their own form generated, also counts.
    """
    from forms_pro.services.publishing.restrictions import assert_target_allowed

    assert_target_allowed(doctype)
    if frappe.has_permission(doctype, "create"):
        return
    if frappe.db.exists(
        "DocShare",
        {"user": frappe.session.user, "share_doctype": "DocType", "share_name": doctype, "read": 1},
    ):
        return
    frappe.throw(
        _("You may not create {0} records, so a form cannot save its answers there.").format(_(doctype)),
        frappe.PermissionError,
    )


@frappe.whitelist(methods=["POST"])
def create_form(
    team_id: str | None = None,
    form_name: str | None = None,
    folder: str | None = None,
    pages: str | None = None,
):
    roles = frappe.get_roles(frappe.session.user)
    if FORMS_PRO_ROLE not in roles:
        frappe.throw(
            _("You need the Forms Pro User role to create forms. Ask your administrator."),
            frappe.PermissionError,
        )

    team_id = team_id or default_team_id()
    if not team_id:
        frappe.throw(_("No Forms Pro team is available for your user."))
    _require_team_membership(team_id)
    if not form_name:
        frappe.throw(_("Enter a form name."))
    folder = folder or None
    if folder and not frappe.db.exists("FP Form Folder", folder):
        frappe.throw(_("Folder {0} does not exist").format(folder))

    try:
        form_generator = FormGenerator(team_id=team_id, form_name=form_name, folder=folder, pages=pages)
        form_generator.generate()
    except (frappe.DuplicateEntryError, frappe.ValidationError):
        raise
    except Exception as e:
        frappe.log_error(f"Error creating form: {e}")
        frappe.throw(
            _("Error creating form: {0}").format(str(e)),
        )

    return {
        "doctype": form_generator.doctype.name,
        "form_document": form_generator.form_document.name,
    }


USER_FORM_MODULE = "User Forms"


class SubmissionStatus(str, Enum):
    DRAFT = "Draft"
    SUBMITTED = "Submitted"





LINKED_FORM_FIELDOPTIONS = {
    "label": "Linked Form",
    "fieldname": "fp_linked_form",
    "fieldtype": "Link",
    "options": "Form",
    "read_only": 1,
}

SUBMISSION_STATUS_FIELDOPTIONS = {
    "label": "Submission Status (Form)",
    "fieldname": "fp_submission_status",
    "fieldtype": "Select",
    "options": "\n".join([status.value for status in SubmissionStatus]),
    "default": SubmissionStatus.DRAFT.value,
    "read_only": 1,
    "in_list_view": 1,
}

def normalize_form_name(form_name: str) -> str:
    """The form's title: any characters, with the whitespace collapsed."""
    name = " ".join((form_name or "").split()).strip()
    if not name:
        frappe.throw(_("Please enter a form name."), frappe.ValidationError)
    return name


# Frappe allows letters, digits, spaces, underscores and hyphens in a DocType
# name, starting with a letter, and only ASCII ones.
_DOCTYPE_NAME_MAX = 55
_TRANSLITERATE = str.maketrans({"ß": "ss", "ẞ": "SS", "æ": "ae", "Æ": "AE", "ø": "o", "Ø": "O", "œ": "oe", "Œ": "OE"})


def doctype_name_for(form_name: str) -> str:
    """
    A valid, unused DocType name for a form's own records.

    The form's title stays exactly as typed ("Stammtisch 18.11. Zürich"). Only
    the DocType behind it needs a restricted name, so dots, slashes, umlauts and
    the like are cleaned up here instead of failing with a DocType error.
    """
    title = normalize_form_name(form_name)
    text = unicodedata.normalize("NFKD", title.translate(_TRANSLITERATE))
    text = text.encode("ascii", "ignore").decode()
    text = re.sub(r"[^A-Za-z0-9 _-]+", " ", text)
    text = re.sub(r"^[^A-Za-z]+", "", text)
    text = " ".join(text.split())[:_DOCTYPE_NAME_MAX].strip(" -_")
    if len(text) < 2:
        text = "Form"
    candidate, counter = text, 1
    while frappe.db.exists("DocType", candidate):
        counter += 1
        candidate = f"{text} {counter}"
    return candidate


# How often a create steps to the next numbered DocType name when a parallel create of
# the same title took it first.
_NAME_ATTEMPTS = 10


PAGE_CHOICES = ("single", "multi")


class FormGenerator:
    def __init__(
        self,
        team_id: str,
        target_doctype: str | None = None,
        form_name: str | None = None,
        folder: str | None = None,
        pages: str | None = None,
    ) -> None:
        self.doctype = None
        self.team_id = team_id
        self.form_name = form_name
        self.folder = folder
        self.pages = (pages or "single").lower()
        if self.pages not in PAGE_CHOICES:
            frappe.throw(_("Pages must be single or multi."), frappe.ValidationError)
        if target_doctype:
            self.doctype = frappe.get_doc("DocType", target_doctype)

    def generate(self) -> None:
        created_doctype = not self.doctype
        self._initialize_doctype()
        try:
            self._initialize_form_document()
        except Exception:
            # Creating the DocType committed its table, so a rollback would leave it behind
            # with no Form pointing at it.
            if created_doctype:
                self._drop_doctype()
            raise
        frappe.clear_document_cache("DocType", self.doctype.name)

    def _initialize_doctype(self) -> None:
        if self.doctype:
            return

        # The DocType is named after the form so the desk shows something
        # meaningful, rather than a wall of generated formspro_* tables.
        doctype_name = doctype_name_for(self.form_name)

        placeholder_doctype = frappe.new_doc("DocType")
        placeholder_doctype.name = doctype_name
        placeholder_doctype.module = "User Forms"
        placeholder_doctype.custom = True
        placeholder_doctype.track_changes = True
        placeholder_doctype.track_views = True
        placeholder_doctype.index_web_pages_for_search = False
        placeholder_doctype.is_submittable = 0
        placeholder_doctype.istable = 0
        placeholder_doctype.editable_grid = 0
        placeholder_doctype.issingle = 0
        placeholder_doctype.is_tree = 0
        placeholder_doctype.is_virtual = 0

        # Add permissions
        placeholder_doctype.append(
            "permissions",
            {
                "create": 1,
                "delete": 1,
                "email": 1,
                "export": 1,
                "print": 1,
                "read": 1,
                "report": 1,
                "role": "System Manager",
                "share": 1,
                "write": 1,
                "submit": 0,
            },
        )

        # Add fields
        placeholder_doctype.append("fields", {"fieldtype": "Section Break"})

        self._insert_with_free_name(placeholder_doctype)

        add_docshare(
            "DocType",
            placeholder_doctype.name,
            read=1,
            write=1,
            share=1,
            submit=0,
            flags={
                "ignore_share_permission": True,
            },
        )

        self.doctype = placeholder_doctype

    @staticmethod
    def _insert_with_free_name(doctype_doc) -> None:
        """
        Insert the new DocType, taking the next numbered name when a parallel create got there first.

        `doctype_name_for` cannot see a DocType another request committed after this transaction
        started (it reads this transaction's snapshot), so asking it again gives the same name.
        The unique key on the name does see it, so step to "<name> 2", "<name> 3", and let the
        insert decide.
        """
        base = doctype_doc.name
        for attempt in range(_NAME_ATTEMPTS):
            messages = len(frappe.local.message_log)
            try:
                doctype_doc.insert(ignore_permissions=True)
                return
            except frappe.DuplicateEntryError:
                # drop the "DocType ... already exists" note the failed insert queued for the user
                del frappe.local.message_log[messages:]
                doctype_doc.name = f"{base} {attempt + 2}"
        frappe.throw(_("Could not find a free name for this form. Please try again."))

    def _drop_doctype(self) -> None:
        name = self.doctype.name
        try:
            frappe.delete_doc("DocType", name, force=True, ignore_permissions=True)
        except Exception:
            frappe.log_error(title=f"Forms Pro: could not remove DocType {name} of a failed form")

    def _initialize_form_document(self) -> None:
        form_document = frappe.new_doc("Form")
        form_document.target_doctype = self.doctype.name
        form_document.title = normalize_form_name(self.form_name) if self.form_name else self.doctype.name
        form_document.status = "Draft"
        form_document.linked_team_id = self.team_id
        if self.folder:
            form_document.folder = self.folder
        form_document.document_type = "System"
        # FB-21: a theme marked "Default for New Forms" is applied straight away.
        from forms_pro.api.v1.builder.themes import default_theme

        if theme := default_theme():
            form_document.theme, form_document.theme_overrides_json = theme
        if self.pages == "multi":
            # A leading Page Break only names the first step; the second one
            # starts step two. Both are empty, ready for fields.
            # section_1 and section_2 are reserved for these starter steps.
            for index in (1, 2):
                form_document.append(
                    "fields",
                    {
                        "fieldtype": "Page Break",
                        "label": f"Step {index}",
                        "fieldname": f"section_{index}",
                        "row_index": index - 1,
                        "column_index": 0,
                        "cell_index": 0,
                    },
                )
        form_document.insert(ignore_permissions=True)

        add_docshare(
            "Form",
            form_document.name,
            read=1,
            write=1,
            share=1,
            submit=0,
            flags={
                "ignore_share_permission": True,
            },
        )
        self.form_document = form_document

    def _generate_doctype_name(self) -> str:
        """
        Generate a unique DocType name with format: formspro_XXXXXX_YYYYYY
        where XXXXXX is a random 6-character string and YYYYYY is a serialized number
        """
        # Count existing formspro_* DocTypes from Forms Pro module
        count = frappe.db.count("DocType", filters={"module": "Forms Pro", "name": ["like", "formspro_%"]})

        # Next number is count + 1
        next_number = count + 1

        # Generate random 6-character string
        random_string = frappe.utils.random_string(6)

        # Format the name with random string and 6-digit padding
        doctype_name = f"formspro_{random_string}{next_number:06d}".lower()

        return doctype_name
