# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

import unittest
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate

from nila_ai import api, proposals
from nila_ai.findings import engine
from nila_ai.findings.registry import _REGISTRY, MAX_HITS, Check, Hit, sync_checks
from nila_ai.tests.test_phase1 import HAS_ERPNEXT, make_policy, make_user, set_enabled
from nila_ai.tools.registry import NilaError, get_tool, sync_registry

# ERPNext's roles when ERPNext is installed, core Frappe roles otherwise (the tests that need Sales Invoice are skipped without it).
ALLOWED_ROLE = "Accounts Manager" if HAS_ERPNEXT else "Website Manager"
DENIED_ROLE = "Manufacturing User" if HAS_ERPNEXT else "Newsletter Manager"
NOBODY_ROLE = "Website Manager" if HAS_ERPNEXT else "Report Manager"  # a role with no Nila policy
KEY = "t_dummy"
HITS = {"items": []}  # what the dummy check currently "sees"


def dummy_run(_days):
	if HITS.get("boom"):
		raise RuntimeError("check exploded")
	for ref in HITS["items"]:
		yield Hit(HITS.get("dt", "User"), ref, f"{ref} looks wrong")


def dummy_check(**kw):
	values = dict(
		key=KEY,
		title="Dummy",
		description="test",
		severity="Medium",
		run=dummy_run,
		threshold=0,
		requires_app=None,
		read_doctypes=("User",),
		fix_tool=None,
	)
	values.update(kw)
	return Check(**values)


def fkey(ref):
	return engine.finding_key(KEY, HITS.get("dt", "User"), ref)


def status_of(ref):
	return frappe.db.get_value("Nila Finding", fkey(ref), "status")


