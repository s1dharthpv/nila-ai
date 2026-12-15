# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

import json
import re
import unittest
from typing import ClassVar
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, now_datetime

from nila_ai import settings, tasks
from nila_ai.brain import gate
from nila_ai.llm import redact
from nila_ai.llm.types import LLMError
from nila_ai.tests.test_llm import make_provider
from nila_ai.tests.test_phase1 import HAS_ERPNEXT, ask_as, make_policy, make_user, set_enabled

KEY = "sk-test-secret-123"
OVERDUE = "Overdue invoices"


def tool_reply(name, args):
	return {
		"choices": [
			{
				"finish_reason": "tool_calls",
				"message": {
					"content": None,
					"tool_calls": [
						{
							"id": "c1",
							"type": "function",
							"function": {"name": name, "arguments": json.dumps(args)},
						}
					],
				},
			}
		],
		"usage": {"prompt_tokens": 10, "completion_tokens": 5},
	}


def text_reply(text):
	return {
		"choices": [{"finish_reason": "stop", "message": {"content": text}}],
		"usage": {"prompt_tokens": 20, "completion_tokens": 5},
	}


class TestRedactUnit(unittest.TestCase):
	OUT: ClassVar[dict] = {
		"text": "Harbor Foods owes 2,250.00",
		"rows": [{"name": "SI-1", "customer": "Harbor Foods", "outstanding_amount": 2250.0}],
		"source": "Sales Invoice",
		"count": 1,
	}

	def test_no_rules_changes_nothing(self):
		text, rows, withheld = redact.apply(self.OUT, {})
		self.assertEqual((text, rows, withheld), (self.OUT["text"], self.OUT["rows"], []))

	def test_a_rule_for_this_record_type_strips_the_field_and_the_summary(self):
		text, rows, withheld = redact.apply(self.OUT, {"Sales Invoice": {"outstanding_amount"}})
		self.assertEqual(withheld, ["outstanding_amount"])
		self.assertNotIn("outstanding_amount", rows[0])
		self.assertNotIn("2,250", text)  # the summary may quote the value, so it is replaced
		self.assertIn("1 record(s) found", text)

	def test_a_rule_for_another_record_type_does_nothing(self):
		text, _rows, withheld = redact.apply(self.OUT, {"Customer": {"outstanding_amount"}})
		self.assertEqual((text, withheld), (self.OUT["text"], []))

	def test_a_wildcard_rule_only_acts_when_the_field_is_present(self):
		_, rows, withheld = redact.apply(self.OUT, {"*": {"customer"}})
		self.assertEqual(withheld, ["customer"])
		self.assertNotIn("customer", rows[0])
		text, _, none = redact.apply(self.OUT, {"*": {"gstin"}})
		self.assertEqual((text, none), (self.OUT["text"], []))


