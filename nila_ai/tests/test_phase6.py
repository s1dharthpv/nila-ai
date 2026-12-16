# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

import unittest
from datetime import timedelta

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, now_datetime

from nila_ai import api, proposals, shadow
from nila_ai.brain import gate
from nila_ai.policy_lint import lint
from nila_ai.tests.test_phase1 import HAS_ERPNEXT, ask_as, make_policy, make_user, set_enabled

DEMO = HAS_ERPNEXT and frappe.db.exists("Customer", "Harbor Foods") and frappe.db.exists("Item", "Part D")
ROLE = "Sales Manager"


class TestShadowMode(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not DEMO:
			raise unittest.SkipTest("needs the demo data (nila_ai.tests.seed)")

	def setUp(self):
		frappe.set_user("Administrator")
		set_enabled(1)
		frappe.db.delete("Nila Proposal", {"shadow": 1})
		self.user = make_user("t.p6.a@example.com", [ROLE, "Sales User"])
		for role in ("Desk User", "All"):
			frappe.db.delete("Nila Role Policy", {"role": role})
		self.addCleanup(frappe.db.rollback)

	def policy(self, apply_mode):
		return make_policy(ROLE, ["my_todos", "draft_quotation"], mode="Draft", apply_mode=apply_mode)

	def suggest(self, qty=2):
		reply = ask_as(self.user, f"draft a quotation for Harbor Foods {qty} Part D")
		self.assertTrue(reply.get("proposal"), reply)
		return reply["proposal"]

	def quotation_by_user(self, customer="Harbor Foods", lines=(("Part D", 2, 90),)):
		frappe.set_user(self.user)
		try:
			doc = frappe.get_doc(
				{
					"doctype": "Quotation",
					"quotation_to": "Customer",
					"party_name": customer,
					"order_type": "Sales",
					"company": frappe.db.get_value("Company", {}, "name"),
					"items": [{"item_code": c, "qty": q, "rate": r} for c, q, r in lines],
				}
			).insert()
		finally:
			frappe.set_user("Administrator")
		return doc

	# --- staging and applying -----------------------------------------------
	def test_a_draft_tool_defaults_to_shadow(self):
		policy = make_policy(ROLE, ["draft_quotation"], mode="Draft", apply_mode="Shadow")
		frappe.db.set_value("Nila Policy Tool", policy.tools[0].name, "apply_mode", None)
		resolved, _ = gate.resolve_policy(self.user)
		self.assertEqual(resolved.apply_modes["draft_quotation"], "Shadow")

	def test_shadow_suggestions_are_staged_but_cannot_be_applied(self):
		self.policy("Shadow")
		name = self.suggest()
		doc = frappe.get_doc("Nila Proposal", name)
		self.assertEqual((doc.shadow, doc.shadow_outcome), (1, "Pending"))
		frappe.set_user(self.user)
		with self.assertRaises(frappe.PermissionError):
			proposals.apply(name)
		frappe.set_user("Administrator")
		self.assertFalse(frappe.db.exists("Quotation", {"owner": self.user, "party_name": "Harbor Foods"}))

	def test_the_card_tells_the_orb_it_is_only_a_suggestion(self):
		self.policy("Shadow")
		frappe.set_user(self.user)
		card = api.ask("draft a quotation for Harbor Foods 2 Part D")["proposal_card"]
		frappe.set_user("Administrator")
		self.assertEqual(card["shadow"], 1)

	def test_one_click_proposals_apply_and_are_not_shadow(self):
		self.policy("One-click")
		name = self.suggest()
		self.assertEqual(frappe.db.get_value("Nila Proposal", name, "shadow"), 0)
		frappe.set_user(self.user)
		self.assertEqual(proposals.apply(name)["doctype"], "Quotation")

	def test_shadow_wins_when_a_person_holds_two_roles(self):
		self.policy("One-click")
		make_user("t.p6.a@example.com", ["Accounts Manager"])
		make_policy("Accounts Manager", ["draft_quotation"], mode="Draft", apply_mode="Shadow")
		resolved, _ = gate.resolve_policy(self.user)
		self.assertEqual(resolved.apply_modes["draft_quotation"], "Shadow")

	# --- scoring ------------------------------------------------------------
	def test_an_exact_match_is_scored_at_once(self):
		self.policy("Shadow")
		name = self.suggest(qty=2)
		quotation = self.quotation_by_user(lines=(("Part D", 2, 90),))
		self.assertEqual(shadow.score_pending(), {"Exact": 1})
		row = frappe.db.get_value("Nila Proposal", name, ["shadow_outcome", "matched_name"], as_dict=True)
		self.assertEqual((row.shadow_outcome, row.matched_name), ("Exact", quotation.name))

	def test_a_partial_match_waits_for_the_window_then_is_scored_partial(self):
		self.policy("Shadow")
		name = self.suggest(qty=2)
		self.quotation_by_user(lines=(("Part D", 5, 90),))  # same item, different quantity
		self.assertEqual(shadow.score_pending(), {})
		self.assertEqual(frappe.db.get_value("Nila Proposal", name, "shadow_outcome"), "Pending")
		self.assertEqual(shadow.score_pending(now_datetime() + timedelta(days=5)), {"Partial": 1})

	def test_nothing_done_is_scored_not_used_only_after_the_window(self):
		self.policy("Shadow")
		name = self.suggest()
		self.assertEqual(shadow.score_pending(), {})
		self.assertEqual(shadow.score_pending(now_datetime() + timedelta(days=5)), {"Not used": 1})
		self.assertEqual(frappe.db.get_value("Nila Proposal", name, "shadow_outcome"), "Not used")

	def test_somebody_elses_quotation_never_counts(self):
		self.policy("Shadow")
		self.suggest()
		other = make_user("t.p6.b@example.com", [ROLE, "Sales User"])
		frappe.set_user(other)
		frappe.get_doc(
			{
				"doctype": "Quotation",
				"quotation_to": "Customer",
				"party_name": "Harbor Foods",
				"order_type": "Sales",
				"company": frappe.db.get_value("Company", {}, "name"),
				"items": [{"item_code": "Part D", "qty": 2, "rate": 90}],
			}
		).insert()
		frappe.set_user("Administrator")
		self.assertEqual(shadow.score_pending(), {})

	def test_a_quotation_made_before_the_suggestion_does_not_count(self):
		self.policy("Shadow")
		doc = self.quotation_by_user(lines=(("Part D", 2, 90),))
		frappe.db.set_value("Quotation", doc.name, "creation", add_days(now_datetime(), -3))
		self.suggest(qty=2)
		self.assertEqual(shadow.score_pending(), {})

	# --- accuracy, readiness, lint ------------------------------------------
	def seed_outcomes(self, exact, partial, not_used):
		for outcome, n in (("Exact", exact), ("Partial", partial), ("Not used", not_used)):
			for _ in range(n):
				frappe.get_doc(
					{
						"doctype": "Nila Proposal",
						"asked_by": self.user,
						"status": "Expired",
						"tool": "draft_quotation",
						"target_doctype": "Quotation",
						"operation": "Create",
						"summary": "x",
						"payload": {"doctype": "Quotation"},
						"payload_hash": proposals.digest({"doctype": "Quotation"}),
						"shadow": 1,
						"shadow_outcome": outcome,
					}
				).insert(ignore_permissions=True)

	def test_accuracy_is_counted_per_tool(self):
		self.seed_outcomes(exact=8, partial=1, not_used=1)
		row = next(r for r in shadow.accuracy() if r["tool"] == "draft_quotation")
		self.assertEqual((row["scored"], row["exact"], row["partial"], row["not_used"]), (10, 8, 1, 1))
		self.assertEqual((row["exact_rate"], row["useful_rate"], row["ready"]), (80.0, 90.0, True))

	def test_thin_or_weak_results_are_not_ready(self):
		self.seed_outcomes(exact=3, partial=0, not_used=0)
		self.assertFalse(
			next(r for r in shadow.accuracy() if r["tool"] == "draft_quotation")["ready"]
		)  # too few
		self.seed_outcomes(exact=0, partial=0, not_used=8)
		self.assertFalse(
			next(r for r in shadow.accuracy() if r["tool"] == "draft_quotation")["ready"]
		)  # too weak

	def test_policy_lint_warns_when_one_click_is_on_without_the_evidence(self):
		self.seed_outcomes(exact=2, partial=0, not_used=2)
		warnings = lint("Sales User", ["draft_quotation"], "Draft", {"draft_quotation": "One-click"})
		self.assertTrue(any("one-click apply is on" in w for w in warnings), warnings)
		self.assertEqual(lint("Sales User", ["draft_quotation"], "Draft", {"draft_quotation": "Shadow"}), [])
		self.seed_outcomes(exact=10, partial=0, not_used=0)
		self.assertEqual(
			lint("Sales User", ["draft_quotation"], "Draft", {"draft_quotation": "One-click"}), []
		)

	def test_report_and_scoring_api_are_for_system_managers(self):
		frappe.set_user(self.user)
		with self.assertRaises(frappe.PermissionError):
			api.shadow_report()
		with self.assertRaises(frappe.PermissionError):
			api.score_shadow_now()
		frappe.set_user("Administrator")
		self.assertIsInstance(api.shadow_report(), list)
		self.assertIsInstance(api.score_shadow_now(), dict)

	def test_the_report_lists_the_same_numbers_for_system_managers_only(self):
		from nila_ai.nila_ai.report.nila_shadow_accuracy.nila_shadow_accuracy import execute

		self.seed_outcomes(exact=2, partial=1, not_used=1)
		columns, data = execute()
		self.assertIn("exact_rate", [c["fieldname"] for c in columns])
		self.assertEqual(data, shadow.accuracy())
		frappe.set_user(self.user)
		with self.assertRaises(frappe.PermissionError):
			execute()
