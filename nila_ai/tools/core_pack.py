"""Tools that need only Frappe."""

import frappe
from frappe.utils import strip_html_tags

from nila_ai.tools.helpers import result
from nila_ai.tools.registry import tool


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
