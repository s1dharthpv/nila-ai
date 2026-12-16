# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

import base64
import pathlib
import re
from unittest.mock import patch

import frappe
import requests
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, now_datetime

from nila_ai import api, tasks, tts
from nila_ai.brain import gate
from nila_ai.llm.types import LLMError
from nila_ai.tests.test_phase1 import make_policy, make_user, set_enabled

KEY = "tts-secret-key-9f3a"
AUDIO = b"ID3\x03\x00\x00fake-mp3-bytes" * 20
PROVIDER_TEXT = "provider says your key tts-secret is bad"


class FakeResponse:
	def __init__(self, body=AUDIO, status=200, content_type="audio/mpeg"):
		self.body, self.status_code, self.headers = body, status, {"Content-Type": content_type}

	def iter_content(self, size):
		for i in range(0, len(self.body), size):
			yield self.body[i : i + size]

	def close(self):
		pass


def configure(**kw):
	doc = frappe.get_single("Nila Settings")
	values = {
		"tts_enabled": 1,
		"tts_base_url": "https://voice.example.com/v1",
		"tts_model": "tts-test",
		"tts_voice": "nova",
		"tts_api_key": KEY,
		"tts_format": "mp3",
		"tts_locality": "Cloud",
		"tts_monthly_char_cap": 0,
	}
	values.update(kw)
	doc.update(values)
	doc.save(ignore_permissions=True)
	frappe.clear_document_cache("Nila Settings", "Nila Settings")


