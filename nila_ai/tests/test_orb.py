# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from nila_ai import api, boot, tasks
from nila_ai.findings import engine, notify
from nila_ai.findings.registry import _REGISTRY, sync_checks
from nila_ai.proposals import digest
from nila_ai.tests.test_phase1 import HAS_ERPNEXT, make_policy, make_user, set_enabled
from nila_ai.tests.test_phase2 import HITS, KEY, dummy_check

# A role and tools that exist on every site: ERPNext's roles and tools only when ERPNext is there.
ON_ROLE = "Accounts Manager" if HAS_ERPNEXT else "Newsletter Manager"
TOOLS = ["my_todos"] + (["sales_invoices_unpaid"] if HAS_ERPNEXT else [])
CHIPS = ["What needs me today?"] + (["Overdue invoices"] if HAS_ERPNEXT else [])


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
		self.on = make_user("t.orb.on@example.com", [ON_ROLE])
		self.off = make_user("t.orb.off@example.com", ["Website Manager"])
		frappe.db.delete("Nila Role Policy", {"role": ["in", ["Desk User", "All"]]})
		make_policy(ON_ROLE, TOOLS)

	def test_enabled_user_gets_orb_and_suggestions_for_their_tools_only(self):
		cfg = boot_for(self.on)
		self.assertTrue(cfg["enabled"])
		self.assertEqual(cfg["chips"], CHIPS)

	def test_user_without_a_policy_gets_nothing(self):
		self.assertIsNone(boot_for(self.off))

	def test_guest_gets_nothing(self):
		self.assertIsNone(boot_for("Guest"))

	def test_switching_nila_off_hides_the_orb_for_everyone(self):
		set_enabled(0)
		self.assertIsNone(boot_for(self.on))

	def test_hook_and_asset_are_registered(self):
		self.assertIn("nila_ai.boot.extend_bootinfo", frappe.get_hooks("extend_bootinfo"))
		self.assertIn("nila_orb.bundle.js", frappe.get_hooks("app_include_js"))


class TestAskProposalCard(IntegrationTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")

	def _proposal(self, asked_by, status="Pending"):
		doc = frappe.get_doc(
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
		)
		doc.flags.ignore_links = True  # Quotation only exists with ERPNext; this fixture only needs the row
		return doc.insert(ignore_permissions=True)

	def run_ask(self, user, proposal):
		frappe.set_user(user)
		with patch("nila_ai.api.runtime.handle", return_value={"text": "ok", "proposal": proposal}):
			return api.ask("anything")

	def test_the_asker_gets_a_card_for_their_pending_proposal(self):
		user = make_user("t.orb.asker@example.com", [ON_ROLE])
		p = self._proposal(user)
		out = self.run_ask(user, p.name)
		self.assertEqual(out["proposal_card"]["summary"], "Quotation for X")

	def test_nobody_gets_a_card_for_someone_elses_or_a_finished_proposal(self):
		user = make_user("t.orb.other@example.com", [ON_ROLE])
		mine_done = self._proposal(user, status="Applied")
		theirs = self._proposal("Administrator")
		self.assertIsNone(self.run_ask(user, mine_done.name)["proposal_card"])
		self.assertIsNone(self.run_ask(user, theirs.name)["proposal_card"])


class TestFindingNudges(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		set_enabled(1)
		self.patcher = patch.dict(_REGISTRY, {KEY: dummy_check()})
		self.patcher.start()
		sync_checks()
		frappe.db.set_value("Nila Check", KEY, {"enabled": 1, "threshold": 0})
		frappe.db.delete("Nila Finding", {"check": KEY})
		HITS.clear()
		HITS["items"] = ["a@x.com", "b@x.com"]

	def tearDown(self):
		self.patcher.stop()
		frappe.db.delete("Nila Finding", {"check": KEY})
		frappe.db.delete("Nila Check", {"name": KEY})

	def test_run_reports_only_new_or_returning_findings(self):
		self.assertEqual(engine.run_one(KEY)["new"], 2)
		self.assertEqual(engine.run_one(KEY)["new"], 0)
		HITS["items"] = []
		self.assertEqual(engine.run_one(KEY)["new"], 0)
		HITS["items"] = ["a@x.com"]
		self.assertEqual(engine.run_one(KEY)["new"], 1)  # it came back

	def test_nudge_goes_to_enabled_users_only_and_carries_no_data(self):
		on = make_user("t.nudge.on@example.com", [ON_ROLE])
		off = make_user("t.nudge.off@example.com", ["Website Manager"])
		frappe.db.delete("Nila Role Policy", {"role": ["in", ["Desk User", "All"]]})
		make_policy(ON_ROLE, ["my_todos"])
		with patch("nila_ai.findings.notify.frappe.publish_realtime") as pub:
			notify.nudge_users()
		users = {c.kwargs["user"] for c in pub.call_args_list}
		self.assertIn(on, users)
		self.assertNotIn(off, users)
		for c in pub.call_args_list:
			self.assertEqual(c.args, (notify.EVENT, {}))

	def test_daily_run_nudges_only_when_something_is_new(self):
		with (
			patch("nila_ai.findings.engine.run_all", return_value=[{"new": 0}]),
			patch("nila_ai.findings.notify.nudge_users") as nudge,
		):
			tasks.run_checks()
			nudge.assert_not_called()
		with (
			patch("nila_ai.findings.engine.run_all", return_value=[{"new": 2}]),
			patch("nila_ai.findings.notify.nudge_users") as nudge,
		):
			tasks.run_checks()
			nudge.assert_called_once()
