import json
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe
from pypika import Table

from forms_pro.services.form_settings import (
    public_stylesheet_url, public_watermark, validate_stylesheet_url, validate_web_url,
)
from forms_pro.services.mapping.adapters import GenericAdapter
from forms_pro.services.mapping.rules import mapping_warnings, matching_field
from forms_pro.services.publishing.compiler import FormCompiler
from forms_pro.services.submissions.processor import SubmissionProcessor


def field(name, target=None, **values):
    return frappe._dict(
        fieldname=name, target_field=target, label=name.title(), fieldtype="Data",
        mapping_type="Direct", **values,
    )


class TestMarioFeedback(unittest.TestCase):
    def setUp(self):
        self.columns = {
            "email_id": frappe._dict(fieldtype="Data", options="Email", label="Email"),
            "first_name": frappe._dict(fieldtype="Data", label="First name"),
        }
        self.meta = SimpleNamespace(
            has_field=lambda name: name in self.columns,
            get_field=lambda name: self.columns.get(name),
        )
        self.meta_patch = patch("frappe.get_meta", return_value=self.meta)
        self.meta_patch.start()
        self.addCleanup(self.meta_patch.stop)
        self.translation_patch = patch("forms_pro.services.mapping.rules._", side_effect=lambda text: text)
        self.translation_patch.start()
        self.addCleanup(self.translation_patch.stop)
        self.form = frappe._dict(
            name="test-form", target_doctype="Lead", record_strategy="Create New",
            fields=[field("address", "email_id"), field("first_name"), field("notes")],
        )

    def test_leads_always_match_mapped_email_even_with_create_new(self):
        self.assertEqual(matching_field(self.form, self.form.fields, "Create New"), "email_id")
        self.assertIsNone(matching_field(self.form, self.form.fields, "Collect Submission Only"))

    def test_warnings_follow_effective_mapping_and_actual_answers(self):
        warnings = mapping_warnings(self.form)
        self.assertEqual([warning["fieldname"] for warning in warnings], ["notes"])
        self.assertEqual(mapping_warnings(self.form, payload={"notes": ""}), [])
        self.assertEqual(len(mapping_warnings(self.form, payload={"notes": "Keep this answer"})), 1)
        self.assertEqual(mapping_warnings(self.form, strategy="Collect Submission Only"), [])

    def test_presentation_fields_never_warn_but_invalid_targets_do(self):
        heading = field("heading")
        heading.fieldtype = "Heading 1"
        warnings = mapping_warnings(self.form, [heading, field("question", "missing")])
        self.assertEqual([warning["fieldname"] for warning in warnings], ["question"])

    def test_unsupported_mapping_warns_instead_of_claiming_it_was_written(self):
        question = field("first_name")
        question.mapping_type = "Transform"
        self.assertEqual(len(mapping_warnings(self.form, [question])), 1)

    def test_text_answer_does_not_implicitly_map_to_a_same_name_child_table(self):
        self.columns["notes"] = frappe._dict(fieldtype="Table", label="Notes")
        self.assertEqual([warning["fieldname"] for warning in mapping_warnings(self.form)], ["notes"])

    def test_adapter_looks_up_normalized_email_under_transaction_lock(self):
        adapter = GenericAdapter.__new__(GenericAdapter)
        adapter.target_doctype = "Lead"
        adapter.target_meta = self.meta
        query = MagicMock()
        query.select.return_value = query
        query.where.return_value = query
        query.orderby.return_value = query
        query.limit.return_value = query
        query.for_update.return_value = query
        query.run.return_value = ["LEAD-EXISTING"]
        builder = SimpleNamespace(DocType=lambda name: Table(f"tab{name}"), from_=MagicMock(return_value=query))
        database = MagicMock()
        existing = object()
        with patch.object(frappe, "db", database, create=True), patch.object(frappe, "qb", builder), patch("frappe.get_doc", return_value=existing):
            self.assertIs(adapter.find_existing({"email_id": " PERSON@Example.com "}), existing)
        database.get_value.assert_not_called()
        condition = query.where.call_args.args[0].get_sql()
        self.assertIn("LOWER(TRIM(", condition)
        self.assertIn("person@example.com", condition)
        query.for_update.assert_called_once()

    def test_updating_preserves_unanswered_and_unrelated_fields(self):
        adapter = GenericAdapter.__new__(GenericAdapter)
        adapter.target_doctype = "Lead"
        adapter.target_meta = self.meta
        existing = MagicMock()
        adapter.prepare_document({"first_name": "", "email_id": "person@example.com"}, existing)
        existing.set.assert_called_once_with("email_id", "person@example.com")

    def _processor(self, payload):
        processor = SubmissionProcessor.__new__(SubmissionProcessor)
        processor.form_id = self.form.name
        processor.form_doc = self.form
        self.form.owns_target_doctype = lambda: False
        processor.fields = self.form.fields
        processor.form_data = payload
        processor.status = "Submitted"
        processor.runtime = {}
        processor.record_strategy = "Create New"
        processor.warnings = []
        for method in ("_validate_form", "_update_processing_status", "_stamp_tracking_fields", "_update_target_ref", "_mark_success", "_mark_failed", "_share_documents", "_notify_submitted",
                       # Steps added for FB-17/23/24/27/28; covered by their own tests.
                       "_stamp_source", "_sync_contact", "_attach_files", "_after_submit"):
            setattr(processor, method, MagicMock())
        processor._create_submission_record = MagicMock(return_value=SimpleNamespace(name="SUBMISSION"))
        return processor

    def test_repeat_submission_reuses_target_and_does_not_share_existing_lead(self):
        processor = self._processor({"address": " PERSON@Example.com ", "notes": "Second enquiry"})
        existing = MagicMock(name="lead")
        existing.name = "LEAD-EXISTING"
        adapter = MagicMock()
        adapter.target_meta = self.meta
        adapter.find_existing.return_value = existing
        adapter.prepare_document.return_value = existing
        adapter.persist.return_value = existing
        with patch("forms_pro.services.submissions.processor.get_adapter", return_value=adapter):
            result = processor.process()
        self.assertEqual(result["target_name"], "LEAD-EXISTING")
        adapter.find_existing.assert_called_once_with({"email_id": "person@example.com"})
        adapter.persist.assert_called_once_with(existing, "Update Existing")
        processor._update_target_ref.assert_called_once_with("SUBMISSION", "LEAD-EXISTING", "Update")
        processor._share_documents.assert_called_once_with("SUBMISSION", None)
        self.assertEqual(processor.warnings[0]["fieldname"], "notes")

    def test_new_email_creates_and_records_actual_operation(self):
        processor = self._processor({"address": "new@example.com"})
        adapter = MagicMock()
        adapter.target_meta = self.meta
        adapter.find_existing.return_value = None
        adapter.persist.return_value = SimpleNamespace(name="LEAD-NEW")
        with patch("forms_pro.services.submissions.processor.get_adapter", return_value=adapter):
            processor.process()
        adapter.persist.assert_called_once_with(adapter.prepare_document.return_value, "Create New")
        processor._update_target_ref.assert_called_once_with("SUBMISSION", "LEAD-NEW", "Create")

    def test_global_watermark_reads_only_public_fields(self):
        settings = frappe._dict(watermark_enabled=1, watermark_label="Megasol", watermark_url="https://megasol.ch", recaptcha_secret_key="private")
        with patch("frappe.get_cached_doc", return_value=settings):
            result = public_watermark()
        self.assertEqual(result, {"enabled": True, "label": "Megasol", "url": "https://megasol.ch"})
        settings.watermark_enabled = 0
        with patch("frappe.get_cached_doc", return_value=settings):
            self.assertFalse(public_watermark()["enabled"])

    def test_stylesheet_and_processing_settings_participate_in_publish_hash(self):
        compiler = FormCompiler.__new__(FormCompiler)
        compiler.form_doc = frappe._dict(
            theme_overrides_json="{}", success_schema_json="{}", access_mode="Public",
            record_strategy="Create New", success_mode="Designed Page", stylesheet_url="https://example.com/a.css",
        )
        compiler._build_schema = lambda: {"stylesheet_url": compiler.form_doc.stylesheet_url}
        compiler._build_mapping = lambda: {}
        first = compiler.compile()
        compiler.form_doc.stylesheet_url = "https://example.com/b.css"
        second = compiler.compile()
        self.assertNotEqual(first["schema_hash"], second["schema_hash"])
        compiler.form_doc.record_strategy = "Update Existing"
        self.assertNotEqual(second["schema_hash"], compiler.compile()["schema_hash"])
        self.assertEqual(json.loads(compiler.compile()["runtime_settings_json"])["record_strategy"], "Update Existing")

    def test_safe_stylesheet_url(self):
        self.assertEqual(validate_web_url(" https://example.com/forms.css ", "Stylesheet URL"), "https://example.com/forms.css")
        self.assertEqual(validate_web_url("", "Stylesheet URL"), "")

    def test_published_processing_strategy_is_used_instead_of_the_draft(self):
        database = MagicMock()
        database.get_value.return_value = json.dumps({"record_strategy": "Create New", "match_field": "email_id"})
        self.form.record_strategy = "Collect Submission Only"
        with patch.object(frappe, "db", database, create=True), patch("frappe.get_doc", return_value=self.form), patch("forms_pro.services.submissions.processor.resolve_version", return_value="VERSION"):
            processor = SubmissionProcessor(self.form.name, {}, fields=self.form.fields)
        self.assertEqual(processor.record_strategy, "Create New")
        self.assertEqual(processor.runtime["match_field"], "email_id")

    def test_unmapped_constant_uses_its_default_when_deciding_to_warn(self):
        constant = field("campaign")
        constant.mapping_type = "Constant"
        constant.default = "Website"
        self.assertEqual(len(mapping_warnings(self.form, [constant], payload={})), 1)

    def test_duplicate_leads_update_the_oldest_and_warn_the_owner(self):
        adapter = GenericAdapter.__new__(GenericAdapter)
        adapter.target_doctype = "Lead"
        adapter.target_meta = self.meta
        query = MagicMock()
        for method in ("select", "where", "orderby", "limit", "for_update"):
            getattr(query, method).return_value = query
        query.run.return_value = ["LEAD-OLDEST", "LEAD-NEWER", "LEAD-NEWEST"]
        builder = SimpleNamespace(DocType=lambda name: Table(f"tab{name}"), from_=MagicMock(return_value=query))
        found = MagicMock()
        with patch.object(frappe, "db", MagicMock(), create=True), patch.object(frappe, "qb", builder), patch("frappe.get_doc", return_value=found) as get_doc:
            self.assertIs(adapter.find_existing({"email_id": "person@example.com"}), found)
        get_doc.assert_called_once_with("Lead", "LEAD-OLDEST")
        self.assertEqual(adapter.match_count, 3)
        self.assertEqual([call.args[0].name for call in query.orderby.call_args_list], ["creation", "name"])

        processor = self._processor({"address": "person@example.com"})
        existing = MagicMock()
        existing.name = "LEAD-OLDEST"
        with patch("forms_pro.services.submissions.processor._", side_effect=lambda text: text):
            processor._warn_about_duplicate_matches(adapter, "email_id", existing)
        self.assertEqual(len(processor.warnings), 1)
        self.assertIn("LEAD-OLDEST", processor.warnings[0]["message"])

    def test_single_match_adds_no_duplicate_warning(self):
        processor = self._processor({})
        adapter = SimpleNamespace(match_count=1)
        processor._warn_about_duplicate_matches(adapter, "email_id", MagicMock())
        processor._warn_about_duplicate_matches(MagicMock(), "email_id", MagicMock())
        self.assertEqual(processor.warnings, [])

    def test_lock_is_per_value_not_per_doctype(self):
        adapter = GenericAdapter.__new__(GenericAdapter)
        adapter.target_doctype = "Lead"
        names = []

        @contextmanager
        def fake_lock(name, **kwargs):
            names.append(name)
            yield

        with patch("forms_pro.services.mapping.adapters.filelock", fake_lock), patch.object(
            frappe, "db", MagicMock(), create=True
        ):
            with adapter.match_lock("A@x.com"):
                pass
            with adapter.match_lock(" a@X.com "):
                pass
        self.assertEqual(names[0], names[1])
        self.assertTrue(names[0].startswith("fp_match_"))

    def test_update_fills_only_empty_fields_and_skips_fixed_ones(self):
        processor = self._processor({})
        processor.fixed_targets = {"source"}
        existing = frappe._dict(first_name="Ana", phone="", source="Web")
        values = processor._values_for_update(
            {"first_name": "Mallory", "phone": "123", "source": "Hacked", "email_id": "a@x.com"},
            existing, "email_id",
        )
        self.assertEqual(values, {"phone": "123"})

    def test_closed_lead_is_not_reopened_by_a_public_form(self):
        processor = self._processor({"address": "person@example.com"})
        self.form.target_doctype = "Lead"
        closed = MagicMock()
        closed.name = "LEAD-DONE"
        closed.get.return_value = "Converted"
        adapter = MagicMock()
        adapter.target_meta = self.meta
        adapter.find_existing.return_value = closed
        with patch("forms_pro.services.submissions.processor.get_adapter", return_value=adapter):
            result = processor.process()
        adapter.persist.assert_not_called()
        self.assertEqual(result["target_name"], "LEAD-DONE")
        self.assertTrue(any("not changed" in w["message"] for w in processor.warnings))

    def test_stylesheet_must_be_https_and_on_an_allowed_host(self):
        with self.assertRaises(frappe.ValidationError):
            validate_stylesheet_url("http://example.com/a.css", allowed_hosts=[])
        self.assertEqual(validate_stylesheet_url("https://a.example.com/a.css", allowed_hosts=[]), "https://a.example.com/a.css")
        with self.assertRaises(frappe.ValidationError):
            validate_stylesheet_url("https://evil.example/a.css", allowed_hosts=["a.example.com"])
        self.assertEqual(
            validate_stylesheet_url("https://a.example.com/a.css", allowed_hosts=["a.example.com"]),
            "https://a.example.com/a.css",
        )

    def test_public_stylesheet_falls_back_to_site_default(self):
        settings = frappe._dict(default_stylesheet_url="https://cdn.example.com/site.css", allowed_stylesheet_hosts="")
        settings.get = lambda key, default=None: settings.__getitem__(key) if key in settings else default
        with patch("frappe.get_cached_doc", return_value=settings):
            self.assertEqual(public_stylesheet_url(""), "https://cdn.example.com/site.css")
            self.assertEqual(public_stylesheet_url("https://own.example.com/f.css"), "https://own.example.com/f.css")
            self.assertEqual(public_stylesheet_url("http://own.example.com/f.css"), "https://cdn.example.com/site.css")

    def test_private_form_keys_hide_team_names(self):
        from forms_pro.api.form.endpoints import _public_view

        public = _public_view({"primary_team_name": "Sales", "linked_team_name": "Sales", "title": "T", "fields": []})
        self.assertNotIn("primary_team_name", public)
        self.assertEqual(public["title"], "T")
