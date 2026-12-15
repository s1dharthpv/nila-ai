"""Adapter for Claude through the native Messages API.

Wire format read from Anthropic's SDK source on 2026-12-11: POST {base_url}/v1/messages with the key in the x-api-key
header and an anthropic-version header (its current value was not shown in the docs read, so it is a provider field),
max_tokens required, tools as {name, description, input_schema}, a reply whose content is a list of blocks
("text" or "tool_use"), stop_reason "tool_use", and results returned in a user message as "tool_result" blocks.
"""

from nila_ai.llm.types import LLMError, LLMResult, ToolCall

DEFAULT_BASE = "https://api.anthropic.com"
STOP = {"end_turn": "end", "stop_sequence": "end", "tool_use": "tool_use", "max_tokens": "length"}


class AnthropicMessages:
	name = "anthropic"

	def endpoint(self, cfg) -> str:
		return (cfg.base_url or DEFAULT_BASE).rstrip("/") + "/v1/messages"

	def headers(self, cfg) -> dict:
		headers = {"Content-Type": "application/json", "anthropic-version": cfg.api_version or "2023-06-01"}
		if cfg.api_key:
			headers["x-api-key"] = cfg.api_key
		return headers

	def body(self, cfg, req, native: bool) -> dict:
		messages = []
		for m in req.messages:
			if m.role == "assistant":
				blocks = []
				if m.content:
					blocks.append({"type": "text", "text": m.content})
				for c in m.tool_calls:
					blocks.append({"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments})
				messages.append({"role": "assistant", "content": blocks or [{"type": "text", "text": ""}]})
			elif m.role == "tool":
				block = {"type": "tool_result", "tool_use_id": m.tool_call_id, "content": m.content}
				# Consecutive tool results must travel together in one user message.
				if messages and messages[-1]["role"] == "user" and isinstance(messages[-1]["content"], list):
					messages[-1]["content"].append(block)
				else:
					messages.append({"role": "user", "content": [block]})
			else:
				messages.append({"role": "user", "content": m.content})
		body = {"model": cfg.model, "max_tokens": req.max_output_tokens, "messages": messages}
		if req.system:
			body["system"] = req.system
		if req.temperature is not None:
			body["temperature"] = req.temperature
		if native and req.tools:
			body["tools"] = [
				{"name": t.name, "description": t.description, "input_schema": t.schema} for t in req.tools
			]
		return body

	def parse(self, cfg, data: dict) -> LLMResult:
		blocks = data.get("content")
		if not isinstance(blocks, list):
			raise LLMError("bad_response", "Unexpected reply shape from the model.")
		text, calls = [], []
		for i, block in enumerate(blocks):
			if not isinstance(block, dict):
				continue
			if block.get("type") == "text":
				text.append(block.get("text", ""))
			elif block.get("type") == "tool_use":
				arguments = block.get("input")
				calls.append(
					ToolCall(
						id=block.get("id") or f"tool_{i}",
						name=block.get("name", ""),
						arguments=arguments if isinstance(arguments, dict) else {},
						valid=isinstance(arguments, dict),
					)
				)
		usage = data.get("usage") or {}
		return LLMResult(
			text="".join(text),
			tool_calls=calls,
			stop="tool_use" if calls else STOP.get(data.get("stop_reason"), "end"),
			tokens_in=int(usage.get("input_tokens") or 0),
			tokens_out=int(usage.get("output_tokens") or 0),
		)


ADAPTER = AnthropicMessages()
