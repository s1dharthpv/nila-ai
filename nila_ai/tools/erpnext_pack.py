"""Tools for ERPNext data. Loaded only when erpnext is installed. All reads go through frappe.get_list."""

import copy

import frappe
from frappe.utils import add_days, flt, nowdate, strip_html_tags

from nila_ai.proposals import create_proposal
from nila_ai.tools.helpers import money, resolve, result
from nila_ai.tools.registry import DRAFT, NilaError, tool

APP = "erpnext"
LIMIT = {"type": "integer", "min": 1, "max": 50}


@tool(
	"sales_orders_open",
	"Open sales orders",
	"Submitted sales orders still to deliver or bill, optionally for one customer.",
	params={"customer": {"type": "string"}, "limit": LIMIT},
	requires_app=APP,
	reads=("Sales Order",),
)
def sales_orders_open(arguments: dict) -> dict:
	filters = [["docstatus", "=", 1], ["status", "in", ["To Deliver and Bill", "To Bill", "To Deliver"]]]
	if arguments.get("customer"):
		filters.append(["customer", "=", resolve("Customer", arguments["customer"], "customer_name")])
	rows = frappe.get_list(
		"Sales Order",
		filters=filters,
		fields=[
			"name",
			"customer",
			"transaction_date",
			"grand_total",
			"status",
			"per_delivered",
			"per_billed",
		],
		order_by="transaction_date desc",
		limit_page_length=arguments.get("limit", 20),
	)
	return result(f"{len(rows)} open sales order(s).", rows, "Sales Order", filters)


@tool(
	"sales_invoices_unpaid",
	"Unpaid sales invoices",
	"Unpaid sales invoices overdue by at least a number of days, optionally for one customer.",
	params={
		"customer": {"type": "string"},
		"min_days_overdue": {"type": "integer", "min": 0, "max": 3650},
		"limit": LIMIT,
	},
	requires_app=APP,
	reads=("Sales Invoice",),
)
def sales_invoices_unpaid(arguments: dict) -> dict:
	days = arguments.get("min_days_overdue", 1)
	filters = [
		["docstatus", "=", 1],
		["outstanding_amount", ">", 0],
		["due_date", "<=", add_days(nowdate(), -days)],
	]
	if arguments.get("customer"):
		filters.append(["customer", "=", resolve("Customer", arguments["customer"], "customer_name")])
	rows = frappe.get_list(
		"Sales Invoice",
		filters=filters,
		fields=["name", "customer", "due_date", "outstanding_amount"],
		order_by="due_date asc",
		limit_page_length=arguments.get("limit", 20),
	)
	total = sum(flt(r["outstanding_amount"]) for r in rows)
	return result(
		f"{len(rows)} invoice(s) overdue by {days}+ day(s), {money(total)} outstanding.",
		rows,
		"Sales Invoice",
		filters,
	)


@tool(
	"customer_outstanding",
	"Customer outstanding",
	"Total amount a customer owes across unpaid invoices.",
	params={"customer": {"type": "string"}},
	required=("customer",),
	requires_app=APP,
	reads=("Sales Invoice", "Customer"),
)
def customer_outstanding(arguments: dict) -> dict:
	customer = resolve("Customer", arguments["customer"], "customer_name")
	filters = [["docstatus", "=", 1], ["customer", "=", customer], ["outstanding_amount", ">", 0]]
	rows = frappe.get_list(
		"Sales Invoice",
		filters=filters,
		fields=["name", "due_date", "outstanding_amount"],
		limit_page_length=200,
	)
	total = sum(flt(r["outstanding_amount"]) for r in rows)
	return result(
		f"{customer} owes {money(total)} across {len(rows)} unpaid invoice(s).",
		rows,
		"Sales Invoice",
		filters,
	)


@tool(
	"stock_balance",
	"Stock balance",
	"Stock quantity of an item in each warehouse.",
	params={"item": {"type": "string"}},
	required=("item",),
	requires_app=APP,
	reads=("Bin",),
)
def stock_balance(arguments: dict) -> dict:
	item = resolve("Item", arguments["item"], "item_name")
	filters = [["item_code", "=", item]]
	rows = frappe.get_list(
		"Bin", filters=filters, fields=["warehouse", "actual_qty", "reserved_qty"], limit_page_length=50
	)
	total = sum(flt(r["actual_qty"]) for r in rows)
	return result(f"{item}: {total:g} in stock across {len(rows)} warehouse(s).", rows, "Bin", filters)


