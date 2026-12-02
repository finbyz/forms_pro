# Copyright (c) 2026, FinByz Tech and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class FPFormViewStat(Document):
    """One row per form and day; incremented by `forms_pro.api.v1.public.views.record_view`."""
