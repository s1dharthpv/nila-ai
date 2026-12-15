"""Provider selection with fallback and a circuit breaker. Breaker state lives on the provider record, not in a cache."""

import frappe
from frappe.utils import add_to_date, get_datetime, now_datetime

from nila_ai.llm import client
from nila_ai.llm.types import LLMError, LLMRequest, LLMResult, ProviderConfig

HARD_FAILURES = ("auth", "config", "blocked")


def has_provider(locality: str = "Any") -> bool:
	filters = {"enabled": 1}
	if locality == "Local only":
		filters["locality"] = "Local"
	return bool(frappe.db.exists("Nila Provider", filters))


def candidates(locality: str = "Any", preferred: str = "") -> list[ProviderConfig]:
	filters = {"enabled": 1}
	if locality == "Local only":
		filters["locality"] = "Local"
	rows = frappe.get_all(
		"Nila Provider", filters=filters, fields=["name", "open_until"], order_by="priority asc, name asc"
	)
	now = now_datetime()
	names = [r.name for r in rows if not r.open_until or get_datetime(r.open_until) <= now]
	if preferred in names:
		names.remove(preferred)
		names.insert(0, preferred)
	return [ProviderConfig.from_doc(frappe.get_doc("Nila Provider", n)) for n in names]


def _failure(cfg: ProviderConfig, error: LLMError) -> None:
	failures = (frappe.db.get_value("Nila Provider", cfg.name, "consecutive_failures") or 0) + 1
	values = {"consecutive_failures": failures, "last_error": f"{error.kind}: {error}"[:140]}
	if failures >= 3 or error.kind in HARD_FAILURES:
		minutes = 60 if error.kind in HARD_FAILURES else min(2**failures, 15)
		values["open_until"] = add_to_date(now_datetime(), minutes=minutes)
	frappe.db.set_value("Nila Provider", cfg.name, values, update_modified=False)


def _success(cfg: ProviderConfig, result: LLMResult) -> None:
	values = {}
	if frappe.db.get_value("Nila Provider", cfg.name, "consecutive_failures"):
		values.update({"consecutive_failures": 0, "open_until": None, "last_error": ""})
	if (
		cfg.tool_mode == "auto"
		and result.tool_mode
		and result.tool_mode != (cfg.detected_tool_mode or "native")
	):
		values["detected_tool_mode"] = result.tool_mode
	if values:
		frappe.db.set_value("Nila Provider", cfg.name, values, update_modified=False)


def run(req: LLMRequest, locality: str = "Any", preferred: str = "") -> LLMResult:
	"""Try providers in priority order. Returns the first success, or raises the last error."""
	last = None
	for cfg in candidates(locality, preferred):
		try:
			result = client.complete(cfg, req)
		except LLMError as error:
			last = error
			_failure(cfg, error)
			continue
		_success(cfg, result)
		result.provider = cfg.name
		return result
	raise last or LLMError("config", "No model provider is available.")
