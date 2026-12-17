"""Whitelisted endpoints. Every one runs as the logged-in user."""

import frappe
from frappe import _

from nila_ai import proposals
from nila_ai.brain import gate, runtime
from nila_ai.findings import engine


@frappe.whitelist(methods=["POST"])
def ask(text: str, voice: int = 0) -> dict:
	out = runtime.handle(text, voice=bool(int(voice)))
	if out.get("proposal"):
		out["proposal_card"] = _proposal_card(out["proposal"])
	return out


def _proposal_card(name: str):
	"""What the desk needs to show an Apply / Reject card. Only the asker's own pending proposal is returned."""
	return frappe.db.get_value(
		"Nila Proposal",
		{"name": name, "asked_by": frappe.session.user, "status": "Pending"},
		["name", "summary", "target_doctype", "expires_on", "shadow"],
		as_dict=True,
	)


@frappe.whitelist()
def status() -> dict:
	"""Tells the front end whether to show Nila for this user."""
	policy, reason = gate.resolve_policy(frappe.session.user)
	return {"enabled": policy is not None, "voice": bool(policy and policy.voice), "reason": reason}


@frappe.whitelist(methods=["POST"])
def apply_proposal(name: str) -> dict:
	return proposals.apply(name)


@frappe.whitelist(methods=["POST"])
def reject_proposal(name: str) -> dict:
	return proposals.reject(name)


@frappe.whitelist()
def my_proposals() -> list:
	return frappe.get_list(
		"Nila Proposal",
		filters={"asked_by": frappe.session.user, "status": "Pending"},
		fields=["name", "summary", "target_doctype", "expires_on"],
		order_by="creation desc",
		limit_page_length=20,
	)


@frappe.whitelist(methods=["POST"])
def test_provider(name: str) -> dict:
	"""Run the tool-call self-test against one provider record. System Managers only. Sends synthetic prompts, no business data."""
	frappe.only_for("System Manager")
	from nila_ai.llm import selftest
	from nila_ai.llm.types import ProviderConfig

	return selftest.run(ProviderConfig.from_doc(frappe.get_doc("Nila Provider", name)))


@frappe.whitelist()
def provider_presets() -> dict:
	"""The starting points offered by the Add a model dialog. System Managers only."""
	frappe.only_for("System Manager")
	from nila_ai.provider_presets import PRESETS

	return PRESETS


@frappe.whitelist(methods=["POST"])
def add_provider(preset: str, model: str, api_key: str = "", base_url: str = "") -> dict:
	"""Create a Nila Provider from a preset. It starts switched off: test it, then enable it. System Managers only."""
	frappe.only_for("System Manager")
	from nila_ai.provider_presets import PRESETS

	if preset not in PRESETS:
		frappe.throw(_("Unknown preset."))
	cfg = PRESETS[preset]
	model = (model or "").strip()
	if not model:
		frappe.throw(_("Enter the model name exactly as the provider spells it."))
	address = (base_url or "").strip() or cfg["base_url"]
	if not address:
		frappe.throw(_("Enter the provider's base URL."))
	if cfg["needs_key"] and not (api_key or "").strip():
		frappe.throw(_("This provider needs an API key."))
	label = f"{preset} {model}"[:60]
	if frappe.db.exists("Nila Provider", label):
		frappe.throw(_("A provider named {0} already exists.").format(label))
	doc = frappe.get_doc(
		{
			"doctype": "Nila Provider",
			"label": label,
			"adapter": cfg["adapter"],
			"base_url": address,
			"model": model,
			"api_key": (api_key or "").strip(),
			"locality": cfg["locality"],
			"enabled": 0,
		}
	)
	doc.insert()
	return {"name": doc.name, "locality": doc.locality}


@frappe.whitelist(methods=["POST"])
def enable_provider(name: str) -> dict:
	"""Switch a provider on and the site-wide model switch on. System Managers only."""
	frappe.only_for("System Manager")
	frappe.db.set_value("Nila Provider", name, "enabled", 1)
	frappe.db.set_single_value("Nila Settings", "llm_enabled", 1)
	frappe.clear_document_cache("Nila Settings", "Nila Settings")
	return {"name": name, "enabled": 1, "llm_enabled": 1}


