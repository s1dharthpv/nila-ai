"""Nila Settings with safe defaults. Frappe does not store a single DocType's defaults until it is first saved."""

import frappe

DEFAULTS = {
	"enabled": 0,
	"max_tool_steps": 5,
	"default_daily_cap": 200,
	"proposal_ttl_hours": 72,
	"log_retention_days": 90,
	"fast_path_enabled": 1,
	"llm_enabled": 1,
	"monthly_token_cap": 0,
	"record_model_calls": 1,
	"drafts_enabled": 1,
	"checks_enabled": 1,
	"max_tokens_per_request": 20000,
}


DEFAULT_FLOATS = {"monthly_cost_cap": 0.0}
DEFAULT_TEXTS = {"voice_language": "en-IN", "voice_name": "", "raven_bot": ""}


def get_text(name: str) -> str:
	value = frappe.db.get_single_value("Nila Settings", name)
	return str(DEFAULT_TEXTS[name] if value in (None, "") else value)


def get_float(name: str) -> float:
	value = frappe.db.get_single_value("Nila Settings", name)
	return float(DEFAULT_FLOATS[name] if value in (None, "") else value)


def get(name: str) -> int:
	value = frappe.db.get_single_value("Nila Settings", name)
	return int(DEFAULTS[name] if value in (None, "") else value)


def ensure_defaults() -> None:
	"""Write the documented defaults for any setting that has never been stored (run on install and migrate)."""
	singles = frappe.qb.DocType("Singles")
	stored = set(
		frappe.qb.from_(singles)
		.select(singles.field)
		.where(singles.doctype == "Nila Settings")
		.run(pluck=True)
	)
	for name, value in DEFAULTS.items():
		if name not in stored:
			frappe.db.set_single_value("Nila Settings", name, value)