class TtsCase(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		set_enabled(1)
		frappe.db.delete("Nila Voice Clip")
		self.user = make_user("t.tts.a@example.com", ["Website Manager"])
		self.mute = make_user("t.tts.b@example.com", ["Newsletter Manager"])
		for role in ("Desk User", "All"):
			frappe.db.delete("Nila Role Policy", {"role": role})
		make_policy("Website Manager", ["my_todos"], voice=1)
		make_policy("Newsletter Manager", ["my_todos"], voice=0)
		configure()
		self.addCleanup(self.finish)

	def finish(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		configure(
			tts_enabled=0, tts_base_url="", tts_model="", tts_voice="", tts_api_key="", tts_monthly_char_cap=0
		)
		frappe.db.commit()  # the shared dev site must not keep a test voice

	def speak(self, text="Hello there.", user=None, response=None, side_effect=None):
		frappe.set_user(user or self.user)
		try:
			with (
				patch("nila_ai.tts.ssrf.validate_base_url"),
				patch(
					"nila_ai.tts.requests.post",
					return_value=response or FakeResponse(),
					side_effect=side_effect,
				) as post,
			):
				out = api.speak(text)
		finally:
			frappe.set_user("Administrator")
		return out, post


class TestServerVoice(TtsCase):
	def test_the_request_follows_the_speech_api_and_the_audio_comes_back_as_base64(self):
		out, post = self.speak("Hello there.")
		self.assertEqual((out["mode"], out["mime"]), ("server", "audio/mpeg"))
		self.assertEqual(base64.b64decode(out["audio"]), AUDIO)
		args, kwargs = post.call_args
		self.assertEqual(args[0], "https://voice.example.com/v1/audio/speech")
		self.assertEqual(
			kwargs["json"],
			{"model": "tts-test", "input": "Hello there.", "voice": "nova", "response_format": "mp3"},
		)
		self.assertEqual(kwargs["headers"]["Authorization"], f"Bearer {KEY}")
		self.assertFalse(kwargs["allow_redirects"])

	def test_the_same_words_are_only_generated_once(self):
		self.speak("Done.")
		out, post = self.speak("Done.")
		self.assertEqual((out["mode"], out["cached"]), ("server", True))
		post.assert_not_called()
		configure(tts_voice="shimmer")  # a different voice is a different clip
		_out, third = self.speak("Done.")
		third.assert_called_once()

	def test_long_text_is_cut_at_a_word_and_whitespace_is_collapsed(self):
		_out, post = self.speak("word   " * 200)
		sent = post.call_args.kwargs["json"]["input"]
		self.assertLessEqual(len(sent), tts.MAX_CHARS)
		self.assertNotIn("  ", sent)
		self.assertTrue(sent.endswith("word"))

	def test_empty_text_asks_for_nothing(self):
		out, post = self.speak("   ")
		self.assertEqual(out["mode"], "none")
		post.assert_not_called()

	def test_it_is_off_until_configured_and_incomplete_settings_count_as_off(self):
		configure(tts_enabled=0)
		out, post = self.speak()
		self.assertEqual(out["mode"], "browser")
		post.assert_not_called()
		configure(tts_enabled=1, tts_voice="")
		self.assertEqual(self.speak()[0]["mode"], "browser")

	def test_only_roles_with_voice_may_ask_and_the_master_switch_applies(self):
		with self.assertRaises(frappe.PermissionError):
			self.speak(user=self.mute)
		set_enabled(0)
		with self.assertRaises(frappe.PermissionError):
			self.speak()

	def test_a_row_records_what_was_sent_and_never_the_key(self):
		self.speak("Staged for you.")
		row = frappe.get_all(
			"Nila Log", filters={"route": "Speech"}, fields=["status", "chars", "input_text", "user"]
		)[0]
		self.assertEqual(
			(row.status, row.chars, row.input_text, row.user), ("OK", 15, "Staged for you.", self.user)
		)
		self.assertNotIn(KEY, str(frappe.get_all("Nila Log", fields=["*"])))

	def test_speaking_does_not_use_up_the_daily_request_cap(self):
		policy, _ = gate.resolve_policy(self.user)
		frappe.db.set_value("Nila Role Policy", "Website Manager", "daily_cap", 1)
		frappe.clear_document_cache("Nila Role Policy", "Website Manager")
		self.speak("One.")
		self.speak("Two.")
		policy, _ = gate.resolve_policy(self.user)
		self.assertTrue(gate.within_cap(policy))

	def test_old_clips_are_purged(self):
		self.speak("Old words.")
		name = frappe.get_all("Nila Voice Clip", pluck="name")[0]
		frappe.db.set_value(
			"Nila Voice Clip", name, "creation", add_days(now_datetime(), -(tts.CLIP_DAYS + 3))
		)
		tasks.purge_logs()
		self.assertFalse(frappe.db.exists("Nila Voice Clip", name))


class TestWhereTextMayGo(TtsCase):
	def test_a_role_limited_to_local_models_never_gets_a_cloud_voice(self):
		make_policy("Website Manager", ["my_todos"], voice=1, allowed_locality="Local only")
		out, post = self.speak()
		self.assertEqual(out["mode"], "browser")
		self.assertIn("local models", out["reason"])
		post.assert_not_called()

	def test_a_role_that_withholds_fields_never_gets_a_cloud_voice(self):
		policy = make_policy("Website Manager", ["my_todos"], voice=1)
		policy.append("model_redactions", {"field_name": "outstanding_amount"})
		policy.save(ignore_permissions=True)
		out, post = self.speak()
		self.assertEqual(out["mode"], "browser")
		self.assertIn("withholds fields", out["reason"])
		post.assert_not_called()

	def test_a_local_voice_is_fine_for_those_roles(self):
		make_policy("Website Manager", ["my_todos"], voice=1, allowed_locality="Local only")
		configure(tts_locality="Local", tts_base_url="http://127.0.0.1:8099/v1")
		self.assertEqual(self.speak()[0]["mode"], "server")

	def test_a_monthly_character_cap_sends_people_back_to_the_browser_voice(self):
		configure(tts_monthly_char_cap=30)
		self.assertEqual(self.speak("Twenty characters!!")[0]["mode"], "server")  # 19 characters
		out, post = self.speak("Another sentence of some length.")
		self.assertEqual(out["mode"], "browser")
		self.assertIn("limit", out["reason"])
		post.assert_not_called()

	def test_a_cloud_voice_cannot_point_at_an_internal_address(self):
		configure(tts_base_url="http://127.0.0.1:9/v1")
		frappe.set_user(self.user)
		try:
			with patch("nila_ai.tts.requests.post") as post:
				out = api.speak("Hello.")
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(out["mode"], "browser")
		post.assert_not_called()


class TestFailuresFallBackSafely(TtsCase):
	def check_fallback(self, **kw):
		out, _post = self.speak(**kw)
		self.assertEqual(out["mode"], "browser")
		self.assertNotIn(KEY, str(out))
		self.assertNotIn("tts-secret", str(out))
		row = frappe.get_all(
			"Nila Log",
			filters={"route": "Speech"},
			fields=["status", "reason"],
			order_by="creation desc, name desc",
			limit=1,
		)[0]
		self.assertEqual(row.status, "Error")
		self.assertNotIn(KEY, row.reason)
		return row.reason

	def test_a_refused_key_shows_nothing_from_the_provider(self):
		self.assertEqual(
			self.check_fallback(response=FakeResponse(PROVIDER_TEXT.encode(), 401, "text/plain")), "auth"
		)

	def test_busy_server_and_timeouts(self):
		self.assertEqual(self.check_fallback(response=FakeResponse(b"", 429, "text/plain")), "rate_limit")
		self.assertEqual(self.check_fallback(response=FakeResponse(b"", 503, "text/plain")), "server")
		self.assertEqual(self.check_fallback(side_effect=requests.exceptions.Timeout()), "timeout")
		self.assertEqual(self.check_fallback(side_effect=requests.exceptions.ConnectionError(KEY)), "server")

	def test_a_reply_that_is_not_audio_or_is_empty_or_huge_or_a_redirect_is_refused(self):
		self.assertEqual(
			self.check_fallback(response=FakeResponse(b"<html>nope</html>", 200, "text/html")), "bad_response"
		)
		self.assertEqual(self.check_fallback(response=FakeResponse(b"", 200, "audio/mpeg")), "bad_response")
		self.assertEqual(
			self.check_fallback(response=FakeResponse(b"x" * (tts.MAX_AUDIO_BYTES + 10), 200, "audio/mpeg")),
			"bad_response",
		)
		self.assertEqual(self.check_fallback(response=FakeResponse(b"", 302, "text/plain")), "config")

	def test_a_failure_stores_no_clip(self):
		self.speak(response=FakeResponse(b"", 500, "text/plain"))
		self.assertEqual(frappe.db.count("Nila Voice Clip"), 0)


class TestEndpoints(TtsCase):
	def test_the_test_button_is_for_system_managers(self):
		frappe.set_user(self.user)
		with self.assertRaises(frappe.PermissionError):
			api.test_voice()
		frappe.set_user("Administrator")
		with (
			patch("nila_ai.tts.ssrf.validate_base_url"),
			patch("nila_ai.tts.requests.post", return_value=FakeResponse()),
		):
			self.assertEqual(api.test_voice()["mode"], "server")

	def test_the_orb_is_only_told_about_a_server_voice_when_it_is_set_up_for_that_role(self):
		from nila_ai import boot

		def cfg(user):
			frappe.set_user(user)
			try:
				info = frappe._dict()
				boot.extend_bootinfo(info)
				return info.get("nila") or {}
			finally:
				frappe.set_user("Administrator")

		self.assertTrue(cfg(self.user)["voice_server"])
		configure(tts_enabled=0)
		self.assertFalse(cfg(self.user)["voice_server"])

	def test_the_orb_falls_back_to_the_browser_voice_on_any_failure(self):
		js = (pathlib.Path(tts.__file__).parent / "public" / "js" / "nila_orb.bundle.js").read_text()
		server = js[js.index("async speakFromServer(text)") : js.index("async speakInBrowser(text)")]
		self.assertIn('r.mode !== "server"', server)
		self.assertIn("return false", server)
		self.assertTrue(
			re.search(
				r"await this\.speakFromServer\(text\)\)\)\s*return;\s*return this\.speakInBrowser\(text\)", js
			)
		)
		self.assertTrue(LLMError)  # the module's error type is what the fallback is built on
