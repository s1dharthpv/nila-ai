"""Starter checks for ERPNext. Read only, set based (one grouped query each), no per-row lookups.

Known limits, stated plainly:
- Credit limit uses the limit set on the Customer only. Customer-group and company-wide limits are not checked.
- Amounts in messages are shown in the document's own currency. The credit-limit sum converts to company currency.
- Every check skips cancelled documents (docstatus 1 only, drafts only where the check says so).
"""

import frappe
from frappe.query_builder.functions import Max, Sum
from frappe.utils import add_days, flt, nowdate
from pypika.terms import Case

from nila_ai.findings.registry import Hit, check

APP = "erpnext"
OPEN_STATUSES = ("Closed", "On Hold")


def _last_delivery_by_order() -> dict:
	"""Latest submitted delivery date per sales order, from delivery note items."""
	dn, item = frappe.qb.DocType("Delivery Note"), frappe.qb.DocType("Delivery Note Item")
	rows = (
		frappe.qb.from_(item)
		.join(dn)
		.on(dn.name == item.parent)
		.select(item.against_sales_order, Max(dn.posting_date).as_("last_delivery"))
		.where(
			(dn.docstatus == 1) & (item.against_sales_order.isnotnull()) & (item.against_sales_order != "")
		)
		.groupby(item.against_sales_order)
		.run(as_dict=True)
	)
	return {r.against_sales_order: r.last_delivery for r in rows}


def _qty_by_order() -> dict:
	"""Ordered, delivered and invoiced quantity per sales order. Returns are included, so they net off."""
	so_item = frappe.qb.DocType("Sales Order Item")
	ordered = (
		frappe.qb.from_(so_item)
		.select(so_item.parent, Sum(so_item.qty).as_("qty"), Sum(so_item.delivered_qty).as_("delivered"))
		.where(so_item.docstatus == 1)
		.groupby(so_item.parent)
		.run(as_dict=True)
	)
	si, si_item = frappe.qb.DocType("Sales Invoice"), frappe.qb.DocType("Sales Invoice Item")
	invoiced = (
		frappe.qb.from_(si_item)
		.join(si)
		.on(si.name == si_item.parent)
		.select(
			si_item.sales_order,
			Sum(si_item.qty).as_("qty"),
			Sum(Case().when(si.is_return == 0, si_item.qty).else_(0)).as_("gross"),
		)
		.where((si.docstatus == 1) & (si_item.sales_order.isnotnull()) & (si_item.sales_order != ""))
		.groupby(si_item.sales_order)
		.run(as_dict=True)
	)
	billed = {r.sales_order: (flt(r.qty), flt(r.gross)) for r in invoiced}
	return {
		r.parent: {
			"ordered": flt(r.qty),
			"delivered": flt(r.delivered),
			"billed": billed.get(r.parent, (0.0, 0.0))[0],  # net of returns
			"gross": billed.get(r.parent, (0.0, 0.0))[1],  # invoiced before any credit note
		}
		for r in ordered
	}


def _delivered_orders(days: int):
	"""Fully delivered, live sales orders whose last delivery is at least `days` old, with their quantities."""
	so = frappe.qb.DocType("Sales Order")
	orders = (
		frappe.qb.from_(so)
		.select(so.name, so.customer, so.currency, so.grand_total, so.per_billed)
		.where((so.docstatus == 1) & (so.per_delivered >= 100) & (so.status.notin(OPEN_STATUSES)))
		.run(as_dict=True)
	)
	if not orders:
		return
	last = _last_delivery_by_order()
	qty = _qty_by_order()
	cutoff = add_days(nowdate(), -days)
	for o in orders:
		when = last.get(o.name)
		if when and str(when) > cutoff:
			continue  # delivered recently: billing may simply not have happened yet
		yield o, qty.get(o.name, {"ordered": 0.0, "delivered": 0.0, "billed": 0.0, "gross": 0.0})


