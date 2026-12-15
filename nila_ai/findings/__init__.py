"""Check registry.

A check is a read-only function that returns the records that look wrong right now. It never writes.
The engine (engine.py) turns hits into findings, tracks their lifecycle and closes them when the
condition clears.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

import frappe

MAX_HITS = 500  # per check per run. A check that hits the cap is marked Truncated and closes nothing.


@dataclass(frozen=True)
class Hit:
	ref_doctype: str
	ref_name: str
	message: str


@dataclass(frozen=True)
class Check:
	key: str
	title: str
	description: str
	severity: str
	run: Callable[[int], Iterable[Hit]]
	threshold: int = 0  # built-in default; 0 means the check has no threshold
	requires_app: str | None = None
	# Doctypes a viewer must be able to read to see a finding. The message carries names and amounts,
	# so the referenced record alone is not enough.
	read_doctypes: tuple = ()
	fix_tool: str | None = None  # a DRAFT tool that stages a fix for one finding of this check


_REGISTRY: dict[str, Check] = {}


def check(
	key,
	title,
	description,
	severity="Medium",
	threshold=0,
	requires_app=None,
	read_doctypes=(),
	fix_tool=None,
):
	def register(fn):
		_REGISTRY[key] = Check(
			key, title, description, severity, fn, threshold, requires_app, tuple(read_doctypes), fix_tool
		)
		return fn

	return register


def all_checks() -> dict[str, Check]:
	"""Registered checks whose required app is installed on this site."""
	from nila_ai.findings import checks  # importing registers them

	installed = set(frappe.get_installed_apps())
	return {k: c for k, c in _REGISTRY.items() if not c.requires_app or c.requires_app in installed}


def sync_checks():
	"""Mirror the code registry into Nila Check records. Admin choices (enabled, severity, threshold) are kept."""
	for key, c in all_checks().items():
		values = {"title": c.title, "description": c.description, "requires_app": c.requires_app or ""}
		if frappe.db.exists("Nila Check", key):
			frappe.db.set_value("Nila Check", key, values, update_modified=False)
		else:
			frappe.get_doc(
				{
					"doctype": "Nila Check",
					"check_key": key,
					"enabled": 1,
					"severity": c.severity,
					"threshold": 0,
					**values,
				}
			).insert(ignore_permissions=True)
