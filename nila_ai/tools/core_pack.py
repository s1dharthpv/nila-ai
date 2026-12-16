"""Tools that need only Frappe."""

import frappe
from frappe.utils import strip_html_tags

from nila_ai.tools.helpers import result
from nila_ai.tools.registry import NilaError, tool


@tool(
	"my_todos",
	"My open to-dos",
	"Open to-dos assigned to you.",
	params={"limit": {"type": "integer", "min": 1, "max": 50}},
	reads=("ToDo",),
)
def my_todos(arguments: dict) -> dict:
	filters = [["allocated_to", "=", frappe.session.user], ["status", "=", "Open"]]
	rows = frappe.get_list(
		"ToDo",
		filters=filters,
		fields=["name", "description", "date", "reference_type", "reference_name"],
		order_by="date asc",
		limit_page_length=arguments.get("limit", 20),
	)
	for row in rows:
		row["description"] = strip_html_tags(row.get("description") or "")[:140]
	text = f"You have {len(rows)} open to-do(s)." if rows else "You have no open to-dos."
	return result(text, rows, "ToDo", filters)


@tool(
	"findings_open",
	"Open findings",
	"Things that look wrong in the data, found by the daily checks: orders delivered but not billed, billed quantity "
	"that differs, overdue invoices, customers over their credit limit, unallocated payments, negative stock, draft "
	"invoices left behind, late deliveries. Only findings for records you may read. Optionally filter by check.",
	params={
		"check": {"type": "string"},
		"limit": {"type": "integer", "min": 1, "max": 50},
	},
	reads=("Nila Finding",),
)
def findings_open(arguments: dict) -> dict:
	from nila_ai.findings import engine
	from nila_ai.findings.registry import all_checks

	checks = all_checks()
	wanted = (arguments.get("check") or "").strip()
	if wanted and wanted not in checks:
		raise NilaError(f"Unknown check. Choose one of: {', '.join(sorted(checks))}.")
	found = engine.visible_to(frappe.session.user, limit=500)
	if wanted:
		found = [f for f in found if f["check"] == wanted]
	rows = [
		{
			"check": f["check"],
			"severity": f["severity"],
			"status": f["status"],
			"record": f"{f['ref_doctype']} {f['ref_name']}",
			"message": (f.get("message") or "")[:200],
			"last_seen": str(f.get("last_seen") or ""),
		}
		for f in found[: arguments.get("limit", 20)]
	]
	if not rows:
		text = (
			"There are no open findings for you."
			if not wanted
			else f"There are no open '{wanted}' findings for you."
		)
	else:
		text = f"{len(found)} open finding(s) for you" + (f" of type '{wanted}'." if wanted else ".")
	return result(text, rows, "Nila Finding", [["check", "=", wanted]] if wanted else [])
