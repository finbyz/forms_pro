from unittest import TestCase
from unittest.mock import MagicMock, patch

import frappe

from forms_pro.patches.v16_0 import deduplicate_form_routes as patch_module


class TestDeduplicateFormRoutes(TestCase):
	def run_patch(self, forms, taken=()):
		taken = {route.lower() for route in taken}

		def exists(doctype, filters):
			return filters["route"].lower() in taken

		with patch.object(patch_module.frappe, "get_all", return_value=forms), \
			patch.object(patch_module.frappe, "db", new_callable=MagicMock) as db:
			db.exists.side_effect = exists
			patch_module.execute()
		return {call.args[1]: call.args[3] for call in db.set_value.call_args_list}

	def test_exact_duplicate_is_renamed_and_the_oldest_keeps_the_route(self):
		forms = [
			frappe._dict(name="F-1", route="survey"),
			frappe._dict(name="F-2", route="survey"),
			frappe._dict(name="F-3", route="survey"),
		]
		self.assertEqual(self.run_patch(forms), {"F-2": "survey-2", "F-3": "survey-3"})

	def test_case_only_duplicate_is_renamed(self):
		forms = [frappe._dict(name="F-1", route="Survey"), frappe._dict(name="F-2", route="survey")]
		self.assertEqual(self.run_patch(forms), {"F-2": "survey-2"})

	def test_candidate_that_differs_only_in_case_from_a_route_in_use_is_skipped(self):
		forms = [
			frappe._dict(name="F-1", route="survey"),
			frappe._dict(name="F-2", route="Survey"),
			frappe._dict(name="F-3", route="SURVEY-2"),
		]
		self.assertEqual(self.run_patch(forms, taken=("SURVEY-2",))["F-2"], "Survey-3")

	def test_unique_routes_are_left_alone(self):
		forms = [frappe._dict(name="F-1", route="a"), frappe._dict(name="F-2", route="b")]
		self.assertEqual(self.run_patch(forms), {})

	def test_empty_route_becomes_null(self):
		self.assertEqual(self.run_patch([frappe._dict(name="F-1", route="")]), {"F-1": None})