class TestFindingLifecycle(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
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

	def run_check(self):
		return engine.run_one(KEY)

	def test_findings_are_created_once(self):
		self.run_check()
		self.run_check()
		self.assertEqual(frappe.db.count("Nila Finding", {"check": KEY}), 2)
		self.assertEqual(status_of("a@x.com"), "Open")

	def test_condition_clearing_resolves_every_live_state(self):
		self.run_check()
		frappe.db.set_value("Nila Finding", fkey("a@x.com"), "status", "Acknowledged")
		frappe.db.set_value(
			"Nila Finding", fkey("b@x.com"), {"status": "Snoozed", "snoozed_until": add_days(nowdate(), 5)}
		)
		HITS["items"] = []
		self.run_check()
		for ref in ("a@x.com", "b@x.com"):
			self.assertEqual(status_of(ref), "Resolved")
			self.assertEqual(frappe.db.get_value("Nila Finding", fkey(ref), "resolution"), "Auto-verified")

	def test_a_returning_problem_reopens(self):
		self.run_check()
		HITS["items"] = []
		self.run_check()
		self.assertEqual(status_of("a@x.com"), "Resolved")
		HITS["items"] = ["a@x.com"]
		self.run_check()
		self.assertEqual(status_of("a@x.com"), "Open")
		self.assertEqual(frappe.db.get_value("Nila Finding", fkey("a@x.com"), "reopen_count"), 1)

	def test_a_failing_check_resolves_nothing(self):
		self.run_check()
		HITS["boom"] = True
		out = self.run_check()
		self.assertEqual(out["status"], "Error")
		self.assertEqual(status_of("a@x.com"), "Open")
		self.assertIn("exploded", frappe.db.get_value("Nila Check", KEY, "last_error"))

	def test_a_disabled_check_resolves_nothing(self):
		self.run_check()
		frappe.db.set_value("Nila Check", KEY, "enabled", 0)
		HITS["items"] = []
		self.assertEqual(self.run_check()["status"], "Disabled")
		self.assertEqual(status_of("a@x.com"), "Open")

	def test_a_truncated_run_resolves_nothing(self):
		self.run_check()
		HITS["items"] = [f"u{i}@x.com" for i in range(MAX_HITS + 5)]
		out = self.run_check()
		self.assertEqual(out["status"], "Truncated")
		self.assertEqual(status_of("a@x.com"), "Open")  # not in the capped list, but not closed either

	def test_an_expired_snooze_reopens_only_if_the_problem_remains(self):
		self.run_check()
		past = add_days(nowdate(), -1)
		for ref in ("a@x.com", "b@x.com"):
			frappe.db.set_value("Nila Finding", fkey(ref), {"status": "Snoozed", "snoozed_until": past})
		HITS["items"] = ["a@x.com"]
		self.run_check()
		self.assertEqual(status_of("a@x.com"), "Open")
		self.assertEqual(status_of("b@x.com"), "Resolved")

	def test_a_snooze_that_has_not_expired_holds(self):
		self.run_check()
		frappe.db.set_value(
			"Nila Finding", fkey("a@x.com"), {"status": "Snoozed", "snoozed_until": add_days(nowdate(), 3)}
		)
		self.run_check()
		self.assertEqual(status_of("a@x.com"), "Snoozed")

	def test_threshold_override_reaches_the_check(self):
		seen = []

		def spy(days):
			seen.append(days)
			return []

		with patch.dict(_REGISTRY, {KEY: dummy_check(run=spy, threshold=30)}):
			self.run_check()
			frappe.db.set_value("Nila Check", KEY, "threshold", 5)
			self.run_check()
		self.assertEqual(seen, [30, 5])


class TestFindingVisibility(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.patcher = patch.dict(_REGISTRY, {KEY: dummy_check(read_doctypes=("Sales Invoice",))})
		self.patcher.start()
		sync_checks()
		sync_registry()
		frappe.db.delete("Nila Finding", {"check": KEY})
		HITS.clear()
		HITS["items"] = ["a@x.com"]
		HITS["dt"] = ""  # no record to point at: only the check's own read rights decide
		engine.run_one(KEY)
		set_enabled(1)
		self.allowed = make_user("t.fin.allowed@example.com", [ALLOWED_ROLE])
		self.denied = make_user("t.fin.denied@example.com", [DENIED_ROLE])
		for role in ("Desk User", "All"):
			frappe.db.delete("Nila Role Policy", {"role": role})
		make_policy(ALLOWED_ROLE, ["my_todos"])
		make_policy(DENIED_ROLE, ["my_todos"])

	def tearDown(self):
		frappe.set_user("Administrator")
		self.patcher.stop()
		frappe.db.delete("Nila Finding", {"check": KEY})
		frappe.db.delete("Nila Check", {"name": KEY})

	def as_user(self, user, fn, *args):
		frappe.set_user(user)
		try:
			return fn(*args)
		finally:
			frappe.set_user("Administrator")

	@unittest.skipUnless(HAS_ERPNEXT, "needs ERPNext for Sales Invoice")
	def test_only_people_who_can_read_what_the_check_names_see_it(self):
		def mine(user):
			return [r["name"] for r in self.as_user(user, api.my_findings) if r["check"] == KEY]

		self.assertEqual(mine(self.allowed), [fkey("a@x.com")])
		self.assertEqual(mine(self.denied), [])

	@unittest.skipUnless(HAS_ERPNEXT, "needs ERPNext for Sales Invoice")
	def test_a_hidden_finding_cannot_be_acted_on_and_looks_missing(self):
		with self.assertRaises(NilaError) as cm:
			self.as_user(self.denied, api.acknowledge_finding, fkey("a@x.com"))
		self.assertIn("not found", str(cm.exception))
		self.assertEqual(status_of("a@x.com"), "Open")

	def test_someone_without_a_nila_policy_gets_nothing(self):
		nobody = make_user("t.fin.nobody@example.com", [NOBODY_ROLE])
		with self.assertRaises(frappe.PermissionError):
			self.as_user(nobody, api.my_findings)

	@unittest.skipUnless(HAS_ERPNEXT, "needs ERPNext for Sales Invoice")
	def test_acknowledge_and_snooze(self):
		self.as_user(self.allowed, api.acknowledge_finding, fkey("a@x.com"))
		self.assertEqual(status_of("a@x.com"), "Acknowledged")
		self.as_user(self.allowed, api.snooze_finding, fkey("a@x.com"), 7)
		self.assertEqual(status_of("a@x.com"), "Snoozed")
		with self.assertRaises(NilaError):
			self.as_user(self.allowed, api.snooze_finding, fkey("a@x.com"), 0)

	def run_tool(self, user, arguments):
		frappe.set_user(user)
		try:
			return get_tool("findings_open").handler(arguments)
		finally:
			frappe.set_user("Administrator")

	@unittest.skipUnless(HAS_ERPNEXT, "needs ERPNext for Sales Invoice")
	def test_the_findings_tool_lists_only_what_the_person_may_see(self):
		allowed = self.run_tool(self.allowed, {})
		self.assertIn(KEY, [r["check"] for r in allowed["rows"]])
		self.assertEqual(allowed["source"], "Nila Finding")
		self.assertEqual([r for r in self.run_tool(self.denied, {})["rows"] if r["check"] == KEY], [])

	@unittest.skipUnless(HAS_ERPNEXT, "needs ERPNext for Sales Invoice")
	def test_the_findings_tool_filters_by_check_and_rejects_an_unknown_one(self):
		self.assertTrue(self.run_tool(self.allowed, {"check": KEY})["rows"])
		self.assertIn("no open", self.run_tool(self.allowed, {"check": "negative_stock"})["text"].lower())
		with self.assertRaises(NilaError):
			self.run_tool(self.allowed, {"check": "not_a_check"})

	def test_the_findings_tool_is_read_only_and_registered(self):
		self.assertEqual(get_tool("findings_open").risk, "Read")

	def test_a_check_naming_a_missing_doctype_hides_its_findings_instead_of_crashing(self):
		with patch.dict(_REGISTRY, {KEY: dummy_check(read_doctypes=("Nila Doctype That Does Not Exist",))}):
			self.assertEqual(
				[r for r in self.as_user(self.allowed, api.my_findings) if r["check"] == KEY], []
			)

	def test_only_system_managers_can_run_checks_on_demand(self):
		with self.assertRaises(frappe.PermissionError):
			self.as_user(self.allowed, api.run_checks_now)


@unittest.skipUnless(
	HAS_ERPNEXT and frappe.db.exists("Company", "Demo Traders") and frappe.db.exists("Item", "Part D"),
	"needs the Demo Traders dev data",
)
class TestDeliveredNotBilledFix(IntegrationTestCase):
	"""Finding to staged fix to applied draft to automatic closure, on real ERPNext documents."""

	def setUp(self):
		frappe.set_user("Administrator")
		set_enabled(1)
		sync_checks()
		sync_registry()
		self.accounts = make_user("t.fix.accounts@example.com", ["Accounts Manager", "Accounts User"])
		self.prod = make_user("t.fix.prod@example.com", ["Manufacturing Manager", "Manufacturing User"])
		make_policy("Accounts Manager", ["fix_delivered_not_billed"], mode="Draft")
		make_policy("Manufacturing Manager", ["fix_delivered_not_billed"], mode="Draft")
		from nila_ai.tests import seed as sd

		customer = "T Fix Customer"
		if not frappe.db.exists("Customer", customer):
			frappe.get_doc(
				{
					"doctype": "Customer",
					"customer_name": customer,
					"customer_group": sd.first_leaf("Customer Group"),
					"territory": sd.first_leaf("Territory"),
				}
			).insert(ignore_permissions=True)
		self.so = sd.so(customer, "Part D", 2, 90, 20)
		sd.dn_from(self.so, 15)
		self.key = engine.finding_key("delivered_not_billed", "Sales Order", self.so.name)
		engine.run_one("delivered_not_billed")
		self.sd = sd

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_whole_loop(self):
		self.assertEqual(frappe.db.get_value("Nila Finding", self.key, "status"), "Open")
		# a role that cannot create invoices is refused, even with the tool in its policy
		frappe.set_user(self.prod)
		with self.assertRaises((NilaError, frappe.PermissionError)):
			api.draft_finding_fix(self.key)
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Nila Finding", self.key, "status"), "Open")
		# accounts stages the fix
		frappe.set_user(self.accounts)
		out = api.draft_finding_fix(self.key)
		prop = out["proposal"]
		self.assertEqual(out["proposal_card"]["name"], prop)  # what the orb needs to draw Apply / Reject
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Nila Finding", self.key, "status"), "Fix Drafted")
		self.assertEqual(frappe.db.get_value("Nila Proposal", prop, "operation"), "Map")
		# nothing exists yet
		self.assertFalse(
			frappe.db.exists("Sales Invoice Item", {"sales_order": self.so.name, "docstatus": ["<", 2]})
		)
		# someone else cannot apply it
		frappe.set_user(self.prod)
		with self.assertRaises(frappe.PermissionError):
			proposals.apply(prop)
		# a tampered payload is rejected
		frappe.set_user("Administrator")
		frappe.db.set_value(
			"Nila Proposal",
			prop,
			"payload",
			frappe.as_json({"mapper": "sales_order_to_invoice", "source_name": "SO-OTHER"}),
		)
		frappe.set_user(self.accounts)
		with self.assertRaises(frappe.ValidationError):
			proposals.apply(prop)
		frappe.set_user("Administrator")
		frappe.db.set_value(
			"Nila Proposal",
			prop,
			"payload",
			frappe.as_json({"mapper": "sales_order_to_invoice", "source_name": self.so.name}),
		)
		# the asker applies it: a draft invoice appears and the finding stays until a person submits
		frappe.set_user(self.accounts)
		applied = proposals.apply(prop)
		frappe.set_user("Administrator")
		self.assertEqual(applied["doctype"], "Sales Invoice")
		self.assertEqual(frappe.db.get_value("Sales Invoice", applied["name"], "docstatus"), 0)
		engine.run_one("delivered_not_billed")
		self.assertEqual(frappe.db.get_value("Nila Finding", self.key, "status"), "Fix Drafted")
		# a person submits it, the next run closes the finding on its own
		frappe.set_user(self.accounts)
		frappe.get_doc("Sales Invoice", applied["name"]).submit()
		frappe.set_user("Administrator")
		engine.run_one("delivered_not_billed")
		self.assertEqual(frappe.db.get_value("Nila Finding", self.key, "status"), "Resolved")

	def test_a_rejected_fix_returns_the_finding_to_open(self):
		frappe.set_user(self.accounts)
		prop = api.draft_finding_fix(self.key)["proposal"]
		api.reject_proposal(prop)
		frappe.set_user("Administrator")
		engine.run_one("delivered_not_billed")
		self.assertEqual(frappe.db.get_value("Nila Finding", self.key, "status"), "Open")

	def test_the_mapper_payload_is_allow_listed(self):
		with self.assertRaises(NilaError):
			proposals.check_payload({"mapper": "delete_everything", "source_name": "x"})
		with self.assertRaises(NilaError):
			proposals.check_payload({"mapper": "sales_order_to_invoice", "source_name": "x", "extra": 1})


@unittest.skipUnless(HAS_ERPNEXT, "needs ERPNext")
class TestCreditLimitCheck(unittest.TestCase):
	"""The check uses ERPNext's own limit and balance rules; these tests stand in for those two helpers."""

	def hits(self, limit, owed, bypass=False, pairs=(("Acme", "Demo Co"),)):
		from nila_ai.findings import checks

		with (
			patch("nila_ai.findings.checks._credit_candidates", return_value=list(pairs)),
			patch(
				"erpnext.selling.doctype.customer.customer.get_credit_limit_settings",
				return_value=(limit, bypass),
			),
			patch(
				"erpnext.selling.doctype.customer.customer.get_customer_outstanding", return_value=owed
			) as out,
		):
			return [h.message for h in checks.over_credit_limit(0)], out

	def test_over_the_limit_is_a_finding_that_names_the_company(self):
		messages, _out = self.hits(1000.0, 1500.0)
		self.assertEqual(len(messages), 1)
		self.assertIn("1,500.00", messages[0])
		self.assertIn("1,000.00", messages[0])
		self.assertIn("(Demo Co)", messages[0])

	def test_at_or_under_the_limit_is_not(self):
		self.assertEqual(self.hits(1000.0, 1000.0)[0], [])
		self.assertEqual(self.hits(1000.0, 10.0)[0], [])

	def test_no_limit_means_no_check_and_no_balance_lookup(self):
		messages, out = self.hits(0.0, 99999.0)
		self.assertEqual(messages, [])
		out.assert_not_called()

	def test_a_bypassed_sales_order_check_is_passed_on_to_the_balance(self):
		_messages, out = self.hits(1000.0, 10.0, bypass=True)
		self.assertTrue(out.call_args.kwargs["ignore_outstanding_sales_order"])
