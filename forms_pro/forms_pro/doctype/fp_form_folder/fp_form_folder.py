from frappe.utils.nestedset import NestedSet


class FPFormFolder(NestedSet):
    nsm_parent_field = "parent_fp_form_folder"

    def validate(self):
        self.is_group = 1
