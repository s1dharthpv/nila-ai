"""Policy lint: warn when a role's Nila policy lists a tool the role cannot actually use.

Nila never widens Frappe permissions, so a tool the role lacks the rights for returns nothing or refuses.
That is safe but confusing. This reports it up front. It only warns: permissions can also come from user
permissions, sharing or document-level rules that a role-level check cannot see.
"""

import frappe

from nila_ai.tools.registry import all_tools

# Doctypes whose visibility is decided record by record inside Nila (the findings engine), not by a role's rights on the doctype.
CHECKED_PER_RECORD = {"Nila Finding"}


def role_can(role: str, doctype: str, ptype: str) -> bool:
	"""Does this role hold the permission on the doctype at level 0? Custom permissions replace the standard ones."""
	table = "Custom DocPerm" if frappe.db.exists("Custom DocPerm", {"parent": doctype}) else "DocPerm"
	return bool(frappe.db.exists(table, {"parent": doctype, "role": role, "permlevel": 0, ptype: 1}))


def lint(role: str, tool_keys, mode: str = "Read", apply_modes: dict | None = None) -> list[str]:
	registry = all_tools()
	warnings = []
	for key in tool_keys:
		tool = registry.get(key)
		if not tool:
			warnings.append(f"{key}: this tool is not available on this site (is its app installed?).")
			continue
		missing = [d for d in tool.reads if d not in CHECKED_PER_RECORD and not role_can(role, d, "read")]
		if missing:
			warnings.append(
				f"{key}: {role} on its own cannot read {', '.join(missing)}. Users need that from another role, or this tool returns nothing."
			)
		if tool.creates:
			if mode != "Draft":
				warnings.append(f"{key}: stages drafts, but this policy is not in Draft mode.")
			no_create = [d for d in tool.creates if not role_can(role, d, "create")]
			if no_create:
				warnings.append(
					f"{key}: {role} on its own cannot create {', '.join(no_create)}. Users need that from another role, or applying the draft is refused."
				)
	from nila_ai import shadow

	for key, how in (apply_modes or {}).items():
		tool = registry.get(key)
		if tool and tool.risk == "Draft" and how == "One-click":
			warning = shadow.readiness_warning(key)
			if warning:
				warnings.append(warning)
	return warnings
