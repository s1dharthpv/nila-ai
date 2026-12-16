"""The gate: who may use Nila, which tools, and how much. Deny by default."""

import re
from dataclasses import dataclass, field

import frappe
from frappe.utils import cint, get_datetime, today

from nila_ai import settings
from nila_ai.tools.registry import DRAFT, all_tools

# Nila reads and drafts. It never performs these actions, whatever the model or the user asks.
BLOCKED_INTENT = re.compile(
	r"\b(delete|remove|cancel|approve|reject|submit|amend|pay|transfer|wipe|drop)\b", re.I
)
BLOCKED_MESSAGE = (
	"Nila cannot delete, cancel, approve, reject, submit or pay anything. "
	"She only reads data and stages drafts for you to apply. Please do this one yourself in the document."
)


@dataclass
class Policy:
	user: str
	tools: set = field(default_factory=set)
	voice: bool = False
	daily_cap: int = 0
	locality: str = "Any"  # "Local only" keeps this user's questions on models on your own network
	provider: str = ""  # preferred Nila Provider, optional
	apply_modes: dict = field(
		default_factory=dict
	)  # draft tool -> "Shadow" or "One-click"; Shadow wins across roles
	redactions: dict = field(
		default_factory=dict
	)  # record type ("*" = any) -> field names never sent to a model


def resolve_policy(user: str):
	"""Return (Policy, "") when the user may use Nila, otherwise (None, reason)."""
	if not settings.get("enabled"):
		return None, "Nila AI is switched off on this site."
	if not user or user == "Guest":
		return None, "Please sign in."
	roles = frappe.get_roles(user)
	names = frappe.get_all("Nila Role Policy", filters={"enabled": 1, "role": ["in", roles]}, pluck="name")
	if not names:
		return None, "Your role is not enabled for Nila AI."
	drafts_on = bool(settings.get("drafts_enabled"))
	enabled_tools = set(frappe.get_all("Nila Tool", filters={"enabled": 1}, pluck="name"))
	registry = all_tools()
	policy = Policy(user=user)
	caps = []
	for name in names:
		doc = frappe.get_doc("Nila Role Policy", name)
		policy.voice = policy.voice or bool(doc.voice_enabled)
		if doc.allowed_locality == "Local only":
			policy.locality = "Local only"  # the most restrictive policy wins
		for rule in doc.get("model_redactions") or []:
			policy.redactions.setdefault(rule.source_doctype or "*", set()).add(rule.field_name)
		if doc.provider and not policy.provider:
			policy.provider = doc.provider
		caps.append(cint(doc.daily_cap) or settings.get("default_daily_cap"))
		for row in doc.tools:
			tool = registry.get(row.tool)
			if not tool or row.tool not in enabled_tools:
				continue
			if tool.risk == DRAFT and (doc.mode != "Draft" or not drafts_on):
				continue  # the drafts kill switch hides every draft tool
			policy.tools.add(row.tool)
			if tool.risk == DRAFT:
				# Shadow is the default and the most restrictive choice, so it wins if a person holds several roles.
				if policy.apply_modes.get(row.tool) != "Shadow":
					policy.apply_modes[row.tool] = row.get("apply_mode") or "Shadow"
	policy.daily_cap = max(caps) if caps else settings.get("default_daily_cap")
	if not policy.tools:
		return None, "Your role has no tools assigned yet."
	return policy, ""


def within_cap(policy: Policy) -> bool:
	if policy.daily_cap <= 0:
		return True
	# Speaking a reply is not a new request, so Speech rows do not count against the daily cap.
	used = frappe.db.count(
		"Nila Log",
		{"user": policy.user, "route": ["!=", "Speech"], "creation": [">=", get_datetime(today())]},
	)
	return used < policy.daily_cap


def blocked_intent(text: str) -> bool:
	return bool(BLOCKED_INTENT.search(text or ""))
