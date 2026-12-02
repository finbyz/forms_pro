# Copyright (c) 2025, harsh@buildwithhussain.com and contributors
# For license information, please see license.txt

# import frappe
from frappe.model import no_value_fields
from frappe.model.document import Document
from frappe.utils import escape_html

# Maps Forms Pro field types to Frappe CustomField fieldtypes.
# When adding a new field type:
#   1. Add the option to form_field.json  →  DF.Literal regenerates automatically
#   2. Add an entry here
#   3. Add an entry to FIELD_TYPE_DEFINITIONS in frontend/src/config/fieldTypes.ts
FORM_TO_FRAPPE_FIELDTYPE: dict[str, dict] = {
    "Attach": {"fieldtype": "Attach"},
    "Data": {"fieldtype": "Data"},
    "Number": {"fieldtype": "Int"},
    "Currency": {"fieldtype": "Currency"},
    "Email": {"fieldtype": "Data", "options": "Email"},
    # Frappe marks a URL column the same way it marks an email one:
    # a Data field whose `options` names the semantic.
    "URL": {"fieldtype": "Data", "options": "URL"},
    "Date": {"fieldtype": "Date"},
    "Date Time": {"fieldtype": "Datetime"},
    "Date Range": {"fieldtype": "Data"},
    "Time Picker": {"fieldtype": "Time"},
    "Password": {"fieldtype": "Password"},
    "Select": {"fieldtype": "Select"},
    "Phone": {"fieldtype": "Phone"},
    "Switch": {"fieldtype": "Check"},
    "Textarea": {"fieldtype": "Text"},
    "Text Editor": {"fieldtype": "Text Editor"},
    "Link": {"fieldtype": "Link"},
    "Checkbox": {"fieldtype": "Check"},
    "Rating": {"fieldtype": "Rating"},
    "Table": {"fieldtype": "Table"},
    "Multiselect": {"fieldtype": "JSON"},
    # Mirrors how Frappe itself stores a language: a Link to the Language
    # doctype, which is autonamed by language_code, so the stored value is the
    # code ("de") while the user picks the native name ("Deutsch").
    "Language": {"fieldtype": "Link", "options": "Language"},
    "Heading 1": {"fieldtype": "HTML"},
    "Heading 2": {"fieldtype": "HTML"},
    "Heading 3": {"fieldtype": "HTML"},
    "Page Break": {"fieldtype": "Tab Break"},
    # FB-15: an explanation text block. Its text is the field's description.
    "Paragraph": {"fieldtype": "HTML"},
    # FB-18: single choice shown as radio buttons, stored like a Select.
    "Radio": {"fieldtype": "Select"},
    # FB-18: a checkbox whose label can carry a link (terms, privacy policy).
    "Consent": {"fieldtype": "Check"},
    # FB-28: one checkbox per mailing type; the answer is a list of topic names.
    "Subscriptions": {"fieldtype": "JSON"},
}


_DISPLAY_ONLY_FIELDTYPES = {"Heading 1", "Heading 2", "Heading 3", "Page Break", "Paragraph"}


class FormField(Document):
    # begin: auto-generated types
    # This code is auto-generated. Do not modify anything in this block.

    from typing import TYPE_CHECKING

    if TYPE_CHECKING:
        from frappe.types import DF

        cell_index: DF.Int
        column_index: DF.Int
        conditional_logic: DF.Code | None
        default: DF.SmallText | None
        description: DF.SmallText
        placeholder: DF.Data | None | None
        fieldname: DF.Data
        fieldtype: DF.Literal[
            "Attach",
            "Data",
            "Number",
            "Email",
            "Date",
            "Date Time",
            "Date Range",
            "Time Picker",
            "Password",
            "Select",
            "Switch",
            "Textarea",
            "Text Editor",
            "Link",
            "Checkbox",
            "Rating",
            "Phone",
            "Table",
            "Multiselect",
            "Language",
            "URL",
            "Currency",
            "Heading 1",
            "Heading 2",
            "Heading 3",
            "Page Break",
            "Paragraph",
            "Radio",
            "Consent",
            "Subscriptions",
        ]
        field_settings: DF.Code | None
        hidden: DF.Check
        read_only: DF.Check
        label: DF.Data
        options: DF.SmallText | None
        parent: DF.Data
        parentfield: DF.Data
        parenttype: DF.Data
        reqd: DF.Check
        max_length: DF.Int
        allow_negative: DF.Check
        row_index: DF.Int
    # end: auto-generated types

    @property
    def frappe_fieldtype(self) -> str:
        """Resolved underlying Frappe fieldtype (post-mapping)."""
        mapping = FORM_TO_FRAPPE_FIELDTYPE.get(self.fieldtype, {})
        return mapping.get("fieldtype", self.fieldtype)

    @property
    def stores_value(self) -> bool:
        """False for display-only field types (Heading, etc.) that have no DB column."""
        return self.frappe_fieldtype not in no_value_fields

    @property
    def to_frappe_field(self) -> dict:
        mapping = FORM_TO_FRAPPE_FIELDTYPE.get(self.fieldtype, {})
        return {
            "fieldname": self.fieldname,
            "fieldtype": self.frappe_fieldtype,
            "label": self.label,
            "reqd": self.reqd,
            "options": mapping.get("options", self.get_options()),
            "description": self.description,
            "default": self.default,
            # Frappe calls it `length`; 0 means "framework default".
            "length": self.max_length or 0,
        }

    def get_options(self) -> str | None:
        HEADING_MAP = {
            "Heading 1": "h1",
            "Heading 2": "h2",
            "Heading 3": "h3",
        }
        if tag := HEADING_MAP.get(self.fieldtype):
            return f"<{tag}>{escape_html(self.label or '')}</{tag}>"
        if self.fieldtype == "Paragraph":
            return f"<p>{escape_html(self.description or '')}</p>"

        return self.options