@check(
	"delivered_not_billed",
	"Delivered but not billed",
	"Sales orders fully delivered at least N days ago with nothing invoiced.",
	severity="High",
	threshold=3,
	requires_app=APP,
	read_doctypes=("Sales Order", "Sales Invoice"),
	fix_tool="fix_delivered_not_billed",
)
def delivered_not_billed(days):
	for o, q in _delivered_orders(days):
		if q["gross"] == 0:  # never invoiced. A fully credited invoice was a decision, not an omission
			yield Hit(
				"Sales Order",
				o.name,
				f"{o.name} ({o.customer}) is fully delivered but not billed. Order value {o.currency} {flt(o.grand_total):,.2f}.",
			)


@check(
	"billed_qty_differs",
	"Invoiced quantity differs from delivered",
	"Fully delivered orders where some quantity was invoiced but not the delivered quantity.",
	severity="Medium",
	threshold=3,
	requires_app=APP,
	read_doctypes=("Sales Order", "Sales Invoice"),
)
def billed_qty_differs(days):
	for o, q in _delivered_orders(days):
		if q["billed"] > 0 and abs(q["billed"] - q["delivered"]) > 0.0001:
			yield Hit(
				"Sales Order",
				o.name,
				f"{o.name} ({o.customer}) delivered {q['delivered']:g}, invoiced {q['billed']:g}.",
			)


@check(
	"overdue_invoice",
	"Overdue invoice",
	"Submitted invoices still unpaid more than N days past due. Returns are excluded, and so are customers whose net balance (credit notes included) is zero.",
	severity="High",
	threshold=30,
	requires_app=APP,
	read_doctypes=("Sales Invoice",),
)
def overdue_invoice(days):
	si = frappe.qb.DocType("Sales Invoice")
	rows = (
		frappe.qb.from_(si)
		.select(si.name, si.customer, si.currency, si.outstanding_amount, si.due_date)
		.where(
			(si.docstatus == 1)
			& (si.is_return == 0)
			& (si.outstanding_amount > 0)
			& (si.due_date < add_days(nowdate(), -days))
		)
		.run(as_dict=True)
	)
	if not rows:
		return
	# A credit note that was never reconciled leaves the original invoice showing as unpaid even though the
	# customer owes nothing. Skip customers whose net balance across all submitted invoices is zero or less.
	net = {
		r.customer: flt(r.net)
		for r in frappe.qb.from_(si)
		.select(si.customer, Sum(si.outstanding_amount * si.conversion_rate).as_("net"))
		.where(si.docstatus == 1)
		.groupby(si.customer)
		.run(as_dict=True)
	}
	for r in rows:
		if net.get(r.customer, 0) <= 0:
			continue
		yield Hit(
			"Sales Invoice",
			r.name,
			f"{r.name} ({r.customer}) owes {r.currency} {flt(r.outstanding_amount):,.2f}, due {r.due_date}.",
		)


def _credit_candidates() -> list:
	"""Customer and company pairs that could be over a limit: open submitted invoices, or sales orders not yet fully billed."""
	si = frappe.qb.DocType("Sales Invoice")
	so = frappe.qb.DocType("Sales Order")
	invoiced = (
		frappe.qb.from_(si)
		.select(si.customer, si.company)
		.where((si.docstatus == 1) & (si.outstanding_amount != 0))
		.groupby(si.customer, si.company)
		.run()
	)
	ordered = (
		frappe.qb.from_(so)
		.select(so.customer, so.company)
		.where((so.docstatus == 1) & (so.per_billed < 100) & (so.status.notin(OPEN_STATUSES)))
		.groupby(so.customer, so.company)
		.run()
	)
	return sorted(set(invoiced) | set(ordered))


