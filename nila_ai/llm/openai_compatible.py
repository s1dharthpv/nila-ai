"""Adapter for the Chat Completions format. Covers OpenAI, Gemini's compatible endpoint, Ollama, Groq, OpenRouter and similar.

Wire format read from OpenAI's and Google's docs on 2026-12-11: POST {base_url}/chat/completions with a Bearer key,
tools as {"type": "function", "function": {name, description, parameters}}, tool calls in choices[0].message.tool_calls
with the arguments as a JSON string, results sent back as role "tool" messages with a tool_call_id.
"""

import json

from nila_ai.llm.types import LLMError, LLMResult, ToolCall

STOP = {"stop": "end", "tool_calls": "tool_use", "function_call": "tool_use", "length": "length"}


class OpenAICompatible:
	name = "openai_compatible"

	def endpoint(self, cfg) -> str:
		return cfg.base_url.rstrip("/") + "/chat/completions"

	def headers(self, cfg) -> dict:
		headers = {"Content-Type": "application/json"}
		if cfg.api_key:
			headers["Authorization"] = f"Bearer {cfg.api_key}"
		return headers

	def body(self, cfg, req, native: bool) -> dict:
		messages = [{"role": "system", "content": req.system}] if req.system else []
		for m in req.messages:
			if m.role == "assistant":
				item = {"role": "assistant", "content": m.content or None}
				if m.tool_calls:
					item["tool_calls"] = [
						{
							"id": c.id,
							"type": "function",
							"function": {"name": c.name, "arguments": json.dumps(c.arguments)},
						}
						for c in m.tool_calls
					]
				messages.append(item)
			elif m.role == "tool":
				messages.append({"role": "tool", "tool_call_id": m.tool_call_id, "content": m.content})
			else:
				messages.append({"role": "user", "content": m.content})
		body = {"model": cfg.model, "messages": messages, cfg.max_tokens_param: req.max_output_tokens}
		if req.temperature is not None:
			body["temperature"] = req.temperature
		if native and req.tools:
			body["tools"] = [
				{
					"type": "function",
					"function": {"name": t.name, "description": t.description, "parameters": t.schema},
				}
				for t in req.tools
			]
			body["tool_choice"] = "auto"
		return body

	def parse(self, cfg, data: dict) -> LLMResult:
		try:
			choice = data["choices"][0]
			message = choice["message"]
		except KeyError, IndexError, TypeError:
			raise LLMError("bad_response", "Unexpected reply shape from the model.")
		calls = []
		for i, raw_call in enumerate(message.get("tool_calls") or []):
			function = raw_call.get("function") or {}
			raw_args = function.get("arguments")
			arguments, valid = {}, True
			if isinstance(raw_args, dict):
				arguments = raw_args
			elif isinstance(raw_args, str) and raw_args.strip():
				try:
					parsed = json.loads(raw_args)
					arguments, valid = (parsed, True) if isinstance(parsed, dict) else ({}, False)
				except ValueError:
					valid = False
			calls.append(
				ToolCall(
					id=raw_call.get("id") or f"call_{i}",
					name=function.get("name", ""),
					arguments=arguments,
					valid=valid,
					raw=str(raw_args or "")[:500],
				)
			)
		usage = data.get("usage") or {}
		stop = "tool_use" if calls else STOP.get(choice.get("finish_reason"), "end")
		return LLMResult(
			text=message.get("content") or "",
			tool_calls=calls,
			stop=stop,
			tokens_in=int(usage.get("prompt_tokens") or 0),
			tokens_out=int(usage.get("completion_tokens") or 0),
		)


ADAPTER = OpenAICompatible()