@tool(
	"quotations_open",
	"Open quotations",
	"Open quotations, optionally those expiring within a number of days.",
	params={
		"customer": {"type": "string"},
		"expiring_in_days": {"type": "integer", "min": 0, "max": 365},
		"limit": LIMIT,
	},
	requires_app=APP,
	reads=("Quotation",),
)
def quotations_open(arguments: dict) -> dict:
	filters = [["docstatus", "=", 1], ["status", "=", "Open"]]
	if arguments.get("expiring_in_days") is not None:
		filters.append(["valid_till", "<=", add_days(nowdate(), arguments["expiring_in_days"])])
	if arguments.get("customer"):
		filters.append(["party_name", "=", resolve("Customer", arguments["customer"], "customer_name")])
	rows = frappe.get_list(
		"Quotation",
		filters=filters,
		fields=["name", "party_name", "valid_till", "grand_total"],
		order_by="valid_till asc",
		limit_page_length=arguments.get("limit", 20),
	)
	return result(f"{len(rows)} open quotation(s).", rows, "Quotation", filters)


@tool(
	"work_orders_open",
	"Open work orders",
	"Work orders not started or in process.",
	params={"limit": LIMIT},
	requires_app=APP,
	reads=("Work Order",),
)
def work_orders_open(arguments: dict) -> dict:
	filters = [["docstatus", "=", 1], ["status", "in", ["Not Started", "In Process"]]]
	rows = frappe.get_list(
		"Work Order",
		filters=filters,
		fields=["name", "production_item", "qty", "produced_qty", "planned_end_date", "status"],
		order_by="planned_end_date asc",
		limit_page_length=arguments.get("limit", 20),
	)
	return result(f"{len(rows)} open work order(s).", rows, "Work Order", filters)


@tool(
	"payment_entries_unallocated",
	"Unallocated payments",
	"Customer payments received but not allocated to any invoice.",
	params={"limit": LIMIT},
	requires_app=APP,
	reads=("Payment Entry",),
)
def payment_entries_unallocated(arguments: dict) -> dict:
	filters = [["docstatus", "=", 1], ["payment_type", "=", "Receive"], ["unallocated_amount", ">", 0]]
	rows = frappe.get_list(
		"Payment Entry",
		filters=filters,
		fields=["name", "party", "posting_date", "unallocated_amount"],
		order_by="posting_date asc",
		limit_page_length=arguments.get("limit", 20),
	)
	total = sum(flt(r["unallocated_amount"]) for r in rows)
	return result(
		f"{len(rows)} unallocated payment(s), {money(total)} in total.", rows, "Payment Entry", filters
	)


@tool(
	"purchase_orders_pending",
	"Purchase orders pending receipt",
	"Purchase orders still to receive, optionally for one supplier.",
	params={"supplier": {"type": "string"}, "limit": LIMIT},
	requires_app=APP,
	reads=("Purchase Order",),
)
def purchase_orders_pending(arguments: dict) -> dict:
	filters = [["docstatus", "=", 1], ["status", "in", ["To Receive and Bill", "To Receive"]]]
	if arguments.get("supplier"):
		filters.append(["supplier", "=", resolve("Supplier", arguments["supplier"], "supplier_name")])
	rows = frappe.get_list(
		"Purchase Order",
		filters=filters,
		fields=["name", "supplier", "schedule_date", "grand_total", "per_received"],
		order_by="schedule_date asc",
		limit_page_length=arguments.get("limit", 20),
	)
	return result(f"{len(rows)} purchase order(s) pending receipt.", rows, "Purchase Order", filters)


@tool(
	"item_lookup",
	"Find items",
	"Search items by code or name.",
	params={"query": {"type": "string"}},
	required=("query",),
	requires_app=APP,
	reads=("Item",),
)
def item_lookup(arguments: dict) -> dict:
	like = f"%{arguments['query']}%"
	rows = frappe.get_list(
		"Item",
		or_filters=[["name", "like", like], ["item_name", "like", like]],
		fields=["name", "item_name", "item_group"],
		limit_page_length=10,
	)
	return result(f"{len(rows)} item(s) match.", rows, "Item", [["name or item_name", "like", like]])


def _dry_run_quotation(payload: dict):
	"""The document apply would create, with ERPNext's own validation, price list, pricing rules and totals run on it. Nothing is saved."""
	doc = frappe.get_doc(copy.deepcopy(payload))  # get_doc adds keys to the rows it is given
	doc._action = "save"
	doc.flags.in_insert = True
	try:
		doc.run_before_save_methods()
	except (frappe.ValidationError, frappe.PermissionError, frappe.DoesNotExistError) as e:
		raise NilaError(strip_html_tags(str(e))[:240] or "ERPNext would not accept this quotation.")
	finally:
		frappe.clear_messages()
	return doc


