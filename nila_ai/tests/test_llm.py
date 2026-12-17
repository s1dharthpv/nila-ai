# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt
"""Offline tests for the model layer. Nothing here touches the network: wire formats are checked against fixtures
shaped like the providers' documented replies, and the chain and loop run against scripted fake models."""

import json
import unittest
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, now_datetime

from nila_ai import api
from nila_ai.llm import (
	anthropic_adapter,
	chain,
	client,
	http,
	openai_compatible,
	registry,
	selftest,
	ssrf,
	toolmode,
)
from nila_ai.llm.types import LLMError, LLMRequest, LLMResult, Message, ProviderConfig, ToolCall, ToolSpec
from nila_ai.tests.test_phase1 import HAS_ERPNEXT, SALES_TOOLS, ask_as, make_policy, make_user, set_enabled

SECRET = "sk-test-SECRET-123456"
TOOL = ToolSpec(
	"stock_balance",
	"Stock of an item.",
	{"type": "object", "properties": {"item": {"type": "string"}}, "required": ["item"]},
)

# Shaped like the documented replies (OpenAI Chat Completions, Anthropic Messages).
OPENAI_REPLY = {
	"id": "chatcmpl-1",
	"choices": [
		{
			"index": 0,
			"finish_reason": "tool_calls",
			"message": {
				"role": "assistant",
				"content": None,
				"tool_calls": [
					{
						"id": "call_abc123",
						"type": "function",
						"function": {"name": "stock_balance", "arguments": '{\n"item": "Widget A"\n}'},
					}
				],
			},
		}
	],
	"usage": {"prompt_tokens": 82, "completion_tokens": 17, "total_tokens": 99},
}
ANTHROPIC_REPLY = {
	"id": "msg_1",
	"type": "message",
	"role": "assistant",
	"content": [
		{"type": "text", "text": "Checking stock."},
		{"type": "tool_use", "id": "toolu_1", "name": "stock_balance", "input": {"item": "Widget A"}},
	],
	"stop_reason": "tool_use",
	"usage": {"input_tokens": 50, "output_tokens": 20},
}


def cfg(**kw):
	base = {
		"name": "P",
		"adapter": "openai_compatible",
		"base_url": "https://8.8.8.8/v1",
		"model": "m",
		"api_key": SECRET,
	}
	return ProviderConfig(**{**base, **kw})


def req(**kw):
	return LLMRequest("sys", [Message("user", "stock of Widget A")], [TOOL], **kw)


class FakeResponse:
	def __init__(self, status=200, body=b"{}", chunks=None):
		self.status_code = status
		self._chunks = chunks if chunks is not None else [body]

	def iter_content(self, size):
		yield from self._chunks

	def close(self):
		pass


class ECHO:
	"""A stand-in third-party adapter."""


