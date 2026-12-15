"""Shared helpers for tools. Everything here goes through frappe.get_list, so the asking user's permissions apply."""

import frappe
from frappe.utils import cstr

from nila_ai.tools.registry import NilaError


def result(text: str, rows: list, source: str, filters=None) -> dict:
	"""Standard tool result. source and filters become the receipt the user can inspect."""
	return {"text": text, "rows": rows, "source": source, "filters": filters or [], "count": len(rows)}


def money(value) -> str:
	return f"{(value or 0):,.2f}"


def resolve(doctype: str, text: str, title_field: str | None = None, limit: int = 8) -> str:
	"""Find exactly one record the user may read, by id or title. Ask for clarification when ambiguous."""
	text = cstr(text).strip()
	if not text:
		raise NilaError(f"Which {doctype}?")
	title_field = title_field or frappe.get_meta(doctype).title_field or "name"
	like = f"%{text}%"
	or_filters = [["name", "like", like]]
	fields = ["name"]
	if title_field != "name":
		or_filters.append([title_field, "like", like])
		fields.append(title_field)
	rows = frappe.get_list(doctype, or_filters=or_filters, fields=fields, limit_page_length=limit)
	if not rows:
		raise NilaError(f"No {doctype} matches '{text}' that you can see.")
	exact = [
		r for r in rows if text.lower() in (cstr(r.get("name")).lower(), cstr(r.get(title_field)).lower())
	]
	if len(exact) == 1:
		return exact[0]["name"]
	if len(rows) == 1:
		return rows[0]["name"]
	options = ", ".join(cstr(r.get(title_field) or r["name"]) for r in rows)
	raise NilaError(f"Several {doctype} records match '{text}': {options}. Which one?")
