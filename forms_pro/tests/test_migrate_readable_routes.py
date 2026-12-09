from unittest import TestCase
from unittest.mock import MagicMock, patch

import frappe

from forms_pro.patches.v16_0 import migrate_readable_routes as patch_module


class FakeSettings:
	def __init__(self, sources=()):
		self.route_redirects = [frappe._dict(source=source) for source in sources]
		self.appended = []
		self.save = MagicMock()

	def append(self, fieldname, row):
		assert fieldname == "route_redirects"
		self.appended.append(row)
		self.route_redirects.append(frappe._dict(row))


class TestMigrateReadableRoutes(TestCase):
	def run_patch(self, forms, settings, new_route="my-form"):
		form_doc = MagicMock()
		form_doc.name = "F-1"
		form_doc.generate_initial_route.return_value = new_route

		def get_doc(*args, **kwargs):
			return settings if args and args[0] == "Website Settings" else form_doc

		with patch.object(patch_module.frappe, "get_all", return_value=forms), \
			patch.object(patch_module.frappe, "get_doc", side_effect=get_doc), \
			patch.object(patch_module.frappe, "db", new_callable=MagicMock) as db:
			db.exists.return_value = True
			patch_module.execute()
		return db

	def test_redirect_is_added_to_website_settings_not_inserted_alone(self):
		settings = FakeSettings()
		db = self.run_patch([frappe._dict(name="F-1", title="My Form", route="forms_pro_ab12")], settings)
		db.set_value.assert_called_once_with("Form", "F-1", "route", "my-form", update_modified=False)
		self.assertEqual(
			settings.appended,
			[
				{
					"source": "/forms/p/forms_pro_ab12",
					"target": "/forms/p/my-form",
					"redirect_http_status": 301,
					"forward_query_parameters": 1,
				}
			],
		)
		settings.save.assert_called_once_with(ignore_permissions=True)

	def test_existing_redirect_and_readable_routes_are_left_alone(self):
		settings = FakeSettings(["/forms/p/forms_pro_ab12"])
		forms = [
			frappe._dict(name="F-1", title="My Form", route="forms_pro_ab12"),
			frappe._dict(name="F-2", title="Other", route="already-readable"),
		]
		self.run_patch(forms, settings)
		self.assertEqual(settings.appended, [])
		settings.save.assert_not_called()

	def test_m7_skips_random_fallback_route_for_idempotency(self):
		settings = FakeSettings()
		db = self.run_patch(
			[frappe._dict(name="F-1", title="???", route="forms_pro_ab12")],
			settings,
			new_route="forms_pro_cd34",
		)
		db.set_value.assert_not_called()
		self.assertEqual(settings.appended, [])
		settings.save.assert_not_called()

	def test_m7_unicode_slug_transliterates_eszett(self):
		from forms_pro.forms_pro.doctype.form import form as form_module

		doc = frappe._dict(title="Große Straße")
		with patch.object(form_module.frappe, "db", new_callable=MagicMock) as db:
			db.exists.return_value = False
			route = form_module.Form.generate_initial_route(doc)
		self.assertEqual(route, "grosse-strasse")

	def test_m7_concurrent_route_collision_deduplicates_suffix(self):
		from forms_pro.forms_pro.doctype.form import form as form_module

		doc = frappe._dict(title="My Form")
		with patch.object(form_module.frappe, "db", new_callable=MagicMock) as db:
			db.exists.side_effect = [True, True, False]
			route = form_module.Form.generate_initial_route(doc)
		self.assertEqual(route, "my-form-3")

	def test_m7_migration_with_populated_redirect_table_saves_once(self):
		existing = [f"/forms/p/forms_pro_old{i}" for i in range(500)]
		settings = FakeSettings(existing)
		forms = [frappe._dict(name="F-1", title="New Form", route="forms_pro_new1")]
		self.run_patch(forms, settings, new_route="new-form")
		self.assertEqual(len(settings.appended), 1)
		settings.save.assert_called_once_with(ignore_permissions=True)

	def test_m7_deduplicate_form_routes_patch_is_idempotent(self):
		from forms_pro.patches.v16_0 import deduplicate_form_routes

		forms = [
			frappe._dict(name="F-1", route="my-form"),
			frappe._dict(name="F-2", route="my-form"),
			frappe._dict(name="F-3", route=""),
		]
		with patch.object(deduplicate_form_routes.frappe, "get_all", return_value=forms), \
			patch.object(deduplicate_form_routes.frappe, "db", new_callable=MagicMock) as db:
			db.exists.return_value = False
			deduplicate_form_routes.execute()

		db.set_value.assert_any_call("Form", "F-2", "route", "my-form-2", update_modified=False)
		db.set_value.assert_any_call("Form", "F-3", "route", None, update_modified=False)

	def test_m7_insert_retries_on_unique_validation_error_and_exhausts(self):
		from forms_pro.forms_pro.doctype.form.form import Form

		doc = MagicMock(spec=Form)
		doc.generate_initial_route.side_effect = ["my-form-2", "my-form-3", "my-form-4", "my-form-5", "my-form-6"]

		with patch("frappe.model.document.Document.insert", side_effect=[frappe.UniqueValidationError("dup"), "OK"]) as super_insert:
			res = Form.insert(doc)
		self.assertEqual(res, "OK")
		self.assertEqual(super_insert.call_count, 2)

		with patch("frappe.model.document.Document.insert", side_effect=frappe.UniqueValidationError("dup")):
			with self.assertRaises(frappe.UniqueValidationError):
				Form.insert(doc)