def _require_nila():
	policy, reason = gate.resolve_policy(frappe.session.user)
	if policy is None:
		raise frappe.PermissionError(reason)
	return policy


@frappe.whitelist()
def my_findings(include_resolved: int = 0) -> list:
	"""Findings this user may see. The user needs a Nila policy and read rights on what each finding names."""
	_require_nila()
	return engine.visible_to(frappe.session.user, include_resolved=bool(int(include_resolved)))


@frappe.whitelist(methods=["POST"])
def acknowledge_finding(name: str) -> dict:
	_require_nila()
	return engine.acknowledge(name)


@frappe.whitelist(methods=["POST"])
def snooze_finding(name: str, days: int = 7) -> dict:
	_require_nila()
	return engine.snooze(name, days)


@frappe.whitelist(methods=["POST"])
def draft_finding_fix(name: str) -> dict:
	_require_nila()
	out = engine.draft_fix(name)
	out["proposal_card"] = _proposal_card(out["proposal"])
	return out


@frappe.whitelist(methods=["POST"])
def run_checks_now() -> list:
	"""System Managers only."""
	frappe.only_for("System Manager")
	return engine.run_all()


@frappe.whitelist()
def lint_policy(name: str) -> list:
	"""Warnings for one role policy. System Managers only."""
	frappe.only_for("System Manager")
	doc = frappe.get_doc("Nila Role Policy", name)
	from nila_ai.policy_lint import lint

	return lint(doc.role, [r.tool for r in doc.tools], doc.mode, {r.tool: r.apply_mode for r in doc.tools})


@frappe.whitelist(methods=["POST"])
def emergency_stop() -> dict:
	"""One call that switches Nila off: no asks, no drafts, no model. System Managers only. Switch things back on by hand."""
	frappe.only_for("System Manager")
	for field in ("enabled", "drafts_enabled", "llm_enabled"):
		frappe.db.set_single_value("Nila Settings", field, 0)
	frappe.clear_document_cache("Nila Settings", "Nila Settings")
	frappe.get_doc("Nila Settings").add_comment(
		"Info",
		f"Emergency stop pressed by {frappe.session.user}: Nila, drafts and the model are switched off.",
	)
	return {"enabled": 0, "drafts_enabled": 0, "llm_enabled": 0}


@frappe.whitelist()
def shadow_report() -> list:
	"""How each draft tool's shadow suggestions turned out. System Managers only."""
	frappe.only_for("System Manager")
	from nila_ai import shadow

	return shadow.accuracy()


@frappe.whitelist(methods=["POST"])
def score_shadow_now() -> dict:
	frappe.only_for("System Manager")
	from nila_ai import shadow

	return shadow.score_pending()


@frappe.whitelist(methods=["POST"])
def confirm_voice(name: str) -> dict:
	"""Stage the draft that was read back. The same person only. Staging never applies anything."""
	_require_nila()
	from nila_ai import voice

	out = voice.confirm(name)
	out["proposal_card"] = _proposal_card(out["proposal"])
	return out


@frappe.whitelist(methods=["POST"])
def cancel_voice(name: str) -> dict:
	_require_nila()
	from nila_ai import voice

	return voice.cancel(name)


@frappe.whitelist(methods=["POST"])
def speak(text: str) -> dict:
	"""Audio for a reply in Nila's fixed server voice, or {"mode": "browser"} to use the browser's voice."""
	policy = _require_nila()
	if not policy.voice:
		raise frappe.PermissionError(_("Voice is not switched on for your role."))
	from nila_ai import tts

	return tts.synthesize(text, policy)


@frappe.whitelist(methods=["POST"])
def test_voice() -> dict:
	"""System Managers only: try the configured voice with a short fixed sentence."""
	frappe.only_for("System Manager")
	from nila_ai import tts

	return tts.synthesize("Hello, I'm Nila. This is my voice.", gate.Policy(user=frappe.session.user))
