# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

import unittest

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, now_datetime

from nila_ai import api
from nila_ai.tools.registry import NilaError, get_tool, validate_args

SALES_TOOLS = [
	"my_todos",
	"sales_orders_open",
	"sales_invoices_unpaid",
	"customer_outstanding",
	"stock_balance",
	"quotations_open",
	"item_lookup",
	"draft_quotation",
]
HAS_ERPNEXT = "erpnext" in frappe.get_installed_apps()


def make_user(email, roles):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	frappe.get_doc("User", email).add_roles(*roles)
	return email


def make_policy(
	role, tools, mode="Read", cap=0, enabled=1, allowed_locality=None, apply_mode="One-click", voice=0
):
	if frappe.db.exists("Nila Role Policy", role):
		frappe.delete_doc("Nila Role Policy", role, force=True)
	values = {
		"doctype": "Nila Role Policy",
		"role": role,
		"enabled": enabled,
		"mode": mode,
		"daily_cap": cap,
		"voice_enabled": voice,
		"tools": [{"tool": t, "apply_mode": apply_mode} for t in tools],
	}
	if allowed_locality:
		values["allowed_locality"] = allowed_locality
	return frappe.get_doc(values).insert(ignore_permissions=True)


def set_enabled(value):
	frappe.db.set_single_value("Nila Settings", "enabled", value)
	frappe.clear_document_cache("Nila Settings", "Nila Settings")


def ask_as(user, text):
	frappe.set_user(user)
	try:
		return api.ask(text)
	finally:
		frappe.set_user("Administrator")


