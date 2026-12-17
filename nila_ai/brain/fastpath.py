"""The fast path: plain rules that route common manager commands to a tool with no model call.

It is instant, free and predictable. Anything it cannot place returns None, which a later phase hands to a model.
"""

import re
from dataclasses import dataclass, field

import frappe
from frappe.query_builder.functions import Concat, IfNull, Length
from pypika import Order
from pypika.terms import ValueWrapper


@dataclass
class Route:
	tool: str | None = None
	args: dict = field(default_factory=dict)
	clarify: str | None = None
	partial: bool = False  # the text also matched a different command, so this answer covers only part of it


def find_entity(text: str, doctype: str, title_field: str) -> str | None:
	"""The longest record name or title (among those this user may read) that appears in the text.

	The database finds the records whose name or title occurs inside the text, so a site with many thousands of customers
	is searched in full, not just its first few hundred. Each candidate is then checked exactly, and for read permission."""
	if not frappe.has_permission(doctype, "read"):
		return None
	table = frappe.qb.DocType(doctype)
	title = table[title_field] if frappe.get_meta(doctype).has_field(title_field) else table.name
	pattern_title, pattern_name = Concat("%", title, "%"), Concat("%", table.name, "%")
	rows = (
		frappe.qb.from_(table)
		.select(table.name, title)
		.where(ValueWrapper(text).like(pattern_title) | ValueWrapper(text).like(pattern_name))
		.orderby(Length(IfNull(title, "")), order=Order.desc)
		.orderby(Length(table.name), order=Order.desc)
		.limit(25)
		.run()
	)
	lowered = text.lower()
	for name, title in rows:
		if any(key and key.lower() in lowered for key in (title, name)) and frappe.has_permission(
			doctype, "read", name
		):
			return name
	return None


def _days(t: str, default: int) -> int:
	m = re.search(r"(\d+)\s*(?:\+\s*)?days?", t)
	return int(m.group(1)) if m else default


def r_todos(t, raw):
	if re.search(r"\b(to-?dos?|approvals?|my tasks?|needs? me|what do i need)\b", t):
		return Route("my_todos")


_ONES = {
	w: i
	for i, w in enumerate(
		"zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
	)
}
_TENS = {
	w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())
}
_WORD = "|".join(sorted([*_ONES, *_TENS, "hundred", "dozen"], key=len, reverse=True))
# "three", "twenty-five", "one hundred and twenty", "a dozen": number words joined by spaces, hyphens or "and"
_PHRASE = rf"(?:{_WORD})(?:(?:[\s-]+|\s+and\s+)(?:{_WORD}))*"
_UNIT = r"(?:x|nos|units|pcs|pieces|of)?"


def words_to_int(phrase: str) -> int | None:
	"""'three' -> 3, 'twenty-five' -> 25, 'one hundred and twenty' -> 120, 'a dozen' -> 12. None if it is not a valid count
	('one two' and 'twenty twenty' are not numbers)."""
	total = current = 0
	last = None  # 'ones' 1-9, 'teen' 0 or 10-19, 'tens', 'hundred', 'dozen'
	for tok in re.split(r"[\s-]+", phrase.lower().strip()):
		if tok == "and" and last == "hundred":
			continue
		if tok == "a" and last is None:
			continue
		if tok in _ONES:
			kind = "ones" if 1 <= _ONES[tok] <= 9 else "teen"
			ok = last in (None, "hundred") or (kind == "ones" and last == "tens")
			if not ok:
				return None
			current += _ONES[tok]
		elif tok in _TENS:
			if last not in (None, "hundred"):
				return None
			kind = "tens"
			current += _TENS[tok]
		elif tok == "hundred":
			if last not in (None, "ones"):
				return None
			kind = "hundred"
			current = max(current, 1) * 100
		elif tok == "dozen":
			if last == "hundred":
				return None
			kind = "dozen"
			current = max(current, 1) * 12
			total, current = total + current, 0
			last = kind
			continue
		else:
			return None
		last = kind
	n = total + current
	return n if n > 0 else None


def quantity_in(t: str, title: str, drop: tuple = ()) -> int | None:
	"""The quantity in a typed or spoken request. Digits first, then number words. A number word is taken only beside the item's
	name, or else after the customer and item names are removed, so a name such as 'Three Rivers' is not read as a count."""
	title = (title or "").lower()
	if title:
		m = re.search(rf"(\d+)\s*{_UNIT}\s*{re.escape(title)}", t)
		if m:
			return int(m.group(1))
		m = re.search(rf"\b({_PHRASE})\s*{_UNIT}\s*{re.escape(title)}", t)
		if m and words_to_int(m.group(1)):
			return words_to_int(m.group(1))
	m = re.search(r"(\d+)", t)
	if m:
		return int(m.group(1))
	rest = t
	for name in sorted((d.lower() for d in (*drop, title) if d), key=len, reverse=True):
		rest = rest.replace(name, " ")
	for m in re.finditer(rf"\b({_PHRASE})\b", rest):
		n = words_to_int(m.group(1))
		if n:
			return n
	return None


