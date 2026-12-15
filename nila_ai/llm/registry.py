"""Finds the adapter for a provider. Built-ins first, then any adapter another app registers.

Another app adds an adapter in its hooks.py:
	nila_ai_llm_adapters = [{"bedrock": "my_app.llm.bedrock.ADAPTER"}]
An adapter is an object with endpoint(cfg), headers(cfg), body(cfg, req, native) and parse(cfg, data).
"""

import frappe

from nila_ai.llm.types import LLMError

BUILTIN = {
	"openai_compatible": "nila_ai.llm.openai_compatible.ADAPTER",
	"anthropic": "nila_ai.llm.anthropic_adapter.ADAPTER",
}


def extra_adapters() -> dict:
	found = {}
	for entry in frappe.get_hooks("nila_ai_llm_adapters") or []:
		if isinstance(entry, dict):
			found.update(entry)
	return found


def adapter_names() -> list[str]:
	return sorted({*BUILTIN, *extra_adapters()})


def get_adapter(name: str):
	path = BUILTIN.get(name) or extra_adapters().get(name)
	if not path:
		raise LLMError("config", f"Unknown adapter '{name}'. Available: {', '.join(adapter_names())}.")
	try:
		return frappe.get_attr(path)
	except Exception:
		raise LLMError("config", f"Adapter '{name}' could not be loaded.")
