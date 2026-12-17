"""Tool registry.

A tool is a plain function that runs as the asking user and never writes directly:
read tools answer, draft tools stage a proposal that a person applies later.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import frappe

READ = "Read"
DRAFT = "Draft"


class NilaError(frappe.ValidationError):
	"""A problem the user can fix by rewording or choosing. Shown as text, never as a crash."""


@dataclass(frozen=True)
class Tool:
	key: str
	title: str
	description: str
	risk: str
	handler: Callable[[dict], dict]
	params: dict = field(
		default_factory=dict
	)  # name -> {"type": "string" | "integer", "enum": [...], "min": n, "max": n}
	required: tuple = ()
	requires_app: str | None = None
	reads: tuple = ()  # doctypes the user must be able to read for this tool to return anything
	creates: tuple = ()  # doctypes the user must be able to create for a draft to be applied


_REGISTRY: dict[str, Tool] = {}


def tool(
	key, title, description, risk=READ, params=None, required=(), requires_app=None, reads=(), creates=()
):
	"""Register a function as a tool."""

	def register(fn):
		_REGISTRY[key] = Tool(
			key,
			title,
			description,
			risk,
			fn,
			params or {},
			tuple(required),
			requires_app,
			tuple(reads),
			tuple(creates),
		)
		return fn

	return register


def load_packs():
	"""Importing a pack registers its tools."""
	from nila_ai.tools import core_pack, erpnext_pack


def all_tools() -> dict[str, Tool]:
	"""Registered tools whose required app is installed on this site."""
	load_packs()
	installed = set(frappe.get_installed_apps())
	return {k: t for k, t in _REGISTRY.items() if not t.requires_app or t.requires_app in installed}


def get_tool(key: str) -> Tool | None:
	return all_tools().get(key)


def validate_args(tool_: Tool, args: dict) -> dict:
	"""Strict argument check at the tool boundary: unknown keys, missing keys, wrong types and bad enums are rejected."""
	args = args or {}
	unknown = set(args) - set(tool_.params)
	if unknown:
		raise NilaError(f"Unknown argument(s) for {tool_.key}: {', '.join(sorted(unknown))}")
	clean = {}
	for name, spec in tool_.params.items():
		value = args.get(name)
		if value is None or value == "":
			if name in tool_.required:
				raise NilaError(f"Missing {name}")
			continue
		if spec.get("type") == "integer":
			try:
				value = int(value)
			except TypeError, ValueError:
				raise NilaError(f"{name} must be a whole number")
			if not spec.get("min", -(10**9)) <= value <= spec.get("max", 10**9):
				raise NilaError(f"{name} is out of range")
		elif spec.get("type") == "number":
			try:
				value = float(value)
			except TypeError, ValueError:
				raise NilaError(f"{name} must be a number")
			if not spec.get("min", -(10**9)) <= value <= spec.get("max", 10**9):
				raise NilaError(f"{name} is out of range")
		else:
			value = str(value).strip()[:200]
			if spec.get("enum") and value not in spec["enum"]:
				raise NilaError(f"{name} must be one of: {', '.join(spec['enum'])}")
		clean[name] = value
	return clean


def sync_registry():
	"""Mirror the code registry into Nila Tool records. Runs after install and after migrate."""
	for key, t in all_tools().items():
		values = {
			"title": t.title,
			"description": t.description,
			"risk_tier": t.risk,
			"requires_app": t.requires_app or "",
		}
		if frappe.db.exists("Nila Tool", key):
			frappe.db.set_value("Nila Tool", key, values, update_modified=False)
		else:
			frappe.get_doc({"doctype": "Nila Tool", "tool_key": key, "enabled": 1, **values}).insert(
				ignore_permissions=True
			)