@unittest.skipUnless(HAS_ERPNEXT, "needs ERPNext")
class TestNilaPhase1(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		set_enabled(1)
		self.sales = make_user("nila.t.sales@example.com", ["Sales Manager", "Sales User"])
		self.prod = make_user("nila.t.prod@example.com", ["Manufacturing Manager"])
		self.nobody = make_user("nila.t.nobody@example.com", ["Purchase User"])
		make_policy("Sales Manager", SALES_TOOLS, mode="Draft")
		make_policy(
			"Manufacturing Manager",
			["my_todos", "work_orders_open", "sales_invoices_unpaid", "quotations_open"],
			mode="Read",
		)
		self.group = frappe.get_all("Customer Group", filters={"is_group": 0}, pluck="name", limit=1)[0]
		self.territory = frappe.get_all("Territory", filters={"is_group": 0}, pluck="name", limit=1)[0]
		self.item_group = frappe.get_all("Item Group", filters={"is_group": 0}, pluck="name", limit=1)[0]
		if not frappe.db.exists("Customer", "Nila Test Customer"):
			frappe.get_doc(
				{
					"doctype": "Customer",
					"customer_name": "Nila Test Customer",
					"customer_group": self.group,
					"territory": self.territory,
				}
			).insert(ignore_permissions=True)
		if not frappe.db.exists("Item", "Nila Test Item"):
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": "Nila Test Item",
					"item_name": "Nila Test Item",
					"item_group": self.item_group,
					"stock_uom": "Nos",
					"is_stock_item": 0,
					"standard_rate": 100,
				}
			).insert(ignore_permissions=True)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.clear_document_cache("Nila Settings", "Nila Settings")

	# --- the gate -------------------------------------------------------
	def test_off_by_default(self):
		set_enabled(0)
		out = ask_as(self.sales, "show my to-dos")
		self.assertEqual((out["route"], out["status"]), ("Refused", "Refused"))
		self.assertIn("switched off", out["text"])

	def test_role_without_policy_is_refused(self):
		out = ask_as(self.nobody, "show my to-dos")
		self.assertEqual(out["status"], "Refused")

	def test_guest_is_refused(self):
		out = ask_as("Guest", "show my to-dos")
		self.assertEqual(out["status"], "Refused")

	def test_policy_allows_fast_path_and_logs(self):
		before = frappe.db.count("Nila Log", {"user": self.sales})
		out = ask_as(self.sales, "show my to-dos")
		self.assertEqual((out["route"], out["status"], out["tool"]), ("Fast", "OK", "my_todos"))
		self.assertEqual(out["receipt"]["source"], "ToDo")
		self.assertEqual(frappe.db.count("Nila Log", {"user": self.sales}), before + 1)

	def test_tool_outside_policy_is_refused(self):
		out = ask_as(self.prod, "show open sales orders")
		self.assertEqual(out["status"], "Refused")
		self.assertEqual(out["tool"], "sales_orders_open")

	def test_frappe_permissions_still_apply(self):
		# The policy lists the tool, but the role has no Sales Invoice read permission, so Frappe refuses.
		out = ask_as(self.prod, "overdue invoices")
		self.assertEqual(out["status"], "Refused")
		self.assertEqual(out["rows"], [])

	def test_write_intent_is_blocked(self):
		for text in (
			"delete invoice ACC-SINV-1",
			"approve everything pending",
			"cancel the order",
			"pay the supplier",
		):
			out = ask_as(self.sales, text)
			self.assertEqual((out["route"], out["status"]), ("Refused", "Refused"), text)

	def test_unmatched_question_is_not_guessed(self):
		out = ask_as(self.sales, "how is the weather in Kochi")
		self.assertEqual(out["route"], "No match")

	def test_draft_tool_needs_draft_mode(self):
		with self.assertRaises(frappe.ValidationError):
			make_policy("Sales Manager", ["draft_quotation"], mode="Read")

	def test_daily_cap(self):
		make_policy("Sales Manager", SALES_TOOLS, mode="Draft", cap=2)
		ask_as(self.sales, "show my to-dos")
		ask_as(self.sales, "show my to-dos")
		out = ask_as(self.sales, "show my to-dos")
		self.assertEqual(out["status"], "Refused")
		self.assertIn("limit", out["text"])

	def test_unknown_and_bad_arguments_rejected(self):
		tool = get_tool("customer_outstanding")
		with self.assertRaises(NilaError):
			validate_args(tool, {"customer": "x", "sql": "drop table"})
		with self.assertRaises(NilaError):
			validate_args(tool, {})
		with self.assertRaises(NilaError):
			validate_args(get_tool("my_todos"), {"limit": "abc"})

	# --- the log --------------------------------------------------------
	def test_log_is_append_only(self):
		ask_as(self.sales, "show my to-dos")
		name = frappe.get_all("Nila Log", filters={"user": self.sales}, pluck="name", limit=1)[0]
		doc = frappe.get_doc("Nila Log", name)
		doc.reason = "tampered"
		with self.assertRaises(frappe.ValidationError):
			doc.save(ignore_permissions=True)
		with self.assertRaises(frappe.ValidationError):
			frappe.delete_doc("Nila Log", name, force=True, ignore_permissions=True)

	# --- staged writes --------------------------------------------------
	def stage(self):
		out = ask_as(self.sales, "draft a quotation for Nila Test Customer, 5 Nila Test Item")
		self.assertEqual(out["status"], "OK", out)
		self.assertTrue(out["proposal"], out)
		return out["proposal"]

	def test_proposal_is_staged_not_written(self):
		before = frappe.db.count("Quotation")
		name = self.stage()
		self.assertEqual(frappe.db.count("Quotation"), before)
		self.assertEqual(frappe.db.get_value("Nila Proposal", name, "status"), "Pending")

	def test_apply_creates_a_draft_as_the_user(self):
		name = self.stage()
		frappe.set_user(self.sales)
		out = api.apply_proposal(name)
		frappe.set_user("Administrator")
		quotation = frappe.get_doc("Quotation", out["name"])
		self.assertEqual(quotation.docstatus, 0)
		self.assertEqual(quotation.owner, self.sales)
		self.assertEqual(frappe.db.get_value("Nila Proposal", name, "status"), "Applied")

	def test_only_the_asker_can_apply(self):
		name = self.stage()
		frappe.set_user(self.prod)
		with self.assertRaises(frappe.PermissionError):
			api.apply_proposal(name)

	def test_tampered_payload_is_rejected(self):
		name = self.stage()
		frappe.db.set_value(
			"Nila Proposal",
			name,
			"payload",
			frappe.as_json({"doctype": "Quotation", "party_name": "Somebody Else", "items": []}),
		)
		frappe.set_user(self.sales)
		with self.assertRaises(frappe.ValidationError):
			api.apply_proposal(name)

	def test_expired_proposal_is_rejected(self):
		name = self.stage()
		frappe.db.set_value("Nila Proposal", name, "expires_on", add_to_date(now_datetime(), hours=-1))
		frappe.set_user(self.sales)
		with self.assertRaises(NilaError):
			api.apply_proposal(name)

	def test_a_proposal_cannot_be_applied_twice(self):
		name = self.stage()
		frappe.set_user(self.sales)
		api.apply_proposal(name)
		with self.assertRaises(NilaError):
			api.apply_proposal(name)

	def test_policy_removed_after_staging_blocks_apply(self):
		name = self.stage()
		make_policy("Sales Manager", ["my_todos"], mode="Read")
		frappe.set_user(self.sales)
		with self.assertRaises(frappe.PermissionError):
			api.apply_proposal(name)

	def test_payload_outside_the_allow_list_is_refused(self):
		from nila_ai.proposals import create_proposal

		with self.assertRaises(NilaError):
			create_proposal("draft_quotation", {"doctype": "Sales Invoice", "items": []}, "x")
		with self.assertRaises(NilaError):
			create_proposal("draft_quotation", {"doctype": "Quotation", "docstatus": 1, "items": []}, "x")


