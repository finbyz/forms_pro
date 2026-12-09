"""
`delete_form` removes a form that has no submissions, and only the DocType that
was generated for it. A DocType the app owns (Contact, Lead, ...) must survive.
"""

import frappe
from frappe.tests.utils import FrappeTestCase

from forms_pro.api.v1.builder.data import delete_form
from forms_pro.tests.factories.form_factory import FormFactory
from forms_pro.tests.factories.linked_form_doctype_factory import LinkedFormDoctypeFactory


class TestDeleteForm(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def test_deletes_form_and_its_generated_doctype(self):
		target = LinkedFormDoctypeFactory.create().name
		form = FormFactory.create(target_doctype=target)

		self.assertEqual(delete_form(form_name=form.name), {"deleted": form.name})

		self.assertFalse(frappe.db.exists("Form", form.name))
		self.assertFalse(frappe.db.exists("DocType", target))

	def test_keeps_a_generated_doctype_another_form_still_uses(self):
		target = LinkedFormDoctypeFactory.create().name
		doomed = FormFactory.create(target_doctype=target)
		other = FormFactory.create(target_doctype=target)

		delete_form(form_name=doomed.name)

		self.assertFalse(frappe.db.exists("Form", doomed.name))
		self.assertTrue(frappe.db.exists("Form", other.name))
		self.assertTrue(frappe.db.exists("DocType", target))

	def test_never_deletes_a_doctype_the_app_owns(self):
		target = LinkedFormDoctypeFactory.create().name
		form = FormFactory.create(target_doctype=target)
		# Move it out of the "User Forms" module: from now on the app owns it.
		frappe.db.set_value("DocType", target, "module", "Contacts")
		self.addCleanup(lambda: frappe.delete_doc("DocType", target, force=True, ignore_permissions=True))

		delete_form(form_name=form.name)

		self.assertFalse(frappe.db.exists("Form", form.name))
		self.assertTrue(frappe.db.exists("DocType", target))
