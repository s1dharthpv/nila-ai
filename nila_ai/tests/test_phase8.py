# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

"""Phase 8: the Raven adapter, tested against a stand-in bot.

Raven is not installed on the test site, so these tests prove Nila's side: which messages she answers, as whom, with what, and
where. They do not prove Raven's side (its real field names and bot API), which comes from Raven's published source.
"""

import unittest
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from nila_ai import raven
from nila_ai.tests.test_phase1 import HAS_ERPNEXT, make_policy, make_user, set_enabled

BOT = "nila-test-bot"


class FakeBot:
	"""Just enough of Raven's Bot document: a DM lookup and a send that records what would be posted."""

	def __init__(self, dms, is_ai_bot=0):
		self.dms, self.is_ai_bot, self.sent = dms, is_ai_bot, []

	def get(self, key):
		return getattr(self, key, None)

	def get_dm_channel_id(self, user_id):
		return self.dms.get(user_id)

	def send_message(self, channel_id, text=None, link_doctype=None, link_document=None, **kw):
		self.sent.append(
			{
				"channel": channel_id,
				"text": text,
				"link_doctype": link_doctype,
				"link_document": link_document,
			}
		)
		return "RM-1"


def message(owner, channel, text="show my to-dos", **kw):
	return frappe._dict(
		{
			"name": "RM-in-1",
			"owner": owner,
			"channel_id": channel,
			"text": text,
			"message_type": "Text",
			"is_bot_message": 0,
			**kw,
		}
	)


def set_bot_setting(value):
	frappe.db.set_single_value("Nila Settings", "raven_bot", value)
	frappe.clear_document_cache("Nila Settings", "Nila Settings")