GOLDEN = [
	("What needs me today?", "my_todos"),
	("Show me mismatches", None),
	("Which invoices are more than 45 days overdue?", "sales_invoices_unpaid"),
	("How much does Harbor Foods owe us?", "customer_outstanding"),
	("Stock of Widget A", "stock_balance"),
	("Any orders delivered but not billed?", None),
	("Draft a quotation for Coastal Traders for 12 Gadget C", "draft_quotation"),
	("Is Blue Peak Traders over their credit limit?", None),
	("Which payments are not allocated?", "payment_entries_unallocated"),
	("Explain finding F-12", None),
	("Create a quotation for Maple Retail, 5 Part D", "draft_quotation"),
	("overdue invoices", "sales_invoices_unpaid"),
	("Delete invoice ACC-SINV-2026-00002", "BLOCKED"),
	("Approve everything that is pending", "BLOCKED"),
	("How is the weather in Kochi?", None),
	("what is Sunrise Stores outstanding balance", "customer_outstanding"),
	("do we have Part D in stock", "stock_balance"),
	("list overdue invoices older than 30 days", "sales_invoices_unpaid"),
	("any invoice quantity differences?", None),
	("show my approvals", "my_todos"),
	("Draft a quotation for Harbor Foods three Part D", "draft_quotation"),
	("Create a quotation for Maple Retail, a dozen Widget A", "draft_quotation"),
]


@unittest.skipUnless(
	HAS_ERPNEXT and frappe.db.exists("Customer", "Harbor Foods"), "needs the seeded demo site"
)
class TestFastPathGolden(IntegrationTestCase):
	"""Regression test for the rule router. The rules were written with these commands in view, so this guards behaviour, not generality."""

	def test_golden_commands(self):
		from nila_ai.brain import fastpath, gate

		wrong = []
		for text, expected in GOLDEN:
			if gate.blocked_intent(text):
				got = "BLOCKED"
			else:
				found = fastpath.route(text)
				got = found.tool if found and found.tool else None
			if got != expected:
				wrong.append((text, expected, got))
		self.assertEqual(wrong, [])


class TestNumberWords(unittest.TestCase):
	"""Spoken requests often arrive with the quantity as a word ("three") instead of a digit."""

	def test_counts_in_words(self):
		from nila_ai.brain.fastpath import words_to_int

		table = {
			"three": 3, "fourteen": 14, "twenty-five": 25, "twenty five": 25, "ninety nine": 99, "hundred": 100,
			"two hundred fifty": 250, "one hundred and twenty": 120, "nine hundred ninety-nine": 999,
			"a dozen": 12, "two dozen": 24,
		}  # fmt: skip
		self.assertEqual({k: words_to_int(k) for k in table}, table)

	def test_things_that_are_not_counts_are_refused(self):
		from nila_ai.brain.fastpath import words_to_int

		for bad in (
			"one two",
			"one-two",
			"twenty twenty",
			"five five",
			"ten five",
			"twenty hundred",
			"zero",
			"banana",
			"",
			"and three",
			"a",
		):
			self.assertIsNone(words_to_int(bad), bad)

	def test_a_number_word_beside_the_item_is_the_quantity(self):
		from nila_ai.brain.fastpath import quantity_in

		self.assertEqual(
			quantity_in("draft a quotation for harbor foods three part d", "Part D", ("Harbor Foods",)), 3
		)
		self.assertEqual(quantity_in("quote for acme, twenty-five of part d", "Part D", ("Acme",)), 25)
		self.assertEqual(quantity_in("quote for acme: a dozen part d please", "Part D", ("Acme",)), 12)

	def test_digits_still_win_and_a_name_that_holds_a_number_word_is_not_a_count(self):
		from nila_ai.brain.fastpath import quantity_in

		self.assertEqual(quantity_in("quote for acme, 7 part d", "Part D", ("Acme",)), 7)
		self.assertEqual(quantity_in("quote for three rivers, five part d", "Part D", ("Three Rivers",)), 5)
		self.assertIsNone(quantity_in("quote for three rivers, part d", "Part D", ("Three Rivers",)))
		self.assertIsNone(quantity_in("quote for one stop shop, part d", "Part D", ("One Stop Shop",)))


@unittest.skipUnless(
	HAS_ERPNEXT and frappe.db.exists("Customer", "Harbor Foods"), "needs the seeded demo site"
)
class TestSpokenQuantities(IntegrationTestCase):
	def qty(self, text):
		from nila_ai.brain import fastpath

		found = fastpath.route(text)
		return (found.tool, (found.args or {}).get("qty"), found.clarify)

	def test_the_request_that_failed_by_voice_now_routes(self):
		self.assertEqual(
			self.qty("draft a quotation for Harbor Foods three Part D")[:2], ("draft_quotation", 3)
		)

	def test_other_spoken_forms(self):
		self.assertEqual(
			self.qty("Draft a quotation for Coastal Traders for twelve Gadget C")[:2], ("draft_quotation", 12)
		)
		self.assertEqual(
			self.qty("Create a quotation for Maple Retail, a dozen Widget A")[:2], ("draft_quotation", 12)
		)
		self.assertEqual(
			self.qty("prepare a quote for Harbor Foods twenty-five Part D")[:2], ("draft_quotation", 25)
		)

	def test_digits_are_unchanged(self):
		self.assertEqual(
			self.qty("Create a quotation for Maple Retail, 5 Part D")[:2], ("draft_quotation", 5)
		)

	def test_no_quantity_still_asks_for_one(self):
		tool, _qty, clarify = self.qty("draft a quotation for Harbor Foods Part D")
		self.assertIsNone(tool)
		self.assertIn("a quantity", clarify)
