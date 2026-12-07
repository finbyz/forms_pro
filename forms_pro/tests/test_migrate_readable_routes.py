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
		self.assertEqual(settings.appended, [{"source": "/forms/p/forms_pro_ab12", "target": "/forms/p/my-form", "redirect_http_status": 301}])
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