@unittest.skipUnless(HAS_ERPNEXT, "needs ERPNext")
class TestModelBoundary(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		set_enabled(1)
		self.user = make_user("t.p4.accounts@example.com", ["Accounts Manager", "Accounts User"])
		frappe.db.delete("Nila Role Policy", {"role": ["in", ["Desk User", "All"]]})
		frappe.db.delete("Nila Model Call")
		make_provider("P4", priority=1, api_key=KEY)
		self.policy = make_policy("Accounts Manager", ["sales_invoices_unpaid", "my_todos"])
		if not frappe.db.count("Sales Invoice", {"docstatus": 1, "outstanding_amount": [">", 0]}):
			self.skipTest("needs unpaid invoices on the dev site")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.clear_document_cache("Nila Settings", "Nila Settings")

	def redact_field(self, source, field):
		self.policy.reload()
		self.policy.append("model_redactions", {"source_doctype": source, "field_name": field})
		self.policy.save(ignore_permissions=True)

	def ask_with_scripted_provider(self, question="anything I should worry about today?"):
		"""Runs the real chain, client and adapter. Only the HTTP call is replaced. Returns (reply, bodies sent)."""
		bodies, script = (
			[],
			[tool_reply("sales_invoices_unpaid", {"min_days_overdue": 1}), text_reply("Done.")],
		)

		def fake_post(url, headers, body, timeout):
			bodies.append(json.dumps(body))
			return script.pop(0)

		# The address check resolves DNS, which these tests must not need; it has its own tests (TestSsrf).
		with (
			patch("nila_ai.llm.client.ssrf.validate_base_url"),
			patch("nila_ai.llm.client.http.post_json", side_effect=fake_post),
		):
			return ask_as(self.user, question), bodies

	def test_control_without_a_rule_the_value_does_reach_the_provider(self):
		reply, bodies = self.ask_with_scripted_provider()
		self.assertEqual(reply["route"], "LLM")
		self.assertIn("outstanding_amount", bodies[-1])

	def test_a_redacted_field_never_reaches_the_provider_but_the_user_still_sees_it(self):
		self.redact_field("Sales Invoice", "outstanding_amount")
		reply, bodies = self.ask_with_scripted_provider()
		self.assertEqual(len(bodies), 2)
		for body in bodies:
			self.assertNotIn("outstanding_amount", body)
		values = {str(int(r["outstanding_amount"])) for r in reply["rows"]}
		self.assertTrue(values)
		for value in values:
			self.assertFalse(re.search(rf"\b{value}\b", bodies[-1].replace(",", "")), value)
		self.assertIn("outstanding_amount", reply["rows"][0])  # their own screen is unaffected
		self.assertEqual(reply["receipt"]["steps"][0]["withheld"], ["outstanding_amount"])

	def test_the_flight_recorder_keeps_the_exact_body_and_never_the_key(self):
		self.redact_field("Sales Invoice", "outstanding_amount")
		_reply, bodies = self.ask_with_scripted_provider()
		calls = frappe.get_all(
			"Nila Model Call",
			fields=["name", "user", "status", "withheld", "request_body", "tokens_in"],
			order_by="creation asc",
		)
		self.assertEqual(len(calls), 2)
		for call, sent in zip(calls, bodies, strict=True):
			self.assertEqual(json.loads(call.request_body), json.loads(sent))
			self.assertNotIn(KEY, call.request_body)
			self.assertEqual(call.user, self.user)
		self.assertEqual(calls[-1].withheld, "outstanding_amount")

	def test_recording_can_be_switched_off(self):
		self.addCleanup(frappe.db.set_single_value, "Nila Settings", "record_model_calls", 1)
		frappe.db.set_single_value("Nila Settings", "record_model_calls", 0)
		frappe.clear_document_cache("Nila Settings", "Nila Settings")
		self.ask_with_scripted_provider()
		self.assertEqual(frappe.db.count("Nila Model Call"), 0)

	def test_a_failed_call_is_recorded_as_an_error(self):
		with (
			patch("nila_ai.llm.client.ssrf.validate_base_url"),
			patch("nila_ai.llm.client.http.post_json", side_effect=LLMError("timeout", "too slow")),
		):
			ask_as(self.user, "anything I should worry about today?")
		call = frappe.get_all("Nila Model Call", fields=["status", "error", "request_body"])[0]
		self.assertEqual(call.status, "Error")
		self.assertIn("timeout", call.error)
		self.assertTrue(call.request_body)  # what was about to be sent is still on record

	def test_only_system_managers_can_read_the_recorder(self):
		self.ask_with_scripted_provider()
		frappe.set_user(self.user)
		self.assertFalse(frappe.has_permission("Nila Model Call", "read"))
		frappe.set_user("Administrator")
		self.assertTrue(frappe.has_permission("Nila Model Call", "read"))

	def test_the_daily_purge_removes_old_recordings(self):
		self.ask_with_scripted_provider()
		old = frappe.get_all("Nila Model Call", pluck="name")
		for name in old:
			frappe.db.set_value("Nila Model Call", name, "creation", add_days(now_datetime(), -400))
		tasks.purge_logs()
		self.assertEqual(frappe.db.count("Nila Model Call"), 0)

	def test_policies_merge_rules_across_roles(self):
		self.redact_field("Sales Invoice", "outstanding_amount")
		make_user("t.p4.both@example.com", ["Accounts Manager", "Sales Manager"])
		other = make_policy("Sales Manager", ["my_todos"])
		other.append("model_redactions", {"field_name": "grand_total"})
		other.save(ignore_permissions=True)
		policy, _ = gate.resolve_policy("t.p4.both@example.com")
		self.assertEqual(policy.redactions["Sales Invoice"], {"outstanding_amount"})
		self.assertEqual(policy.redactions["*"], {"grand_total"})

	def test_receipts_say_whether_a_model_was_used(self):
		fast = ask_as(self.user, "overdue invoices")
		self.assertFalse(fast["receipt"]["sent_to_model"])
		self.assertTrue(fast["receipt"]["title"])
		llm, _ = self.ask_with_scripted_provider()
		self.assertTrue(llm["receipt"]["sent_to_model"])
		self.assertTrue(llm["receipt"]["steps"][0]["title"])

	def test_golden_set_the_overdue_total_is_the_sum_of_the_cited_rows(self):
		reply = ask_as(self.user, "overdue invoices")
		rows = reply["rows"]
		self.assertEqual(reply["receipt"]["row_count"], len(rows))
		self.assertEqual(reply["receipt"]["source"], "Sales Invoice")
		for row in rows:
			self.assertTrue(frappe.db.exists("Sales Invoice", row["name"]))
		quoted = float(re.search(r"([\d,]+\.\d\d) outstanding", reply["text"]).group(1).replace(",", ""))
		self.assertAlmostEqual(quoted, sum(r["outstanding_amount"] for r in rows), places=2)
