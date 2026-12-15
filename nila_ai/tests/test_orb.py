# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from nila_ai import api, boot
from nila_ai.proposals import digest
from nila_ai.tests.test_phase1 import make_policy, make_user, set_enabled


def boot_for(user):
	frappe.set_user(user)
	try:
		info = frappe._dict()
		boot.extend_bootinfo(info)
		return info.get("nila")
	finally:
		frappe.set_user("Administrator")


class TestOrbBoot(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		set_enabled(1)
		self.on = make_user("t.orb.on@example.com", ["Accounts Manager"])
		self.off = make_user("t.orb.off@example.com", ["Website Manager"])
		frappe.db.delete("Nila Role Policy", {"role": ["in", ["Desk User", "All"]]})
		make_policy("Accounts Manager", ["my_todos", "sales_invoices_unpaid"])

	def test_enabled_user_gets_orb_and_suggestions_for_their_tools_only(self):
		cfg = boot_for(self.on)
		self.assertTrue(cfg["enabled"])
		self.assertEqual(cfg["chips"], ["What needs me today?", "Overdue invoices"])

	def test_user_without_a_policy_gets_nothing(self):
		self.assertIsNone(boot_for(self.off))

	def test_guest_gets_nothing(self):
		self.assertIsNone(boot_for("Guest"))

	def test_switching_nila_off_hides_the_orb_for_everyone(self):
		set_enabled(0)
		self.assertIsNone(boot_for(self.on))

	def test_hook_and_asset_are_registered(self):
		self.assertIn("nila_ai.boot.extend_bootinfo", frappe.get_hooks("extend_bootinfo"))
		self.assertIn("/assets/nila_ai/js/nila_orb.js", frappe.get_hooks("app_include_js"))


class TestAskProposalCard(IntegrationTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")

	def _proposal(self, asked_by, status="Pending"):
		return frappe.get_doc(
			{
				"doctype": "Nila Proposal",
				"asked_by": asked_by,
				"status": status,
				"tool": "draft_quotation",
				"target_doctype": "Quotation",
				"operation": "Create",
				"summary": "Quotation for X",
				"payload": {"doctype": "Quotation"},
				"payload_hash": digest({"doctype": "Quotation"}),
			}
		).insert(ignore_permissions=True)

	def run_ask(self, user, proposal):
		frappe.set_user(user)
		with patch("nila_ai.api.runtime.handle", return_value={"text": "ok", "proposal": proposal}):
			return api.ask("anything")

	def test_the_asker_gets_a_card_for_their_pending_proposal(self):
		user = make_user("t.orb.asker@example.com", ["Accounts Manager"])
		p = self._proposal(user)
		out = self.run_ask(user, p.name)
		self.assertEqual(out["proposal_card"]["summary"], "Quotation for X")

	def test_nobody_gets_a_card_for_someone_elses_or_a_finished_proposal(self):
		user = make_user("t.orb.other@example.com", ["Accounts Manager"])
		mine_done = self._proposal(user, status="Applied")
		theirs = self._proposal("Administrator")
		self.assertIsNone(self.run_ask(user, mine_done.name)["proposal_card"])
		self.assertIsNone(self.run_ask(user, theirs.name)["proposal_card"])