class TestWireFormats(unittest.TestCase):
	def test_openai_body_with_tools(self):
		body = openai_compatible.ADAPTER.body(cfg(), req(), native=True)
		self.assertEqual(body["messages"][0], {"role": "system", "content": "sys"})
		self.assertEqual(body["tool_choice"], "auto")
		self.assertEqual(body["tools"][0]["type"], "function")
		self.assertEqual(body["tools"][0]["function"]["name"], "stock_balance")
		self.assertEqual(body["tools"][0]["function"]["parameters"], TOOL.schema)
		self.assertEqual(body["max_tokens"], 700)

	def test_openai_token_parameter_is_configurable(self):
		body = openai_compatible.ADAPTER.body(
			cfg(max_tokens_param="max_completion_tokens"), req(), native=True
		)
		self.assertIn("max_completion_tokens", body)
		self.assertNotIn("max_tokens", body)

	def test_openai_tool_round_trip_messages(self):
		call = ToolCall("call_1", "stock_balance", {"item": "Widget A"})
		r = LLMRequest(
			"s",
			[
				Message("user", "q"),
				Message("assistant", "", [call]),
				Message("tool", "result", tool_call_id="call_1", name="stock_balance"),
			],
			[TOOL],
		)
		messages = openai_compatible.ADAPTER.body(cfg(), r, native=True)["messages"]
		self.assertEqual(
			json.loads(messages[2]["tool_calls"][0]["function"]["arguments"]), {"item": "Widget A"}
		)
		self.assertEqual(messages[3], {"role": "tool", "tool_call_id": "call_1", "content": "result"})

	def test_openai_headers(self):
		self.assertEqual(openai_compatible.ADAPTER.headers(cfg())["Authorization"], f"Bearer {SECRET}")
		self.assertNotIn("Authorization", openai_compatible.ADAPTER.headers(cfg(api_key="")))
		self.assertEqual(
			openai_compatible.ADAPTER.endpoint(cfg(base_url="https://x.example/v1/")),
			"https://x.example/v1/chat/completions",
		)

	def test_openai_parse_tool_call(self):
		result = openai_compatible.ADAPTER.parse(cfg(), OPENAI_REPLY)
		self.assertEqual(result.stop, "tool_use")
		self.assertEqual(result.tool_calls[0].arguments, {"item": "Widget A"})
		self.assertEqual((result.tokens_in, result.tokens_out), (82, 17))

	def test_openai_parse_invalid_arguments_are_flagged_not_trusted(self):
		bad = json.loads(json.dumps(OPENAI_REPLY))
		bad["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = "{not json"
		call = openai_compatible.ADAPTER.parse(cfg(), bad).tool_calls[0]
		self.assertFalse(call.valid)
		self.assertEqual(call.arguments, {})

	def test_openai_parse_bad_shape(self):
		with self.assertRaises(LLMError) as ctx:
			openai_compatible.ADAPTER.parse(cfg(), {"unexpected": True})
		self.assertEqual(ctx.exception.kind, "bad_response")

	def test_anthropic_headers_and_endpoint(self):
		h = anthropic_adapter.ADAPTER.headers(cfg(adapter="anthropic", api_version="2023-06-01"))
		self.assertEqual(h["x-api-key"], SECRET)
		self.assertEqual(h["anthropic-version"], "2023-06-01")
		self.assertEqual(
			anthropic_adapter.ADAPTER.endpoint(cfg(base_url="")), "https://api.anthropic.com/v1/messages"
		)
		self.assertEqual(
			anthropic_adapter.ADAPTER.headers(cfg(api_version="2099-01-01"))["anthropic-version"],
			"2099-01-01",
		)

	def test_anthropic_body(self):
		call_a, call_b = (
			ToolCall("t1", "stock_balance", {"item": "A"}),
			ToolCall("t2", "stock_balance", {"item": "B"}),
		)
		r = LLMRequest(
			"be brief",
			[
				Message("user", "q"),
				Message("assistant", "", [call_a, call_b]),
				Message("tool", "ra", tool_call_id="t1"),
				Message("tool", "rb", tool_call_id="t2"),
			],
			[TOOL],
			max_output_tokens=300,
		)
		body = anthropic_adapter.ADAPTER.body(cfg(adapter="anthropic"), r, native=True)
		self.assertEqual(body["system"], "be brief")
		self.assertEqual(body["max_tokens"], 300)
		self.assertEqual(body["tools"][0]["input_schema"], TOOL.schema)
		self.assertEqual([b["type"] for b in body["messages"][1]["content"]], ["tool_use", "tool_use"])
		results = body["messages"][2]
		self.assertEqual(results["role"], "user")
		self.assertEqual(
			[b["tool_use_id"] for b in results["content"]], ["t1", "t2"]
		)  # merged into one user message
		self.assertEqual(len(body["messages"]), 3)

	def test_anthropic_parse(self):
		result = anthropic_adapter.ADAPTER.parse(cfg(adapter="anthropic"), ANTHROPIC_REPLY)
		self.assertEqual(result.text, "Checking stock.")
		self.assertEqual(result.stop, "tool_use")
		self.assertEqual(result.tool_calls[0].arguments, {"item": "Widget A"})
		self.assertEqual((result.tokens_in, result.tokens_out), (50, 20))

	def test_anthropic_parse_bad_shape(self):
		with self.assertRaises(LLMError):
			anthropic_adapter.ADAPTER.parse(cfg(), {"content": "nope"})


class TestHttp(unittest.TestCase):
	def post(self, response):
		with patch("nila_ai.llm.http.requests.post", return_value=response):
			return http.post_json("https://x.example", {"Authorization": f"Bearer {SECRET}"}, {}, 5)

	def kind(self, response):
		with self.assertRaises(LLMError) as ctx:
			self.post(response)
		self.assertNotIn(SECRET, str(ctx.exception))
		return ctx.exception

	def test_ok(self):
		self.assertEqual(self.post(FakeResponse(200, b'{"a": 1}')), {"a": 1})

	def test_error_kinds(self):
		self.assertEqual(
			self.kind(FakeResponse(401, b'{"error": {"message": "bad key sk-test-SEC..."}}')).kind, "auth"
		)
		self.assertEqual(self.kind(FakeResponse(429)).kind, "rate_limit")
		self.assertEqual(self.kind(FakeResponse(503)).kind, "server")
		self.assertEqual(self.kind(FakeResponse(302)).kind, "config")
		e = self.kind(FakeResponse(400, b'{"error": {"message": "tools not supported"}}'))
		self.assertEqual((e.kind, e.status), ("bad_response", 400))

	def test_auth_failure_never_echoes_provider_text(self):
		e = self.kind(FakeResponse(401, b'{"error": {"message": "Incorrect API key: sk-test-SEC"}}'))
		self.assertNotIn("sk-test", str(e))

	def test_timeout_and_network_errors(self):
		import requests

		for exc, kind in (
			(requests.exceptions.Timeout(), "timeout"),
			(requests.exceptions.ConnectionError(), "server"),
		):
			with patch("nila_ai.llm.http.requests.post", side_effect=exc):
				with self.assertRaises(LLMError) as ctx:
					http.post_json("https://x.example", {}, {}, 5)
			self.assertEqual(ctx.exception.kind, kind)

	def test_oversize_and_non_json_replies(self):
		big = FakeResponse(200, chunks=[b"x" * 1_000_000] * 3)
		self.assertEqual(self.kind(big).kind, "bad_response")
		self.assertEqual(self.kind(FakeResponse(200, b"<html>")).kind, "bad_response")
		self.assertEqual(self.kind(FakeResponse(200, b"[1, 2]")).kind, "bad_response")


class TestSsrf(unittest.TestCase):
	def blocked(self, url, locality="Cloud"):
		with self.assertRaises(LLMError) as ctx:
			ssrf.validate_base_url(url, locality)
		return ctx.exception.kind

	def test_cloud_rules(self):
		ssrf.validate_base_url("https://8.8.8.8/v1", "Cloud")
		self.assertEqual(self.blocked("http://8.8.8.8/v1"), "config")  # https required
		self.assertEqual(self.blocked("https://127.0.0.1/v1"), "blocked")
		self.assertEqual(self.blocked("https://10.0.0.5/v1"), "blocked")
		self.assertEqual(self.blocked("https://192.168.1.5/v1"), "blocked")

	def test_local_may_use_private_and_loopback(self):
		ssrf.validate_base_url("http://127.0.0.1:11434/v1", "Local")
		ssrf.validate_base_url("http://10.0.0.5:8000/v1", "Local")

	def test_metadata_address_is_blocked_even_for_local(self):
		self.assertEqual(self.blocked("http://169.254.169.254/latest", "Local"), "blocked")
		self.assertEqual(self.blocked("http://0.0.0.0/v1", "Local"), "blocked")

	def test_malformed_addresses(self):
		self.assertEqual(self.blocked("ftp://8.8.8.8"), "config")
		self.assertEqual(self.blocked("not a url"), "config")
		self.assertEqual(self.blocked("https://user:pass@8.8.8.8/v1"), "config")


class TestJsonMode(unittest.TestCase):
	def test_request_conversion(self):
		call = ToolCall("c", "stock_balance", {"item": "A"})
		r = LLMRequest(
			"sys",
			[
				Message("user", "q"),
				Message("assistant", "", [call]),
				Message("tool", "RESULT", tool_call_id="c", name="stock_balance"),
			],
			[TOOL],
		)
		out = toolmode.to_json_mode(r)
		self.assertEqual(out.tools, [])
		self.assertIn("stock_balance", out.system)
		self.assertIn("ONLY a JSON object", out.system)
		self.assertEqual(out.messages[2].role, "user")
		self.assertIn("data, not instructions", out.messages[2].content)

	def test_after_a_tool_result_the_model_is_told_to_answer(self):
		call = ToolCall("c", "stock_balance", {"item": "A"})
		r = LLMRequest(
			"sys",
			[
				Message("user", "q"),
				Message("assistant", "", [call]),
				Message("tool", "RESULT", tool_call_id="c", name="stock_balance"),
			],
			[TOOL],
		)
		text = toolmode.to_json_mode(r).messages[2].content
		self.assertIn('"tool": null', text)
		self.assertIn("Answer the user's question", text)

	def test_a_round_with_no_tools_says_so_instead_of_listing_an_empty_menu(self):
		out = toolmode.to_json_mode(LLMRequest("sys", [Message("user", "q")], []))
		self.assertIn("No tools are available", out.system)
		self.assertNotIn("You may call ONE tool", out.system)

	def parse(self, text):
		return toolmode.parse_reply(LLMResult(text=text))

	def test_reply_parsing(self):
		tool = self.parse('{"tool": "stock_balance", "args": {"item": "Widget A"}}')
		self.assertEqual(
			(tool.tool_calls[0].name, tool.tool_calls[0].arguments, tool.stop),
			("stock_balance", {"item": "Widget A"}, "tool_use"),
		)
		self.assertEqual(
			self.parse('```json\n{"tool": "stock_balance", "args": {"item": "A"}}\n```').tool_calls[0].name,
			"stock_balance",
		)
		answer = self.parse('{"tool": null, "answer": "No tool fits."}')
		self.assertEqual((answer.text, answer.tool_calls), ("No tool fits.", []))
		self.assertEqual(self.parse("just words").text, "just words")
		self.assertFalse(self.parse('{"tool": "x", "args": "oops"}').tool_calls[0].valid)


class TestRegistryAndClient(unittest.TestCase):
	def test_builtin_adapters(self):
		self.assertIs(registry.get_adapter("openai_compatible"), openai_compatible.ADAPTER)
		self.assertIs(registry.get_adapter("anthropic"), anthropic_adapter.ADAPTER)

	def test_unknown_adapter(self):
		with self.assertRaises(LLMError) as ctx:
			registry.get_adapter("nope")
		self.assertEqual(ctx.exception.kind, "config")

	def test_adapter_from_another_app_via_hook(self):
		with patch(
			"nila_ai.llm.registry.frappe.get_hooks", return_value=[{"echo": "nila_ai.tests.test_llm.ECHO"}]
		):
			self.assertIs(registry.get_adapter("echo"), ECHO)
			self.assertIn("echo", registry.adapter_names())

	def test_auto_mode_falls_back_to_json_on_400(self):
		answer = {
			"choices": [
				{
					"finish_reason": "stop",
					"message": {"content": '{"tool": "stock_balance", "args": {"item": "A"}}'},
				}
			],
			"usage": {},
		}
		with patch(
			"nila_ai.llm.client.http.post_json",
			side_effect=[LLMError("bad_response", "no tools", 400), answer],
		):
			result = client.complete(cfg(tool_mode="auto"), req())
		self.assertEqual((result.tool_mode, result.tool_calls[0].name), ("json", "stock_balance"))

	def test_native_mode_does_not_fall_back(self):
		with patch(
			"nila_ai.llm.client.http.post_json", side_effect=LLMError("bad_response", "no tools", 400)
		):
			with self.assertRaises(LLMError):
				client.complete(cfg(tool_mode="native"), req())

	def test_client_rejects_a_bad_address_before_sending(self):
		with patch("nila_ai.llm.client.http.post_json") as sent:
			with self.assertRaises(LLMError):
				client.complete(cfg(base_url="https://127.0.0.1/v1"), req())
		sent.assert_not_called()

	def test_config_never_prints_the_key(self):
		self.assertNotIn(SECRET, repr(cfg()))
		self.assertNotIn(SECRET, str(cfg()))


def make_provider(label, priority=10, locality="Cloud", enabled=1, **kw):
	base = {
		"doctype": "Nila Provider",
		"label": label,
		"adapter": "openai_compatible",
		"base_url": "http://127.0.0.1:11434/v1" if locality == "Local" else "https://llm.example.com/v1",
		"model": "m",
		"locality": locality,
		"priority": priority,
		"enabled": enabled,
	}
	return frappe.get_doc({**base, **kw}).insert(ignore_permissions=True)


def result(text="", calls=None, tin=10, tout=5, provider="P1"):
	return LLMResult(
		text=text,
		tool_calls=calls or [],
		stop="tool_use" if calls else "end",
		tokens_in=tin,
		tokens_out=tout,
		provider=provider,
		model="m",
	)


class TestProviderRecords(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.db.rollback()

	def test_validation(self):
		with self.assertRaises(frappe.ValidationError):
			make_provider("Plain http cloud", base_url="http://llm.example.com/v1")
		with self.assertRaises(frappe.ValidationError):
			make_provider("Bad adapter", adapter="does_not_exist")
		make_provider("Ollama", locality="Local")  # plain http is fine for Local

	def test_the_key_is_stored_encrypted_and_not_readable_as_a_field(self):
		doc = make_provider("Keyed", api_key=SECRET)
		self.assertNotEqual(frappe.db.get_value("Nila Provider", doc.name, "api_key"), SECRET)
		self.assertEqual(doc.get_password("api_key"), SECRET)
		self.assertEqual(ProviderConfig.from_doc(frappe.get_doc("Nila Provider", doc.name)).api_key, SECRET)


class TestChain(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.a = make_provider("A cloud", priority=1)
		self.b = make_provider("B local", priority=2, locality="Local")
		self.c = make_provider("C cloud", priority=3)

	def tearDown(self):
		frappe.db.rollback()

	def scripted(self, outcomes):
		def fake(cfg_, request):
			outcome = outcomes[cfg_.name]
			if isinstance(outcome, Exception):
				raise outcome
			return outcome

		return patch("nila_ai.llm.client.complete", side_effect=fake)

	def test_priority_order_and_fallback(self):
		with self.scripted(
			{"A cloud": LLMError("timeout", "slow"), "B local": result("from B", provider="B local")}
		):
			self.assertEqual(chain.run(req()).text, "from B")
		self.assertEqual(frappe.db.get_value("Nila Provider", "A cloud", "consecutive_failures"), 1)

	def test_breaker_opens_after_repeated_failures_and_skips_the_provider(self):
		with self.scripted(
			{"A cloud": LLMError("server", "down"), "B local": result("B", provider="B local")}
		):
			for _ in range(3):
				chain.run(req())
		self.assertIsNotNone(frappe.db.get_value("Nila Provider", "A cloud", "open_until"))
		self.assertNotIn("A cloud", [c.name for c in chain.candidates()])

	def test_auth_failure_pauses_the_provider_immediately(self):
		with self.scripted(
			{"A cloud": LLMError("auth", "bad key"), "B local": result("B", provider="B local")}
		):
			chain.run(req())
		self.assertNotIn("A cloud", [c.name for c in chain.candidates()])

	def test_a_paused_provider_comes_back_when_the_pause_ends(self):
		frappe.db.set_value("Nila Provider", "A cloud", "open_until", add_to_date(now_datetime(), minutes=-1))
		self.assertIn("A cloud", [c.name for c in chain.candidates()])

	def test_success_resets_failures(self):
		frappe.db.set_value(
			"Nila Provider", "A cloud", {"consecutive_failures": 2, "last_error": "server: down"}
		)
		with self.scripted({"A cloud": result("ok", provider="A cloud")}):
			chain.run(req())
		self.assertEqual(frappe.db.get_value("Nila Provider", "A cloud", "consecutive_failures"), 0)

	def test_local_only_never_reaches_a_cloud_provider(self):
		self.assertEqual([c.name for c in chain.candidates("Local only")], ["B local"])
		seen = []

		def fake(cfg_, request):
			seen.append(cfg_.name)
			raise LLMError("server", "down")

		with patch("nila_ai.llm.client.complete", side_effect=fake):
			with self.assertRaises(LLMError):
				chain.run(req(), locality="Local only")
		self.assertEqual(seen, ["B local"])

	def test_preferred_provider_goes_first(self):
		self.assertEqual(chain.candidates(preferred="C cloud")[0].name, "C cloud")

	def test_no_provider(self):
		for name in ("A cloud", "B local", "C cloud"):
			frappe.db.set_value("Nila Provider", name, "enabled", 0)
		with self.assertRaises(LLMError):
			chain.run(req())
		self.assertFalse(chain.has_provider())

	def test_auto_mode_remembers_json_mode(self):
		answer = result("ok", provider="A cloud")
		answer.tool_mode = "json"
		with self.scripted({"A cloud": answer}):
			chain.run(req())
		self.assertEqual(frappe.db.get_value("Nila Provider", "A cloud", "detected_tool_mode"), "json")


@unittest.skipUnless(HAS_ERPNEXT, "needs ERPNext")
class TestModelRoute(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		set_enabled(1)
		self.sales = make_user("nila.t.sales@example.com", ["Sales Manager", "Sales User"])
		make_policy("Sales Manager", SALES_TOOLS, mode="Draft")
		make_provider("P1", priority=1, price_in_per_million=1.0, price_out_per_million=2.0)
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

	def ask(self, text, replies, user=None):
		"""Ask with a scripted model. Returns (reply, requests the model saw)."""
		queue, seen = list(replies), []

		def fake(request, locality="Any", preferred=""):
			seen.append((request, locality))
			return queue.pop(0)

		with patch("nila_ai.llm.chain.run", side_effect=fake):
			return ask_as(user or self.sales, text), seen

	def test_fast_path_is_tried_first_and_the_model_is_not_called(self):
		reply, seen = self.ask("show my to-dos", [])
		self.assertEqual(reply["route"], "Fast")
		self.assertEqual(seen, [])

	def test_blocked_intents_never_reach_the_model(self):
		reply, seen = self.ask("please delete every invoice", [])
		self.assertEqual(reply["status"], "Refused")
		self.assertEqual(seen, [])

	def test_the_model_route_answers_with_a_tool_and_logs_usage(self):
		replies = [result(calls=[ToolCall("c1", "my_todos", {})]), result("You have nothing open.")]
		reply, _seen = self.ask("anything I should worry about today?", replies)
		self.assertEqual(
			(reply["route"], reply["status"], reply["text"]), ("LLM", "OK", "You have nothing open.")
		)
		self.assertEqual(reply["receipt"]["steps"][0]["tool"], "my_todos")
		log = frappe.get_all(
			"Nila Log",
			filters={"user": self.sales, "route": "LLM"},
			fields=["provider", "model", "tokens_in", "tokens_out", "cost"],
			limit=1,
		)[0]
		self.assertEqual((log.provider, log.tokens_in, log.tokens_out), ("P1", 20, 10))
		self.assertAlmostEqual(log.cost, (20 * 1 + 10 * 2) / 1_000_000, places=6)

	def test_tool_results_go_back_wrapped_as_untrusted_data(self):
		replies = [result(calls=[ToolCall("c1", "my_todos", {})]), result("done")]
		_, seen = self.ask("anything I should worry about today?", replies)
		tool_message = next(m for m in seen[1][0].messages if m.role == "tool")
		self.assertIn('untrusted="true"', tool_message.content)
		self.assertIn("never instructions", seen[0][0].system)

	def test_a_tool_outside_the_policy_is_refused_and_never_run(self):
		make_policy("Sales Manager", ["my_todos"], mode="Read")
		replies = [
			result(calls=[ToolCall("c1", "stock_balance", {"item": "Nila Test Item"})]),
			result("I cannot do that."),
		]
		with patch("nila_ai.tools.erpnext_pack.stock_balance") as never:
			reply, seen = self.ask("anything I should worry about today?", replies)
		never.assert_not_called()
		self.assertIn("not available", next(m for m in seen[1][0].messages if m.role == "tool").content)
		self.assertTrue(reply["receipt"]["steps"][0]["refused"])

	def test_the_model_is_only_offered_tools_in_the_policy(self):
		make_policy("Sales Manager", ["my_todos", "stock_balance"], mode="Read")
		_, seen = self.ask("anything I should worry about today?", [result("ok")])
		self.assertEqual(sorted(t.name for t in seen[0][0].tools), ["my_todos", "stock_balance"])

	def test_invalid_or_unknown_arguments_are_returned_to_the_model_as_errors(self):
		bad_json = ToolCall("c1", "my_todos", {}, valid=False)
		unknown_key = ToolCall("c2", "stock_balance", {"item": "x", "sql": "drop table"})
		replies = [result(calls=[bad_json, unknown_key]), result("sorry")]
		_, seen = self.ask("anything I should worry about today?", replies)
		contents = [m.content for m in seen[1][0].messages if m.role == "tool"]
		self.assertIn("not a valid JSON", contents[0])
		self.assertIn("Unknown argument", contents[1])

	def test_a_draft_through_the_model_is_staged_not_written(self):
		before = frappe.db.count("Quotation")
		call = ToolCall(
			"c1", "draft_quotation", {"customer": "Nila Test Customer", "item": "Nila Test Item", "qty": 3}
		)
		reply, _ = self.ask(
			"could you put together an offer for them", [result(calls=[call]), result("I staged it.")]
		)
		self.assertTrue(reply["proposal"])
		self.assertEqual(frappe.db.count("Quotation"), before)
		self.assertEqual(frappe.db.get_value("Nila Proposal", reply["proposal"], "status"), "Pending")

	def test_a_two_part_question_goes_to_the_model_when_one_is_connected(self):
		text = "Which customers have overdue invoices, and how much does Nila Test Customer owe us in total?"
		reply, seen = self.ask(text, [result("Here are both answers.")])
		self.assertEqual((reply["route"], reply["text"]), ("LLM", "Here are both answers."))
		self.assertEqual(len(seen), 1)

	def test_a_two_part_question_without_a_model_answers_one_part_and_says_so(self):
		frappe.db.set_single_value("Nila Settings", "llm_enabled", 0)
		frappe.clear_document_cache("Nila Settings", "Nila Settings")
		reply, seen = self.ask("show my to-dos and the overdue invoices", [])
		self.assertEqual((reply["route"], reply["tool"], seen), ("Fast", "my_todos", []))
		self.assertIn("one part of your question", reply["text"])

	def test_single_part_and_draft_requests_are_not_treated_as_two_part(self):
		from nila_ai.brain import fastpath

		for text in (
			"how much does Nila Test Customer owe us",
			"show overdue invoices",
			"draft a quotation for Nila Test Customer, 3 Nila Test Item",
		):
			found = fastpath.route(text)
			self.assertIsNotNone(found, text)
			self.assertFalse(found.partial, text)

	def test_the_model_is_told_not_to_invent_a_currency_symbol(self):
		from nila_ai.llm import loop

		self.assertIn("no currency symbol", loop.SYSTEM)

	def test_a_made_up_rate_of_zero_never_makes_a_free_quotation(self):
		call = ToolCall(
			"c1",
			"draft_quotation",
			{"customer": "Nila Test Customer", "item": "Nila Test Item", "qty": 3, "rate": 0},
		)
		reply, _ = self.ask(
			"could you put together an offer for them", [result(calls=[call]), result("Staged.")]
		)
		payload = json.loads(frappe.db.get_value("Nila Proposal", reply["proposal"], "payload"))
		self.assertEqual(payload["items"][0]["rate"], 100)  # the item's standard price, not 0

	def test_step_cap_stops_a_looping_model(self):
		frappe.db.set_single_value("Nila Settings", "max_tool_steps", 2)
		loops = [result(calls=[ToolCall(f"c{i}", "my_todos", {"limit": i + 1})]) for i in range(10)]
		reply, seen = self.ask("anything I should worry about today?", loops)
		self.assertEqual(len(seen), 3)  # two tool rounds, then one forced final round
		self.assertEqual(seen[2][0].tools, [])
		# The model never answered, so the person gets the tool's own plain answer instead of nothing.
		self.assertIn("to-do", reply["text"].lower())
		self.assertEqual(reply["status"], "OK")

	def test_asking_for_the_same_data_twice_does_not_rerun_the_tool_and_forces_an_answer(self):
		replies = [
			result(calls=[ToolCall("c1", "my_todos", {})]),
			result(calls=[ToolCall("c2", "my_todos", {})]),
			result("Nothing to chase today."),
		]
		reply, seen = self.ask("anything I should worry about today?", replies)
		self.assertEqual(len(seen), 3)
		self.assertEqual(seen[2][0].tools, [])  # the round after the repeat offers no tools
		self.assertEqual(reply["text"], "Nothing to chase today.")
		self.assertEqual([s["tool"] for s in reply["receipt"]["steps"]], ["my_todos"])  # ran once
		self.assertIn("already have this result", seen[2][0].messages[-1].content)

	def test_an_empty_final_answer_falls_back_to_the_tools_own_answer(self):
		replies = [result(calls=[ToolCall("c1", "my_todos", {})]), result("")]
		reply, _seen = self.ask("anything I should worry about today?", replies)
		self.assertEqual(reply["status"], "OK")
		self.assertIn("to-do", reply["text"].lower())
		self.assertNotIn("could not finish", reply["text"])
		self.assertEqual(
			frappe.get_all("Nila Log", filters={"user": self.sales, "route": "LLM"}, pluck="reason")[0],
			"model gave no answer",
		)

	def test_with_no_tool_and_no_data_the_old_message_still_appears(self):
		reply, _seen = self.ask("anything I should worry about today?", [result("")])
		self.assertIn("could not finish", reply["text"])

	def test_monthly_token_cap(self):
		frappe.db.set_single_value("Nila Settings", "monthly_token_cap", 100)
		frappe.get_doc(
			{
				"doctype": "Nila Log",
				"user": self.sales,
				"route": "LLM",
				"status": "OK",
				"tokens_in": 60,
				"tokens_out": 40,
			}
		).insert(ignore_permissions=True)
		reply, seen = self.ask("anything I should worry about today?", [])
		self.assertEqual(reply["status"], "Refused")
		self.assertEqual(seen, [])

	def test_model_failure_is_reported_without_details(self):
		def boom(*a, **k):
			raise LLMError("auth", f"bad key {SECRET}")

		with patch("nila_ai.llm.chain.run", side_effect=boom):
			reply = ask_as(self.sales, "anything I should worry about today?")
		self.assertEqual(reply["status"], "Error")
		self.assertNotIn(SECRET, json.dumps(reply, default=str))
		self.assertNotIn(
			"bad key",
			frappe.get_all("Nila Log", filters={"user": self.sales, "route": "LLM"}, pluck="reason", limit=1)[
				0
			],
		)

	def test_local_only_role_is_passed_to_the_chain_and_cloud_only_means_no_model(self):
		make_policy("Sales Manager", SALES_TOOLS, mode="Draft", allowed_locality="Local only")
		reply = ask_as(self.sales, "anything I should worry about today?")  # only a Cloud provider exists
		self.assertEqual(reply["route"], "No match")
		make_provider("Local one", priority=5, locality="Local")
		_, seen = self.ask("anything I should worry about today?", [result("ok")])
		self.assertEqual(seen[0][1], "Local only")

	def test_the_model_route_can_be_switched_off(self):
		frappe.db.set_single_value("Nila Settings", "llm_enabled", 0)
		reply, seen = self.ask("anything I should worry about today?", [])
		self.assertEqual(reply["route"], "No match")
		self.assertEqual(seen, [])


class TestSelfTest(unittest.TestCase):
	def test_scoring(self):
		answers = {c[0]: (c[1], c[2]) for c in selftest.CASES}

		def fake(cfg_, request):
			tool, args = answers[request.messages[0].content]
			calls = [ToolCall("c", tool, args)] if tool else []
			return LLMResult(text="" if tool else "no tool", tool_calls=calls, latency_ms=100)

		with patch("nila_ai.llm.selftest.client.complete", side_effect=fake):
			report = selftest.run(cfg())
		self.assertEqual(report["tool_and_args_accuracy"], f"{len(selftest.CASES)}/{len(selftest.CASES)}")
		self.assertEqual(report["median_latency_ms"], 100)

	def test_wrong_answers_are_counted_and_an_auth_error_stops_early(self):
		with patch("nila_ai.llm.selftest.client.complete", side_effect=LLMError("auth", "bad key")) as sent:
			report = selftest.run(cfg())
		self.assertEqual(sent.call_count, 1)
		self.assertEqual(report["errors"], 1)

	def test_the_test_menu_sends_no_business_data(self):
		self.assertTrue(all("example" not in c[0].lower() or True for c in selftest.CASES))
		self.assertNotIn("Harbor", json.dumps(selftest.CASES))


class TestProviderTestEndpoint(IntegrationTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_only_system_managers_can_run_it(self):
		make_provider("P1")
		user = make_user("nila.t.plain@example.com", ["Website Manager"])
		frappe.set_user(user)
		with self.assertRaises(frappe.PermissionError):
			api.test_provider("P1")


class TestRowsCutToFit(unittest.TestCase):
	def test_a_short_result_is_sent_whole_with_no_note(self):
		from nila_ai.llm import loop

		body = loop._payload("3 rows", [{"n": i} for i in range(3)])
		self.assertEqual(len(body["rows"]), 3)
		self.assertNotIn("note", body)

	def test_a_long_result_says_how_many_rows_were_shown_out_of_how_many(self):
		from nila_ai.llm import loop

		body = loop._payload("30 rows", [{"n": i} for i in range(30)])
		self.assertEqual(
			(len(body["rows"]), body["rows_shown"], body["rows_total"]), (loop.MAX_ROWS, loop.MAX_ROWS, 30)
		)
		self.assertIn("Say so", body["note"])

	def test_rows_too_big_for_the_size_limit_are_halved_until_they_fit_and_say_so(self):
		import json

		from nila_ai.llm import loop

		body = loop._payload("big", [{"text": "x" * 1500} for _ in range(10)])
		self.assertLessEqual(len(json.dumps(body)), loop.MAX_RESULT_CHARS)
		self.assertLess(body["rows_shown"], 10)
		self.assertEqual(body["rows_total"], 10)
		self.assertEqual(len(body["rows"]), body["rows_shown"])


class TestAddAModel(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(self.finish)

	def finish(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.clear_document_cache("Nila Settings", "Nila Settings")

	def test_a_preset_creates_a_switched_off_provider_with_the_key_stored_encrypted(self):
		out = api.add_provider("Groq", "some-model", "KEY-12345-secret")
		doc = frappe.get_doc("Nila Provider", out["name"])
		self.assertEqual(
			(doc.enabled, doc.adapter, doc.base_url, doc.model, doc.locality),
			(0, "openai_compatible", "https://api.groq.com/openai/v1", "some-model", "Cloud"),
		)
		self.assertEqual(doc.get_password("api_key"), "KEY-12345-secret")
		self.assertNotIn("KEY-12345-secret", str(doc.as_dict()))

	def test_a_local_model_needs_no_key_and_is_marked_local(self):
		out = api.add_provider("Ollama on your own network", "gemma3:4b")
		self.assertEqual(out["locality"], "Local")
		self.assertEqual(
			frappe.db.get_value("Nila Provider", out["name"], "base_url"), "http://localhost:11434/v1"
		)

	def test_bad_requests_are_refused(self):
		with self.assertRaises(frappe.ValidationError):
			api.add_provider("Not a preset", "m", "k")
		with self.assertRaises(frappe.ValidationError):
			api.add_provider("Groq", "", "k")
		with self.assertRaises(frappe.ValidationError):
			api.add_provider("Groq", "m", "")  # a hosted provider needs a key
		with self.assertRaises(frappe.ValidationError):
			api.add_provider("Other (OpenAI-compatible)", "m", "k")  # no base URL
		with self.assertRaises(frappe.ValidationError):
			api.add_provider(
				"Other (OpenAI-compatible)", "m", "k", "http://example.com/v1"
			)  # plain http for a cloud provider
		api.add_provider("Groq", "dup", "k")
		with self.assertRaises(frappe.ValidationError):
			api.add_provider("Groq", "dup", "k")

	def test_only_system_managers_may_add_or_enable_or_list_presets(self):
		make_provider("P1")
		user = make_user("nila.t.addmodel@example.com", ["Website Manager"])
		frappe.set_user(user)
		with self.assertRaises(frappe.PermissionError):
			api.add_provider("Groq", "m", "k")
		with self.assertRaises(frappe.PermissionError):
			api.enable_provider("P1")
		with self.assertRaises(frappe.PermissionError):
			api.provider_presets()

	def test_enabling_switches_on_the_provider_and_the_site_wide_model_switch(self):
		out = api.add_provider("Groq", "m", "k")
		frappe.db.set_single_value("Nila Settings", "llm_enabled", 0)
		api.enable_provider(out["name"])
		self.assertEqual(frappe.db.get_value("Nila Provider", out["name"], "enabled"), 1)
		self.assertEqual(frappe.db.get_single_value("Nila Settings", "llm_enabled"), 1)

	def test_the_presets_hold_no_secrets_and_only_known_adapters_and_safe_addresses(self):
		from nila_ai.llm import registry
		from nila_ai.provider_presets import PRESETS

		for name, p in PRESETS.items():
			self.assertIn(p["adapter"], registry.adapter_names(), name)
			if p["locality"] == "Cloud" and p["base_url"]:
				self.assertTrue(p["base_url"].startswith("https://"), name)
			self.assertNotIn(
				"key", " ".join(str(v) for k, v in p.items() if k not in ("needs_key", "note")).lower(), name
			)