def r_draft_quote(t, raw):
	if not re.search(r"\b(draft|create|make|prepare|raise)\b.*\b(quotation|quote)s?\b", t):
		return None
	customer = find_entity(raw, "Customer", "customer_name")
	item = find_entity(raw, "Item", "item_name")
	qty = None
	if item:
		title = frappe.db.get_value("Item", item, "item_name") or item
		names = tuple(
			n
			for n in (
				customer,
				frappe.db.get_value("Customer", customer, "customer_name") if customer else None,
			)
			if n
		)
		qty = quantity_in(t, title, names)
	missing = [
		label
		for label, value in (("a customer", customer), ("an item", item), ("a quantity", qty))
		if not value
	]
	if missing:
		return Route(
			clarify=f"To draft a quotation I need {', '.join(missing)}. For example: draft a quotation for <customer>, 10 <item>."
		)
	return Route("draft_quotation", {"customer": customer, "item": item, "qty": qty})


def r_outstanding(t, raw):
	if re.search(r"\b(owe|owes|owed|outstanding|balance|receivable)\b", t):
		customer = find_entity(raw, "Customer", "customer_name")
		if customer:
			return Route("customer_outstanding", {"customer": customer})


def r_overdue(t, raw):
	if re.search(r"\boverdue\b|\bunpaid\b", t):
		args = {"min_days_overdue": _days(t, 1)}
		customer = find_entity(raw, "Customer", "customer_name")
		if customer:
			args["customer"] = customer
		return Route("sales_invoices_unpaid", args)


def r_stock(t, raw):
	if re.search(r"\b(stock|inventory|on hand)\b", t):
		item = find_entity(raw, "Item", "item_name")
		if item:
			return Route("stock_balance", {"item": item})
		return Route(clarify="Which item do you want the stock of?")


def r_quotes(t, raw):
	if re.search(r"\bquotations?\b|\bquotes?\b", t):
		args = {}
		if "expir" in t:
			args["expiring_in_days"] = _days(t, 7)
		customer = find_entity(raw, "Customer", "customer_name")
		if customer:
			args["customer"] = customer
		return Route("quotations_open", args)


def r_work_orders(t, raw):
	if re.search(r"\bwork orders?\b|\bproduction orders?\b", t):
		return Route("work_orders_open")


def r_unallocated(t, raw):
	if re.search(r"unallocated|not allocated|unapplied", t):
		return Route("payment_entries_unallocated")


def r_purchase(t, raw):
	if re.search(r"\bpurchase orders?\b|\bpending receipts?\b|\bto receive\b", t):
		args = {}
		supplier = find_entity(raw, "Supplier", "supplier_name")
		if supplier:
			args["supplier"] = supplier
		return Route("purchase_orders_pending", args)


def r_sales_orders(t, raw):
	# Mismatch style questions about orders are findings, not a plain list. Leave them for later routing.
	if re.search(r"deliver|bill|mismatch|differ|credit limit", t):
		return None
	if re.search(r"\bsales orders?\b|\borders\b", t):
		args = {}
		customer = find_entity(raw, "Customer", "customer_name")
		if customer:
			args["customer"] = customer
		return Route("sales_orders_open", args)


def r_items(t, raw):
	m = re.search(r"\b(?:find|search|look ?up)\b.*?\bitems?\b\s*(?:called|named|for)?\s*(.+)", raw, re.I)
	if m and m.group(1).strip():
		return Route("item_lookup", {"query": m.group(1).strip(" ?.")})


RULES = [
	r_todos,
	r_draft_quote,
	r_outstanding,
	r_overdue,
	r_stock,
	r_unallocated,
	r_quotes,
	r_work_orders,
	r_purchase,
	r_sales_orders,
	r_items,
]


def route(text: str) -> Route | None:
	"""The first command that fits. If a different command also fits (a question with two parts), the route is marked
	partial so the caller can hand the whole question to a model instead of silently answering half of it."""
	t = text.lower().strip()
	matched = []
	for rule in RULES:
		found = rule(t, text)
		if found:
			matched.append((rule, found))
	if not matched:
		return None
	first = matched[0][1]
	rules = {rule for rule, _ in matched}
	# "draft a quotation" contains the word quotation, so it must not count as also asking to list quotations.
	if r_draft_quote in rules:
		matched = [(r, f) for r, f in matched if r is not r_quotes]
	tools = {f.tool for _, f in matched if f.tool}
	first.partial = len(tools) > 1
	return first
