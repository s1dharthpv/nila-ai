"""Shadow mode: Nila suggests a draft, the person does the work themselves, and Nila checks later whether they matched.

A draft tool starts in Shadow mode for every role. In Shadow the person cannot apply the draft. Once enough suggestions have been
scored and enough of them were exact, an administrator can switch that tool to One-click for that role.

Scoring compares a suggestion with what the same person actually created after it was made, so a score never needs the person to do
anything extra. A match needs a record they created themselves.
"""

from collections import defaultdict
from datetime import timedelta

import frappe
from frappe.query_builder.functions import Count
from frappe.utils import cint, flt, get_datetime, now_datetime

MIN_SCORED = 10  # suggestions scored before a tool is called ready
MIN_EXACT_RATE = 0.8  # share of scored suggestions that must have matched exactly
OUTCOMES = ("Exact", "Partial", "Not used")


def _same_items(suggested: list, actual: list) -> str:
	"""Exact when the item lines are identical; Partial when at least one item is shared."""

	def key(rows):
		return sorted(
			(r.get("item_code"), round(flt(r.get("qty")), 3), round(flt(r.get("rate")), 2)) for r in rows
		)

	if key(suggested) == key(actual):
		return "Exact"
	if {r.get("item_code") for r in suggested} & {r.get("item_code") for r in actual}:
		return "Partial"
	return ""


def _match_quotation(row, payload):
	if not frappe.db.exists("DocType", "Quotation"):
		return None
	best = None
	for q in frappe.get_all(
		"Quotation",
		filters={
			"owner": row.asked_by,
			"creation": [">=", row.creation],
			"docstatus": ["<", 2],
			"party_name": payload.get("party_name"),
		},
		pluck="name",
	):
		items = frappe.get_all("Quotation Item", filters={"parent": q}, fields=["item_code", "qty", "rate"])
		verdict = _same_items(payload.get("items", []), items)
		if verdict == "Exact":
			return "Exact", "Quotation", q
		if verdict == "Partial" and best is None:
			best = ("Partial", "Quotation", q)
	return best


def _match_sales_invoice(row, payload):
	if not frappe.db.exists("DocType", "Sales Invoice"):
		return None
	order = payload.get("source_name")
	ordered = frappe.get_all("Sales Order Item", filters={"parent": order}, fields=["item_code", "qty"])
	best, seen = None, set()
	for line in frappe.get_all(
		"Sales Invoice Item", filters={"sales_order": order, "docstatus": ["<", 2]}, fields=["parent"]
	):
		inv = line.parent
		if inv in seen:
			continue
		seen.add(inv)
		owner, created = frappe.db.get_value("Sales Invoice", inv, ["owner", "creation"])
		if owner != row.asked_by or get_datetime(created) < get_datetime(row.creation):
			continue
		items = frappe.get_all("Sales Invoice Item", filters={"parent": inv}, fields=["item_code", "qty"])
		same = sorted((i.item_code, round(flt(i.qty), 3)) for i in items) == sorted(
			(o.item_code, round(flt(o.qty), 3)) for o in ordered
		)
		if same:
			return "Exact", "Sales Invoice", inv
		best = best or ("Partial", "Sales Invoice", inv)
	return best


MATCHERS = {"Quotation": _match_quotation, "Sales Invoice": _match_sales_invoice}


def find_match(row):
	payload = frappe.parse_json(row.payload)
	matcher = MATCHERS.get(row.target_doctype)
	return matcher(row, payload) if matcher else None


def score_pending(now=None) -> dict:
	"""Score every open shadow suggestion. An exact match is final at once; anything else waits for the window to close."""
	now = now or now_datetime()
	rows = frappe.get_all(
		"Nila Proposal",
		filters={
			"shadow": 1,
			"shadow_outcome": ["in", ["", "Pending"]],
			"status": ["in", ["Pending", "Expired"]],
		},
		fields=["name", "asked_by", "creation", "payload", "target_doctype", "expires_on"],
	)
	done = defaultdict(int)
	for row in rows:
		window_end = (
			get_datetime(row.expires_on)
			if row.expires_on
			else get_datetime(row.creation) + timedelta(hours=72)
		)
		found = find_match(row)
		if found and found[0] == "Exact":
			outcome = found
		elif now >= window_end:
			outcome = found or ("Not used", None, None)
		else:
			continue
		frappe.db.set_value(
			"Nila Proposal",
			row.name,
			{
				"shadow_outcome": outcome[0],
				"matched_doctype": outcome[1],
				"matched_name": outcome[2],
				"shadow_scored_on": now,
			},
			update_modified=False,
		)
		done[outcome[0]] += 1
	return dict(done)


def accuracy() -> list[dict]:
	"""Per draft tool: how its shadow suggestions turned out."""
	table = frappe.qb.DocType("Nila Proposal")
	rows = (
		frappe.qb.from_(table)
		.select(table.tool, table.shadow_outcome, Count("*").as_("n"))
		.where(table.shadow == 1)
		.groupby(table.tool, table.shadow_outcome)
		.run(as_dict=True)
	)
	by_tool = defaultdict(lambda: defaultdict(int))
	for r in rows:
		by_tool[r.tool][r.shadow_outcome or "Pending"] += cint(r.n)
	report = []
	for tool, counts in sorted(by_tool.items()):
		scored = sum(counts[o] for o in OUTCOMES)
		exact_rate = counts["Exact"] / scored if scored else 0.0
		report.append(
			{
				"tool": tool,
				"scored": scored,
				"exact": counts["Exact"],
				"partial": counts["Partial"],
				"not_used": counts["Not used"],
				"waiting": counts["Pending"],
				"exact_rate": round(exact_rate * 100, 1),
				"useful_rate": round((counts["Exact"] + counts["Partial"]) / scored * 100, 1)
				if scored
				else 0.0,
				"ready": scored >= MIN_SCORED and exact_rate >= MIN_EXACT_RATE,
			}
		)
	return report


def readiness_warning(tool: str) -> str:
	"""Text for the policy lint when one-click apply is on for a tool whose shadow results do not support it. Empty when fine."""
	row = next((r for r in accuracy() if r["tool"] == tool), None)
	if row and row["ready"]:
		return ""
	if not row:
		return f"{tool}: one-click apply is on, but no shadow suggestions have been scored for it yet."
	return (
		f"{tool}: one-click apply is on, but only {row['scored']} suggestion(s) have been scored and {row['exact_rate']}% "
		f"matched exactly. Nila asks for at least {MIN_SCORED} scored and {int(MIN_EXACT_RATE * 100)}% exact."
	)
