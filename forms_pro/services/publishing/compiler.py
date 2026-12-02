import frappe
import hashlib
import json

class FormCompiler:
    def __init__(self, form_id):
        self.form_id = form_id
        self.form_doc = frappe.get_doc("Form", self.form_id)
        
    def compile(self):
        schema = self._build_schema()
        mapping = self._build_mapping()
        
        schema_json = json.dumps(schema, separators=(",", ":"))
        mapping_json = json.dumps(mapping, separators=(",", ":"))
        
        # Calculate schema hash
        theme_json = self.form_doc.theme_overrides_json or "{}"
        success_schema_json = self.form_doc.success_schema_json or "{}"
        runtime_settings_json = json.dumps({
            "access_mode": self.form_doc.access_mode,
            "record_strategy": self.form_doc.record_strategy,
            "match_field": self.form_doc.get("match_field"),
            "success_mode": self.form_doc.success_mode,
        })

        # The hash decides whether the builder offers "Update published form".
        # Theme and success-page edits change what visitors see, so they have to
        # be part of it - otherwise a design change never looks publishable.
        hash_payload = schema_json + mapping_json + theme_json + success_schema_json + runtime_settings_json
        schema_hash = hashlib.sha256(hash_payload.encode("utf-8")).hexdigest()

        return {
            "schema_json": schema_json,
            "mapping_json": mapping_json,
            "schema_hash": schema_hash,
            "theme_json": theme_json,
            "success_schema_json": success_schema_json,
            "runtime_settings_json": runtime_settings_json,
        }
        
    # Everything the public renderer needs. The snapshot is what visitors are
    # served, so dropping a property here silently changes the live form:
    # layout indices, help text and conditional logic all have to be captured.
    SCHEMA_FIELD_PROPS = (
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
        # Help text style, upload rules, consent link, value maps and translations.
        "field_settings",
        # Where the answer goes. A submission is validated and mapped against
        # the version it was made on, so the mapping belongs in the snapshot;
        # the public view strips these before a visitor sees the form.
        "target_field",
        "source_type",
        "mapping_type",
        "row_index",
        "column_index",
        "cell_index",
        "idx",
    )

    def _table_columns(self, child_doctype):
        """
        The columns of a Table field's child DocType.

        A Table field only records the child DocType's *name*, so its columns
        used to sit outside the snapshot entirely: adding one changed what
        visitors see while leaving the schema hash identical, so the builder
        never offered "Publish changes" and the version history recorded a
        change that had already gone live.
        """
        if not child_doctype or not frappe.db.exists("DocType", child_doctype):
            return []
        return [
            {
                "fieldname": df.fieldname,
                "label": df.label,
                "fieldtype": df.fieldtype,
                "options": df.options,
                "reqd": df.reqd,
            }
            for df in frappe.get_meta(child_doctype).fields
        ]

    def _build_schema(self):
        fields = []
        for field in self.form_doc.get("fields"):
            snapshot = {prop: field.get(prop) for prop in self.SCHEMA_FIELD_PROPS}
            # `required` kept as an alias for older consumers of the snapshot.
            snapshot["required"] = field.reqd
            if field.fieldtype == "Table":
                snapshot["table_columns"] = self._table_columns(field.options)
            fields.append(snapshot)

        return {
            "title": self.form_doc.title,
            "route": self.form_doc.route,
            "description": self.form_doc.description,
            "success_title": self.form_doc.success_title,
            "success_description": self.form_doc.success_description,
            "allow_incomplete": self.form_doc.allow_incomplete,
            "login_required": self.form_doc.login_required,
            # What happens after a visitor submits. Snapshotted so changing it
            # in the builder is a change to publish, like everything else a
            # visitor sees -- it was read live from the draft before, and the
            # redirect URL was never read at all.
            "success_mode": self.form_doc.success_mode,
            "success_redirect_url": self.form_doc.get("success_redirect_url"),
            "stylesheet_url": self.form_doc.get("stylesheet_url") or "",
            # FB-28 consent notice and FB-22 languages are what visitors see.
            "show_consent_notice": self.form_doc.get("show_consent_notice") or 0,
            "consent_notice": self.form_doc.get("consent_notice") or "",
            "default_language": self.form_doc.get("default_language") or "",
            "languages": self.form_doc.get("languages") or "",
            "translations_json": self.form_doc.get("translations_json") or "",
            "fields": fields,
        }

    def _build_mapping(self):
        fields = []
        for field in self.form_doc.get("fields"):
            if field.source_type == "Target Field":
                fields.append({
                    "field_key": field.field_key,
                    "mapping_type": field.mapping_type,
                    "target_fieldname": field.target_field
                })
        return {
            "target_doctype": self.form_doc.target_doctype,
            "fields": fields
        }

    def publish(self):
        # Every publish -- the builder's button, the overview toggle -- ends up
        # here, so the restricted-target rule is enforced once for all of them.
        from forms_pro.services.publishing.restrictions import assert_target_allowed

        assert_target_allowed(self.form_doc.target_doctype)
        from forms_pro.services.mapping.rules import matching_field, mapping_warnings

        matching_field(
            self.form_doc, self.form_doc.fields, self.form_doc.record_strategy or "Create New"
        )
        for warning in mapping_warnings(self.form_doc):
            frappe.msgprint(warning["message"], alert=True, indicator="orange")
        compiled = self.compile()
        
        # Determine next version
        last_version = frappe.db.get_value(
            "FP Form Version", 
            {"form": self.form_id}, 
            "version_number", 
            order_by="version_number desc"
        ) or 0
        
        next_version = last_version + 1
        
        version_doc = frappe.new_doc("FP Form Version")
        version_doc.form = self.form_id
        version_doc.version_number = next_version
        version_doc.published_at = frappe.utils.now_datetime()
        version_doc.published_by = frappe.session.user
        
        version_doc.update(compiled)
        version_doc.insert(ignore_permissions=True)
        
        self.form_doc.db_set("status", "Published")
        self.form_doc.db_set("active_version", version_doc.name)
        self.form_doc.db_set("is_published", 1)
        
        return version_doc
