"""One request through Nila: gate, route, run the tool as the asking user, log it."""

import time

import frappe
from frappe import _
from frappe.utils import cstr

from nila_ai import settings
from nila_ai import voice as voice_confirmations
from nila_ai.brain import fastpath, gate
from nila_ai.llm import chain
from nila_ai.llm import loop as model_loop
from nila_ai.proposals import ReadBackNeeded
from nila_ai.tools.registry import NilaError, get_tool, validate_args

NO_MATCH = (
	"I can't answer that yet. Try asking for your to-dos, overdue invoices, stock, open orders or quotations."
)


def write_log(user, text, route, status, tool=None, reason="", started=None, usage=None, chars=0):
	"""Append one audit row. A logging failure never breaks the request."""
	try:
		frappe.get_doc(
			{
				"doctype": "Nila Log",
				"user": user,
				"route": route,
				"status": status,
				"tool": tool or "",
				"reason": cstr(reason)[:140],
				"input_text": cstr(text)[:500],
				"latency_ms": int((time.monotonic() - started) * 1000) if started else 0,
				"provider": (usage or {}).get("provider", ""),
				"model": (usage or {}).get("model", ""),
				"tokens_in": (usage or {}).get("tokens_in", 0),
				"tokens_out": (usage or {}).get("tokens_out", 0),
				"cost": (usage or {}).get("cost", 0),
				"via_voice": 1 if frappe.flags.get("nila_voice") else 0,
				"chars": chars,
			}
		).insert(ignore_permissions=True)
	except Exception:
		frappe.log_error(title="Nila log write failed")


def _reply(route, status, text, **extra):
	return {"route": route, "status": status, "text": text, "rows": [], "receipt": None, **extra}


def _model_route(user, text, policy, started):
	out = model_loop.run(text, policy)
	pending = voice_confirmations.store(out["confirmation"]) if out.get("confirmation") else None
	if pending:
		out["status"], out["text"], out["reason"] = "Confirm", pending["text"], "read-back"
	write_log(
		user,
		text,
		"LLM",
		out["status"],
		tool=out["tool"],
		reason=out["reason"],
		started=started,
		usage=out["usage"],
	)
	return _reply(
		"LLM",
		out["status"],
		out["text"],
		tool=out["tool"],
		rows=out["rows"],
		proposal=out["proposal"],
		receipt=out["receipt"],
		confirmation=pending,
	)


def handle(text: str, voice: bool = False) -> dict:
	"""One request. A spoken one never stages a draft directly: it is read back and confirmed first (see voice.py)."""
	frappe.flags.nila_voice = bool(voice)
	try:
		return _handle(text, voice)
	finally:
		frappe.flags.nila_voice = False


def _handle(text: str, voice: bool) -> dict:
	started = time.monotonic()
	user = frappe.session.user
	text = cstr(text).strip()[:500]

	policy, reason = gate.resolve_policy(user)
	if policy is None:
		write_log(user, text, "Refused", "Refused", reason=reason, started=started)
		return _reply("Refused", "Refused", reason)
	if voice and not policy.voice:
		write_log(user, text, "Refused", "Refused", reason="voice not enabled", started=started)
		return _reply("Refused", "Refused", _("Voice is not switched on for your role."))
	if not text:
		return _reply("No match", "OK", "Ask me something, for example: what needs me today?")
	if not gate.within_cap(policy):
		write_log(user, text, "Refused", "Refused", reason="daily cap", started=started)
		return _reply("Refused", "Refused", _("You have reached today's request limit for Nila AI."))
	if gate.blocked_intent(text):
		write_log(user, text, "Refused", "Refused", reason="write intent", started=started)
		return _reply("Refused", "Refused", gate.BLOCKED_MESSAGE)

	found = fastpath.route(text) if settings.get("fast_path_enabled") else None
	model_ready = bool(settings.get("llm_enabled") and chain.has_provider(policy.locality))
	if found is not None and found.partial and model_ready:
		found = (
			None  # two questions in one: a model can answer both, the fast path would answer only the first
		)
	if found is None:
		if model_ready:
			return _model_route(user, text, policy, started)
		write_log(user, text, "No match", "OK", started=started)
		return _reply("No match", "OK", NO_MATCH)
	if found.clarify:
		write_log(user, text, "Fast", "OK", reason="clarify", started=started)
		return _reply("Fast", "OK", found.clarify)
	if found.tool not in policy.tools:
		write_log(
			user, text, "Refused", "Refused", tool=found.tool, reason="tool not in policy", started=started
		)
		return _reply("Refused", "Refused", _("Your role is not allowed to use that tool."), tool=found.tool)

	tool = get_tool(found.tool)
	try:
		args = validate_args(tool, found.args)
		out = tool.handler(args)
	except NilaError as e:
		write_log(user, text, "Fast", "Error", tool=found.tool, reason=str(e), started=started)
		return _reply("Fast", "Error", cstr(e), tool=found.tool)
	except ReadBackNeeded as rb:
		pending = voice_confirmations.store(rb)
		write_log(user, text, "Fast", "Confirm", tool=found.tool, reason="read-back", started=started)
		return _reply("Fast", "Confirm", pending["text"], tool=found.tool, confirmation=pending)
	except frappe.PermissionError:
		write_log(user, text, "Fast", "Refused", tool=found.tool, reason="permission", started=started)
		return _reply("Fast", "Refused", _("You do not have permission to see that data."), tool=found.tool)
	except Exception:
		frappe.log_error(title="Nila tool failed")
		write_log(user, text, "Fast", "Error", tool=found.tool, reason="unexpected error", started=started)
		return _reply("Fast", "Error", _("Something went wrong. It has been logged."), tool=found.tool)

	write_log(user, text, "Fast", "OK", tool=found.tool, started=started)
	answer = out["text"]
	if found.partial:
		answer += " " + _("That answers one part of your question. Ask the other part separately.")
	return _reply(
		"Fast",
		"OK",
		answer,
		tool=found.tool,
		rows=out.get("rows", []),
		proposal=out.get("proposal"),
		receipt={
			"tool": found.tool,
			"args": args,
			"source": out.get("source"),
			"filters": out.get("filters"),
			"row_count": out.get("count"),
			"title": tool.title,
			"sent_to_model": False,  # the fast path answers from the database and calls no model
		},
	)
