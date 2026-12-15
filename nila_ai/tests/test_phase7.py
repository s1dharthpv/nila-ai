# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

import unittest
from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import now_datetime

from nila_ai import api, boot, proposals, voice
from nila_ai.llm.types import ToolCall
from nila_ai.tests.test_llm import make_provider, result
from nila_ai.tests.test_phase1 import HAS_ERPNEXT, ask_as, make_policy, make_user, set_enabled

DEMO = HAS_ERPNEXT and frappe.db.exists("Customer", "Harbor Foods") and frappe.db.exists("Item", "Part D")
ROLE = "Sales Manager"
SPOKEN = "draft a quotation for Harbor Foods 3 Part D"


def say(user, text, voice_flag=1):
	frappe.set_user(user)
	try:
		return api.ask(text, voice=voice_flag)
	finally:
		frappe.set_user("Administrator")


def as_user(user, fn, *args):
	frappe.set_user(user)
	try:
		return fn(*args)
	finally:
		frappe.set_user("Administrator")


class TestVoice(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not DEMO:
			raise unittest.SkipTest("needs the demo data (nila_ai.tests.seed)")

	def setUp(self):
		frappe.set_user("Administrator")
		set_enabled(1)
		frappe.db.set_single_value("Nila Settings", "drafts_enabled", 1)
		frappe.clear_document_cache("Nila Settings", "Nila Settings")
		self.user = make_user("t.p7.a@example.com", [ROLE, "Sales User"])
		self.other = make_user("t.p7.b@example.com", [ROLE, "Sales User"])
		for role in ("Desk User", "All"):
			frappe.db.delete("Nila Role Policy", {"role": role})
		make_policy(ROLE, ["my_todos", "draft_quotation"], mode="Draft", voice=1)
		self.addCleanup(self.finish)

	def finish(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.db.set_single_value("Nila Settings", "drafts_enabled", 1)
		frappe.clear_document_cache("Nila Settings", "Nila Settings")
		frappe.db.commit()  # see test_phase5: a reset of shared settings has to survive a mid-test commit

	def quotations(self):
		return frappe.db.count("Quotation")

	# --- who may speak ------------------------------------------------------
	def test_voice_is_refused_for_a_role_without_it(self):
		make_policy(ROLE, ["my_todos", "draft_quotation"], mode="Draft", voice=0)
		reply = say(self.user, "show my to-dos")
		self.assertEqual(reply["status"], "Refused")
		self.assertIn("Voice is not switched on", reply["text"])
		self.assertEqual(say(self.user, "show my to-dos", voice_flag=0)["status"], "OK")  # typing still works

	def test_boot_reports_voice_only_for_roles_that_have_it(self):
		def cfg(user):
			frappe.set_user(user)
			try:
				info = frappe._dict()
				boot.extend_bootinfo(info)
				return info.nila
			finally:
				frappe.set_user("Administrator")

		self.assertTrue(cfg(self.user)["voice"])
		self.assertEqual(cfg(self.user)["voice_language"], "en-IN")
		make_policy(ROLE, ["my_todos"], voice=0)
		self.assertFalse(cfg(self.user)["voice"])

	def test_destructive_words_are_refused_by_voice_too(self):
		self.assertEqual(say(self.user, "delete every invoice")["status"], "Refused")

	# --- the read-back ------------------------------------------------------
	def test_a_typed_draft_is_staged_directly_as_before(self):
		reply = say(self.user, SPOKEN, voice_flag=0)
		self.assertTrue(reply.get("proposal"))

	def test_a_spoken_draft_stages_nothing_and_is_read_back_with_names_and_amounts(self):
		before, proposals_before = self.quotations(), frappe.db.count("Nila Proposal")
		reply = say(self.user, SPOKEN)
		self.assertEqual(reply["status"], "Confirm")
		self.assertFalse(reply.get("proposal"))
		self.assertEqual(frappe.db.count("Nila Proposal"), proposals_before)
		self.assertEqual(self.quotations(), before)
		spoken = reply["confirmation"]["text"]
		for needle in ("Harbor Foods", "3", "Part D", "90.00", "270.00", "confirm", "cancel"):
			self.assertIn(needle, spoken)
		self.assertEqual(
			frappe.db.get_value("Nila Voice Confirmation", reply["confirmation"]["name"], "status"), "Waiting"
		)

	def test_confirming_stages_the_draft_but_never_applies_it(self):
		name = say(self.user, SPOKEN)["confirmation"]["name"]
		before = self.quotations()
		out = as_user(self.user, api.confirm_voice, name)
		self.assertEqual(frappe.db.get_value("Nila Proposal", out["proposal"], "status"), "Pending")
		self.assertEqual(self.quotations(), before)  # nothing was created: that still takes a separate Apply
		self.assertEqual(frappe.db.get_value("Nila Voice Confirmation", name, "status"), "Confirmed")
		with self.assertRaises(Exception):
			as_user(self.user, api.confirm_voice, name)  # a confirmation works once

	def test_cancelling_stages_nothing(self):
		name = say(self.user, SPOKEN)["confirmation"]["name"]
		before = frappe.db.count("Nila Proposal")
		self.assertEqual(as_user(self.user, api.cancel_voice, name)["status"], "Cancelled")
		with self.assertRaises(Exception):
			as_user(self.user, api.confirm_voice, name)
		self.assertEqual(frappe.db.count("Nila Proposal"), before)

	def test_an_old_confirmation_expires(self):
		name = say(self.user, SPOKEN)["confirmation"]["name"]
		frappe.db.set_value(
			"Nila Voice Confirmation", name, "expires_on", now_datetime() - timedelta(seconds=5)
		)
		with self.assertRaises(Exception) as cm:
			as_user(self.user, api.confirm_voice, name)
		self.assertIn("expired", str(cm.exception))
		self.assertEqual(frappe.db.get_value("Nila Voice Confirmation", name, "status"), "Expired")

	def test_somebody_else_cannot_confirm_or_cancel_it(self):
		name = say(self.user, SPOKEN)["confirmation"]["name"]
		for fn in (api.confirm_voice, api.cancel_voice):
			with self.assertRaises(Exception) as cm:
				as_user(self.other, fn, name)
			self.assertIn("not found", str(cm.exception))
		self.assertEqual(frappe.db.get_value("Nila Voice Confirmation", name, "status"), "Waiting")

	def test_confirming_rechecks_the_gate_so_a_kill_switch_still_wins(self):
		name = say(self.user, SPOKEN)["confirmation"]["name"]
		frappe.db.set_single_value("Nila Settings", "drafts_enabled", 0)
		frappe.clear_document_cache("Nila Settings", "Nila Settings")
		before = frappe.db.count("Nila Proposal")
		with self.assertRaises(frappe.PermissionError):
			as_user(self.user, api.confirm_voice, name)
		self.assertEqual(frappe.db.count("Nila Proposal"), before)

	def test_a_changed_payload_is_not_staged(self):
		name = say(self.user, SPOKEN)["confirmation"]["name"]
		payload = frappe.parse_json(frappe.db.get_value("Nila Voice Confirmation", name, "payload"))
		payload["items"][0]["qty"] = 300
		frappe.db.set_value("Nila Voice Confirmation", name, "payload", frappe.as_json(payload))
		with self.assertRaises(frappe.ValidationError):
			as_user(self.user, api.confirm_voice, name)

	def test_the_model_route_is_read_back_too(self):
		make_provider("P1", priority=1)
		frappe.db.set_single_value("Nila Settings", "llm_enabled", 1)
		frappe.clear_document_cache("Nila Settings", "Nila Settings")
		args = {"customer": "Harbor Foods", "item": "Part D", "qty": 2}

		def model(request, locality="Any", preferred=""):
			if request.messages[-1].role == "user":
				return result(calls=[ToolCall("c0", "draft_quotation", args)])
			return result("I have asked you to confirm.")

		before = frappe.db.count("Nila Proposal")
		with patch("nila_ai.llm.chain.run", side_effect=model):
			reply = say(self.user, "put together an offer for the Harbor people, two Part D")
		self.assertEqual(reply["status"], "Confirm")
		self.assertIn("Harbor Foods", reply["confirmation"]["text"])
		self.assertEqual(frappe.db.count("Nila Proposal"), before)
		self.assertTrue(any(s.get("pending_confirmation") for s in reply["receipt"]["steps"]))

	# --- transcripts, audio, housekeeping -----------------------------------
	def test_the_transcript_is_logged_as_spoken_and_typing_is_not(self):
		say(self.user, "show my to-dos")
		say(self.user, "show my to-dos", voice_flag=0)
		rows = frappe.get_all(
			"Nila Log",
			filters={"user": self.user},
			fields=["via_voice", "input_text"],
			order_by="creation asc",
		)
		self.assertEqual([r.via_voice for r in rows], [1, 0])
		self.assertEqual(rows[0].input_text, "show my to-dos")

	def test_no_audio_field_exists_anywhere_on_the_server_side(self):
		for doctype in ("Nila Log", "Nila Voice Confirmation"):
			names = [f.fieldname for f in frappe.get_meta(doctype).fields]
			self.assertFalse([n for n in names if "audio" in n or "recording" in n], doctype)

	def test_the_daily_job_expires_waiting_confirmations(self):
		name = say(self.user, SPOKEN)["confirmation"]["name"]
		frappe.db.set_value(
			"Nila Voice Confirmation", name, "expires_on", now_datetime() - timedelta(minutes=5)
		)
		voice.expire_old()
		self.assertEqual(frappe.db.get_value("Nila Voice Confirmation", name, "status"), "Expired")

	def test_readback_text_for_a_mapped_draft_has_no_invented_total(self):
		text = voice.readback_text(
			{"mapper": "sales_order_to_invoice", "source_name": "SO-1"}, "Draft Sales Invoice from SO-1"
		)
		self.assertNotIn("Total", text)
		self.assertTrue(text.startswith("Draft Sales Invoice from SO-1."))
		self.assertTrue(issubclass(proposals.ReadBackNeeded, Exception))

	def test_the_log_purge_removes_old_confirmations(self):
		name = say(self.user, SPOKEN)["confirmation"]["name"]
		frappe.db.set_value("Nila Voice Confirmation", name, "creation", now_datetime() - timedelta(days=400))
		from nila_ai import tasks

		tasks.purge_logs()
		self.assertFalse(frappe.db.exists("Nila Voice Confirmation", name))

	def test_the_orb_keeps_the_voice_confirmation_apart_from_the_proposals_list(self):
		"""Regression: both once shared one field, so every spoken command failed after the findings loaded."""
		import pathlib
		import re

		js = (pathlib.Path(voice.__file__).parent / "public" / "js" / "nila_orb.bundle.js").read_text()
		heard = js[js.index("heard(text) {") : js.index("pickVoice()")]
		self.assertIn("this.awaiting", heard)
		self.assertNotIn("this.pending", heard)
		self.assertTrue(
			re.search(r"this\.pending\s*=\s*pr\.message", js)
		)  # the findings list keeps its own field