@tool(
	"draft_quotation",
	"Draft a quotation",
	"Stage a draft quotation for a customer, priced by ERPNext (price list and pricing rules). A person reviews and applies it. Nothing is saved until then.",
	risk=DRAFT,
	params={
		"customer": {"type": "string"},
		"item": {"type": "string"},
		"qty": {"type": "integer", "min": 1, "max": 100000},
		"rate": {"type": "number", "min": 0, "max": 100000000},
	},
	required=("customer", "item", "qty"),
	requires_app=APP,
	reads=("Customer", "Item"),
	creates=("Quotation",),
)
def draft_quotation(arguments: dict) -> dict:
	if not frappe.has_permission("Quotation", "create"):
		raise NilaError("You do not have permission to create Quotations.")
	customer = resolve("Customer", arguments["customer"], "customer_name")
	item = resolve("Item", arguments["item"], "item_name")
	asked = flt(arguments.get("rate"))
	payload = {
		"doctype": "Quotation",
		"quotation_to": "Customer",
		"party_name": customer,
		"order_type": "Sales",
		"transaction_date": nowdate(),
		"valid_till": add_days(nowdate(), 30),
		"items": [{"item_code": item, "qty": arguments["qty"], **({"rate": asked} if asked else {})}],
	}
	company = frappe.defaults.get_user_default("Company")
	if company:
		payload["company"] = company
	doc = _dry_run_quotation(payload)
	rate = flt(doc.items[0].rate)
	if asked and abs(rate - asked) > 0.005:
		raise NilaError(
			f"ERPNext prices {item} at {doc.currency} {rate:,.2f} for {customer}, from the price list or a pricing rule, "
			f"so a rate of {asked:g} cannot be set here. Change the price in ERPNext, or ask without a rate."
		)
	if not rate:
		# No price list price or rule applies, so ERPNext would quote 0. The item's own standard rate is the only price left.
		rate = flt(
			frappe.get_list(
				"Item", filters=[["name", "=", item]], fields=["standard_rate"], limit_page_length=1
			)[0]["standard_rate"]
		)
		if not rate:
			raise NilaError(
				f"{item} has no selling price for {customer}. Add an Item Price for it, or give the rate to use."
			)
	payload["items"] = [{"item_code": item, "qty": arguments["qty"], "rate": rate}]
	payload["currency"] = doc.currency
	if doc.selling_price_list:
		payload["selling_price_list"] = doc.selling_price_list
	final = _dry_run_quotation(
		payload
	)  # exactly what applying will build, so the read-back is what gets created
	if abs(flt(final.items[0].rate) - rate) > 0.005:
		raise NilaError(
			f"ERPNext would price {item} at {final.currency} {flt(final.items[0].rate):,.2f}, not {rate:,.2f}. Change the price in ERPNext first."
		)
	taxes = " including taxes" if flt(final.total_taxes_and_charges) else ""
	summary = (
		f"Quotation for {customer}: {arguments['qty']} x {item} at {final.currency} {money(rate)}, "
		f"total {final.currency} {money(final.grand_total)}{taxes}"
	)
	name = create_proposal("draft_quotation", payload, summary)
	out = result(f"Staged {name}: {summary}. Nothing is saved until you apply it.", [], "Nila Proposal")
	out["proposal"] = name
	return out


@tool(
	"fix_delivered_not_billed",
	"Draft the invoice for a delivered order",
	"Stage a draft sales invoice for a sales order that was delivered but not billed. A person reviews and applies it.",
	risk=DRAFT,
	params={"record": {"type": "string"}},
	required=("record",),
	requires_app=APP,
	reads=("Sales Order",),
	creates=("Sales Invoice",),
)
def fix_delivered_not_billed(arguments: dict) -> dict:
	if not frappe.has_permission("Sales Invoice", "create"):
		raise NilaError("You do not have permission to create Sales Invoices.")
	order = resolve("Sales Order", arguments["record"])
	payload = {"mapper": "sales_order_to_invoice", "source_name": order}
	summary = f"Draft Sales Invoice from {order}"
	name = create_proposal("fix_delivered_not_billed", payload, summary)
	out = result(f"Staged {name}: {summary}. Nothing is saved until you apply it.", [], "Nila Proposal")
	out["proposal"] = name
	return out
