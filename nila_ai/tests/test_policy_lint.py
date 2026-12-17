# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

import unittest

import frappe
from frappe.tests import IntegrationTestCase

from nila_ai import api
from nila_ai.policy_lint import lint, role_can
from nila_ai.tests.test_phase1 import HAS_ERPNEXT, make_policy
from nila_ai.tools.registry import all_tools


@unittest.skipUnless(HAS_ERPNEXT, "needs ERPNext doctypes")
class TestPolicyLint(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def test_every_erpnext_tool_declares_what_it_reads(self):
		for key, tool in all_tools().items():
			self.assertTrue(tool.reads, f"{key} declares no doctypes it reads")
			if tool.risk == "Draft":
				self.assertTrue(tool.creates, f"{key} is a draft tool but declares nothing it creates")

	def test_the_findings_tool_is_not_warned_about_a_role_that_cannot_read_findings_directly(self):
		self.assertFalse(role_can("Sales Manager", "Nila Finding", "read"))
		self.assertEqual(lint("Sales Manager", ["findings_open"]), [])

	def test_role_without_read_is_warned(self):
		self.assertFalse(role_can("Manufacturing User", "Sales Invoice", "read"))
		warnings = lint("Manufacturing User", ["sales_invoices_unpaid"])
		self.assertEqual(len(warnings), 1)
		self.assertIn("on its own cannot read Sales Invoice", warnings[0])

	def test_role_with_rights_is_not_warned(self):
		self.assertEqual(
			lint("Accounts Manager", ["sales_invoices_unpaid", "payment_entries_unallocated"]), []
		)

	def test_draft_tool_needs_draft_mode_and_create_rights(self):
		self.assertTrue(
			any("not in Draft mode" in w for w in lint("Sales User", ["draft_quotation"], "Read"))
		)
		self.assertEqual(lint("Sales User", ["draft_quotation"], "Draft"), [])
		self.assertTrue(
			any(
				"on its own cannot create Sales Invoice" in w
				for w in lint("Manufacturing Manager", ["fix_delivered_not_billed"], "Draft")
			)
		)

	def test_unknown_tool_is_reported_and_saving_still_works(self):
		self.assertIn("not available", lint("Accounts Manager", ["no_such_tool"])[0])
		make_policy("Manufacturing User", ["sales_invoices_unpaid"])  # warns, does not block
		self.assertTrue(frappe.db.exists("Nila Role Policy", "Manufacturing User"))

	def test_lint_api_is_system_manager_only(self):
		make_policy("Accounts Manager", ["sales_invoices_unpaid"])
		self.assertEqual(api.lint_policy("Accounts Manager"), [])
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			api.lint_policy("Accounts Manager")