@check(
	"over_credit_limit",
	"Customer over credit limit",
	"Customers whose balance exceeds their credit limit, by ERPNext's own rules: the limit from the Customer, then the Customer Group, then the Company, against the ledger balance plus open sales orders unless the check is bypassed.",
	severity="High",
	requires_app=APP,
	read_doctypes=("Customer", "Sales Invoice"),
)
def over_credit_limit(_days):
	from erpnext.selling.doctype.customer.customer import get_credit_limit_settings, get_customer_outstanding

	for customer, company in _credit_candidates():
		limit, bypass_orders = get_credit_limit_settings(customer, company)
		if not flt(limit):
			continue
		owed = flt(get_customer_outstanding(customer, company, ignore_outstanding_sales_order=bypass_orders))
		if owed > flt(limit):
			yield Hit(
				"Customer",
				customer,
				f"{customer} owes {owed:,.2f} against a credit limit of {flt(limit):,.2f} ({company}).",
			)


@check(
	"unallocated_payment",
	"Unallocated customer payment",
	"Submitted customer payments with money not allocated to any invoice, at least N days old.",
	severity="Low",
	threshold=1,
	requires_app=APP,
	read_doctypes=("Payment Entry",),
)
def unallocated_payment(days):
	pe = frappe.qb.DocType("Payment Entry")
	rows = (
		frappe.qb.from_(pe)
		.select(pe.name, pe.party, pe.paid_from_account_currency, pe.unallocated_amount)
		.where(
			(pe.docstatus == 1)
			& (pe.payment_type == "Receive")
			& (pe.party_type == "Customer")
			& (pe.unallocated_amount > 0)
			& (pe.posting_date <= add_days(nowdate(), -days))
		)
		.run(as_dict=True)
	)
	for r in rows:
		yield Hit(
			"Payment Entry", r.name, f"{r.name} ({r.party}) has {flt(r.unallocated_amount):,.2f} unallocated."
		)


@check(
	"negative_stock",
	"Negative stock",
	"Item and warehouse combinations whose stock balance is below zero.",
	severity="High",
	requires_app=APP,
	read_doctypes=("Bin",),
)
def negative_stock(_days):
	bin_ = frappe.qb.DocType("Bin")
	rows = (
		frappe.qb.from_(bin_)
		.select(bin_.name, bin_.item_code, bin_.warehouse, bin_.actual_qty)
		.where(bin_.actual_qty < 0)
		.run(as_dict=True)
	)
	for r in rows:
		yield Hit("Bin", r.name, f"{r.item_code} in {r.warehouse} is at {flt(r.actual_qty):g}.")


@check(
	"stale_draft_invoice",
	"Draft invoice left unsubmitted",
	"Sales invoices still in draft after N days.",
	severity="Low",
	threshold=14,
	requires_app=APP,
	read_doctypes=("Sales Invoice",),
)
def stale_draft_invoice(days):
	si = frappe.qb.DocType("Sales Invoice")
	rows = (
		frappe.qb.from_(si)
		.select(si.name, si.customer, si.currency, si.grand_total, si.modified)
		.where((si.docstatus == 0) & (si.modified < add_days(nowdate(), -days)))
		.run(as_dict=True)
	)
	for r in rows:
		yield Hit(
			"Sales Invoice",
			r.name,
			f"Draft {r.name} ({r.customer}, {r.currency} {flt(r.grand_total):,.2f}) was last touched {str(r.modified)[:10]}.",
		)


@check(
	"delivery_overdue",
	"Delivery past its date",
	"Sales orders that need a delivery note and are still undelivered more than N days after their delivery date.",
	severity="Medium",
	threshold=7,
	requires_app=APP,
	read_doctypes=("Sales Order",),
)
def delivery_overdue(days):
	so = frappe.qb.DocType("Sales Order")
	rows = (
		frappe.qb.from_(so)
		.select(so.name, so.customer, so.delivery_date, so.per_delivered)
		.where(
			(so.docstatus == 1)
			& (so.per_delivered < 100)
			& (so.skip_delivery_note == 0)
			& (so.status.notin(OPEN_STATUSES))
			& (so.delivery_date < add_days(nowdate(), -days))
		)
		.run(as_dict=True)
	)
	for r in rows:
		yield Hit(
			"Sales Order",
			r.name,
			f"{r.name} ({r.customer}) was due {r.delivery_date}, {flt(r.per_delivered):g}% delivered.",
		)
