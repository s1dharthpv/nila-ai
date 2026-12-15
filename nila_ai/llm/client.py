"""One call to one provider: validate the address, pick the tool mode, send, parse."""

import time

from nila_ai.llm import http, registry, ssrf, toolmode
from nila_ai.llm.types import LLMError, LLMRequest, LLMResult, ProviderConfig


def effective_mode(cfg: ProviderConfig) -> str:
	if cfg.tool_mode in ("native", "json"):
		return cfg.tool_mode
	return cfg.detected_tool_mode or "native"  # auto


def _send(adapter, cfg: ProviderConfig, req: LLMRequest, mode: str) -> LLMResult:
	use_json = mode == "json" and bool(req.tools)
	wire_req = toolmode.to_json_mode(req) if use_json else req
	body = adapter.body(cfg, wire_req, native=not use_json)
	req.wire = body
	data = http.post_json(adapter.endpoint(cfg), adapter.headers(cfg), body, req.timeout or cfg.timeout)
	result = adapter.parse(cfg, data)
	if use_json:
		result = toolmode.parse_reply(result)
	result.tool_mode = "json" if use_json else "native"
	return result


def complete(cfg: ProviderConfig, req: LLMRequest) -> LLMResult:
	adapter = registry.get_adapter(cfg.adapter)
	ssrf.validate_base_url(cfg.base_url, cfg.locality)
	mode = effective_mode(cfg)
	started = time.monotonic()
	try:
		result = _send(adapter, cfg, req, mode)
	except LLMError as e:
		# In auto mode a 400 on a request with tools usually means the model has no tool support: retry in JSON mode.
		if (
			cfg.tool_mode == "auto"
			and mode == "native"
			and req.tools
			and e.kind == "bad_response"
			and e.status == 400
		):
			result = _send(adapter, cfg, req, "json")
		else:
			raise
	result.provider, result.model = cfg.name, cfg.model
	result.latency_ms = int((time.monotonic() - started) * 1000)
	return result