class RavenCase(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		set_enabled(1)
		set_bot_setting(BOT)
		self.user = make_user("t.p8.a@example.com", ["Website Manager"])
		self.other = make_user("t.p8.b@example.com", ["Website Manager"])
		for role in ("Desk User", "All"):
			frappe.db.delete("Nila Role Policy", {"role": role})
		make_policy("Website Manager", ["my_todos"])
		self.bot = FakeBot({self.user: "DM-A", self.other: "DM-B"})
		self.addCleanup(self.finish)

	def finish(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		set_bot_setting("")
		frappe.db.commit()  # the shared dev site must not keep the test bot name

	def answer(self, msg, run_as=None):
		"""Run the adapter for one incoming message, as a queued job would: as the sender. Returns what the bot posted."""
		frappe.set_user(run_as or msg.owner)
		try:
			with (
				patch("nila_ai.raven._bot", return_value=self.bot),
				patch("nila_ai.raven._message", return_value=msg),
			):
				raven.handle(msg.name)
		finally:
			frappe.set_user("Administrator")
		return self.bot.sent


class TestWhichMessagesGetAnswered(RavenCase):
	def enqueued(self, msg, bot=None):
		with (
			patch("nila_ai.raven._bot", return_value=bot or self.bot),
			patch("nila_ai.raven.frappe.enqueue") as job,
		):
			raven.on_message(msg)
		return job

	def test_the_hook_is_one_named_doctype_never_a_wildcard(self):
		events = frappe.get_hooks(
			"doc_events", app_name="nila_ai"
		)  # this app's own hooks, not the whole bench
		self.assertIn("Raven Message", events)
		self.assertNotIn("*", events)
		self.assertEqual(events["Raven Message"]["after_insert"], ["nila_ai.raven.on_message"])

	def test_nothing_happens_without_a_bot_name_or_without_raven(self):
		set_bot_setting("")
		self.assertFalse(self.enqueued(message(self.user, "DM-A")).called)
		set_bot_setting(BOT)
		raven.on_message(message(self.user, "DM-A"))  # Raven is not installed here: must be a quiet no-op

	def test_a_direct_message_to_the_bot_is_queued_once_by_id(self):
		job = self.enqueued(message(self.user, "DM-A"))
		job.assert_called_once()
		kwargs = job.call_args.kwargs
		self.assertEqual(
			(kwargs["job_id"], kwargs["deduplicate"], kwargs["message"]),
			("nila_raven_RM-in-1", True, "RM-in-1"),
		)

	def test_channels_and_other_peoples_dms_are_ignored(self):
		self.assertFalse(self.enqueued(message(self.user, "CH-general")).called)
		self.assertFalse(self.enqueued(message(self.user, "DM-B")).called)  # somebody else's conversation
		self.assertFalse(self.enqueued(message("stranger@example.com", "DM-A")).called)

	def test_bot_messages_and_non_text_are_ignored(self):
		self.assertFalse(self.enqueued(message(self.user, "DM-A", is_bot_message=1)).called)
		self.assertFalse(self.enqueued(message(self.user, "DM-A", message_type="Image")).called)

	def test_if_the_bot_is_in_ravens_ai_mode_nila_steps_aside(self):
		self.assertFalse(
			self.enqueued(message(self.user, "DM-A"), bot=FakeBot({self.user: "DM-A"}, is_ai_bot=1)).called
		)
		bot = FakeBot({self.user: "DM-A"}, is_ai_bot=1)
		self.bot = bot
		self.assertEqual(self.answer(message(self.user, "DM-A")), [])


class TestTheAnswer(RavenCase):
	def test_she_answers_in_the_same_dm_as_the_person_who_asked(self):
		frappe.get_doc(
			{
				"doctype": "ToDo",
				"description": "Call Harbor Foods",
				"allocated_to": self.user,
				"status": "Open",
			}
		).insert(ignore_permissions=True)
		sent = self.answer(message(self.user, "DM-A", text="<p>show my to-dos</p>"))
		self.assertEqual([m["channel"] for m in sent], ["DM-A"])
		self.assertIn("1 open to-do", sent[0]["text"])
		self.assertIn("Call Harbor Foods", sent[0]["text"])
		self.assertIn("No model was used", sent[0]["text"])

	def test_she_runs_as_the_sender_so_nobody_sees_somebody_elses_data(self):
		frappe.get_doc(
			{
				"doctype": "ToDo",
				"description": "SECRET-OF-B-9917",
				"allocated_to": self.other,
				"status": "Open",
			}
		).insert(ignore_permissions=True)
		sent = self.answer(message(self.user, "DM-A"))
		self.assertNotIn("SECRET-OF-B-9917", sent[0]["text"])

	def test_a_job_that_is_not_running_as_the_sender_does_not_answer(self):
		self.assertEqual(self.answer(message(self.user, "DM-A"), run_as=self.other), [])
		self.assertEqual(self.answer(message(self.user, "DM-A"), run_as="Administrator"), [])

	def test_a_role_without_a_policy_is_refused_in_chat(self):
		frappe.db.delete("Nila Role Policy", {"role": "Website Manager"})
		self.assertIn("not enabled", self.answer(message(self.user, "DM-A"))[0]["text"])

	def test_the_master_switch_applies_in_chat(self):
		set_enabled(0)
		self.assertIn("switched off", self.answer(message(self.user, "DM-A"))[0]["text"])

	def test_destructive_requests_are_refused_in_chat_too(self):
		self.assertIn(
			"cannot delete", self.answer(message(self.user, "DM-A", text="delete every invoice"))[0]["text"]
		)

	def test_a_failure_gives_a_plain_reply_and_no_stack_trace(self):
		with patch("nila_ai.brain.runtime.handle", side_effect=RuntimeError("secret internals")):
			sent = self.answer(message(self.user, "DM-A"))
		self.assertIn("Something went wrong", sent[0]["text"])
		self.assertNotIn("secret internals", sent[0]["text"])

	def test_replies_are_escaped_html(self):
		out = raven.render(
			{
				"text": "<script>alert(1)</script>",
				"rows": [{"name": "<img src=x onerror=alert(1)>", "customer": "A & B"}],
				"receipt": None,
			}
		)
		self.assertNotIn("<script>", out)
		self.assertNotIn("<img", out)
		self.assertIn("&lt;script&gt;", out)
		self.assertIn("A &amp; B", out)

	def test_only_five_rows_are_listed(self):
		out = raven.render({"text": "x", "rows": [{"name": f"R{i}"} for i in range(8)]})
		self.assertEqual(out.count("<li>"), 5)
		self.assertIn("and 3 more", out)


@unittest.skipUnless(
	HAS_ERPNEXT and frappe.db.exists("Customer", "Harbor Foods") and frappe.db.exists("Item", "Part D"),
	"needs the demo data (nila_ai.tests.seed)",
)
class TestDraftsInChat(RavenCase):
	def setUp(self):
		super().setUp()
		self.user = make_user("t.p8.sales@example.com", ["Sales Manager", "Sales User"])
		self.bot = FakeBot({self.user: "DM-S"})

	def draft(self, apply_mode):
		make_policy("Sales Manager", ["my_todos", "draft_quotation"], mode="Draft", apply_mode=apply_mode)
		before = frappe.db.count("Quotation")
		sent = self.answer(message(self.user, "DM-S", text="draft a quotation for Harbor Foods 2 Part D"))
		self.assertEqual(
			frappe.db.count("Quotation"), before
		)  # staging never creates the quotation, and chat cannot apply
		return sent

	def test_a_draft_is_staged_with_a_link_card_and_never_applied_from_chat(self):
		sent = self.draft("One-click")
		self.assertEqual(len(sent), 2)
		self.assertEqual(sent[1]["link_doctype"], "Nila Proposal")
		self.assertIn("Open it in Desk", sent[1]["text"])

	def test_in_shadow_mode_chat_says_it_is_only_a_suggestion(self):
		sent = self.draft("Shadow")
		self.assertIn("cannot be applied from chat", sent[1]["text"])
