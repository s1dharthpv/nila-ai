# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

"""The Raven adapter against a real Raven, not a stand-in. Runs only where Raven is installed (the CI job "Raven integration").

It proves the parts a stand-in cannot: Raven's real Message, Channel and Bot documents accept what the adapter reads and writes, the
hook fires for a real direct message to the bot, the reply lands in that same conversation, and nothing else answers.
"""

import unittest
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from nila_ai import raven
from nila_ai.proposals import digest
from nila_ai.tests.test_phase1 import make_policy, make_user, set_enabled

HAS_RAVEN = bool(frappe.db.exists("DocType", "Raven Bot"))
JOB = "nila_ai.raven.handle"


def raven_user(email):
	return frappe.db.get_value("Raven User", {"user": email}, "name")


@unittest.skipUnless(HAS_RAVEN, "needs Raven installed")
class TestAgainstRealRaven(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		set_enabled(1)
		self.user = make_user("t.rv.a@example.com", ["Website Manager", "Raven User"])
		self.peer = make_user("t.rv.b@example.com", ["Website Manager", "Raven User"])
		self.assertTrue(raven_user(self.user), "Raven did not create a Raven User for the test user")
		for role in ("Desk User", "All"):
			frappe.db.delete("Nila Role Policy", {"role": role})
		make_policy("Website Manager", ["my_todos"])
		self.bot = frappe.get_doc(
			{"doctype": "Raven Bot", "bot_name": "nila-live-" + frappe.generate_hash(length=6)}
		).insert()
		frappe.db.set_single_value("Nila Settings", "raven_bot", self.bot.name)
		frappe.clear_document_cache("Nila Settings", "Nila Settings")
		self.addCleanup(self.finish)

	def finish(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.db.set_single_value("Nila Settings", "raven_bot", "")
		frappe.clear_document_cache("Nila Settings", "Nila Settings")
		frappe.db.commit()

	def send(self, channel, text="<p>show my to-dos</p>", as_user=None):
		"""Post a message like a person would. Returns the message and the Nila jobs the hook queued."""
		frappe.set_user(as_user or self.user)
		try:
			with patch("frappe.enqueue") as queued:
				message = frappe.get_doc(
					{"doctype": "Raven Message", "channel_id": channel, "text": text, "message_type": "Text"}
				).insert()
		finally:
			frappe.set_user("Administrator")
		jobs = [c for c in queued.call_args_list if c.args[:1] == (JOB,)]
		return message, jobs

	def bot_messages(self, channel=None):
		filters = {"is_bot_message": 1, "bot": self.bot.raven_user}
		if channel:
			filters["channel_id"] = channel
		return frappe.get_all(
			"Raven Message",
			filters=filters,
			fields=["name", "channel_id", "text", "message_type", "bot"],
			order_by="creation asc",
		)

	def test_raven_gave_the_bot_a_user_and_the_dm_lookup_the_adapter_relies_on(self):
		self.assertTrue(self.bot.raven_user)
		self.assertFalse(self.bot.get_dm_channel_id(self.user))  # no conversation yet
		channel = self.bot.create_direct_message_channel(self.user)
		self.assertEqual(self.bot.get_dm_channel_id(self.user), channel)
		self.assertFalse(self.bot.get("is_ai_bot"))  # a plain bot: Raven's own AI handler stays out of it

	def test_a_real_dm_to_the_bot_queues_one_job_and_the_reply_lands_in_the_same_dm(self):
		channel = self.bot.create_direct_message_channel(self.user)
		frappe.get_doc(
			{
				"doctype": "ToDo",
				"description": "Call Harbor Foods",
				"allocated_to": self.user,
				"status": "Open",
			}
		).insert(ignore_permissions=True)
		message, jobs = self.send(channel)
		self.assertEqual(len(jobs), 1)
		self.assertEqual(jobs[0].kwargs["message"], message.name)
		self.assertEqual(self.bot_messages(), [])  # nothing is posted until the job runs
		frappe.set_user(self.user)  # a queued job runs as the person who queued it
		try:
			raven.handle(message.name)
		finally:
			frappe.set_user("Administrator")
		replies = self.bot_messages(channel)
		self.assertEqual(len(replies), 1, "exactly one reply, from Nila and from nobody else")
		self.assertEqual((replies[0].message_type, replies[0].bot), ("Text", self.bot.raven_user))
		self.assertIn("Call Harbor Foods", replies[0].text)
		self.assertEqual(len(self.bot_messages()), 1)  # and nothing anywhere else

	def test_a_dm_between_two_people_is_ignored(self):
		a, b = raven_user(self.user), raven_user(self.peer)
		first, second = (a, b) if a > b else (b, a)
		frappe.set_user(self.user)
		try:
			channel = frappe.get_doc(
				{"doctype": "Raven Channel", "channel_name": f"{first} _ {second}", "is_direct_message": 1}
			).insert()
		finally:
			frappe.set_user("Administrator")
		_message, jobs = self.send(channel.name)
		self.assertEqual(jobs, [])
		self.assertEqual(self.bot_messages(), [])

	def test_the_bots_own_messages_never_start_a_job(self):
		channel = self.bot.create_direct_message_channel(self.user)
		with patch("frappe.enqueue") as queued:
			self.bot.send_message(channel, text="<p>hello</p>")
		self.assertEqual([c for c in queued.call_args_list if c.args[:1] == (JOB,)], [])

	def test_raven_accepts_a_document_card_for_a_nila_proposal(self):
		channel = self.bot.create_direct_message_channel(self.user)
		proposal = frappe.get_doc(
			{
				"doctype": "Nila Proposal",
				"asked_by": self.user,
				"status": "Pending",
				"tool": "draft_quotation",
				"target_doctype": "Quotation",
				"operation": "Create",
				"summary": "Quotation for X",
				"payload": {"doctype": "Quotation"},
				"payload_hash": digest({"doctype": "Quotation"}),
			}
		)
		proposal.flags.ignore_links = True  # Quotation only exists with ERPNext
		proposal.insert(ignore_permissions=True)
		self.bot.send_message(
			channel, text="<p>Staged.</p>", link_doctype="Nila Proposal", link_document=proposal.name
		)
		saved = frappe.get_all(
			"Raven Message",
			filters={"channel_id": channel, "link_document": proposal.name},
			fields=["link_doctype", "is_bot_message"],
		)
		self.assertEqual([(m.link_doctype, m.is_bot_message) for m in saved], [("Nila Proposal", 1)])

	def test_the_adapter_steps_aside_when_the_bot_is_in_ravens_ai_mode(self):
		channel = self.bot.create_direct_message_channel(self.user)
		frappe.db.set_value(
			"Raven Bot", self.bot.name, "is_ai_bot", 1
		)  # flipped in the table: creating a real AI bot calls OpenAI
		message, jobs = self.send(channel)
		self.assertEqual(jobs, [])
		frappe.set_user(self.user)
		try:
			raven.handle(message.name)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(self.bot_messages(), [])
