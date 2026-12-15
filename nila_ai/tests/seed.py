"""Demo data for the test suite: one company, a few items and customers, and one overdue invoice.

Run once on a fresh ERPNext test site (CI does this):
    bench --site test_site execute nila_ai.tests.seed.run

It is safe to run again: it does nothing if the data already exists. Synthetic data only.
"""

import frappe
from frappe.utils import add_days, getdate, nowdate

COMPANY = "Demo Traders"
ABBR = "DT"
ITEMS = [("Widget A", 1200), ("Widget B", 800), ("Gadget C", 450), ("Part D", 90)]
CUSTOMERS = ["Harbor Foods", "Blue Peak Traders", "Coastal Traders", "Maple Retail", "Sunrise Stores"]


def first_leaf(doctype):
	rows = frappe.get_all(doctype, filters={"is_group": 0}, pluck="name", limit=1)
	return rows[0] if rows else None


def setup_wizard():
	if frappe.is_setup_complete():
		return
	from frappe.desk.page.setup_wizard.setup_wizard import setup_complete

	today = getdate(nowdate())
	start_year = today.year if today.month >= 4 else today.year - 1
	setup_complete(
		{
			"language": "English",
			"country": "India",
			"timezone": "Asia/Kolkata",
			"currency": "INR",
			"full_name": "Demo Admin",
			"company_name": COMPANY,
			"company_abbr": ABBR,
			"chart_of_accounts": "Standard",
			"fy_start_date": f"{start_year}-04-01",
			"fy_end_date": f"{start_year + 1}-03-31",
			"bank_account": "Demo Bank",
		}
	)
	frappe.db.commit()
	frappe.clear_cache()


def make_masters():
	warehouse = f"Stores - {ABBR}"
	for code, rate in ITEMS:
		if not frappe.db.exists("Item", code):
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": code,
					"item_name": code,
					"item_group": first_leaf("Item Group"),
					"stock_uom": "Nos",
					"is_stock_item": 1,
					"standard_rate": rate,
					"valuation_rate": rate * 0.6,
				}
			).insert(ignore_permissions=True)
	for name in CUSTOMERS:
		if not frappe.db.exists("Customer", name):
			frappe.get_doc(
				{
					"doctype": "Customer",
					"customer_name": name,
					"customer_group": first_leaf("Customer Group"),
					"territory": first_leaf("Territory"),
				}
			).insert(ignore_permissions=True)
	receipt = frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": "Material Receipt",
			"company": COMPANY,
			"posting_date": add_days(nowdate(), -90),
			"set_posting_time": 1,
			"to_warehouse": warehouse,
			"items": [
				{"item_code": code, "qty": 500, "basic_rate": rate * 0.6, "t_warehouse": warehouse}
				for code, rate in ITEMS
			],
		}
	)
	receipt.insert(ignore_permissions=True)
	receipt.submit()


def so(customer, item, qty, rate, days_ago):
	"""A submitted sales order dated `days_ago` days back, due three days later."""
	day = add_days(nowdate(), -days_ago)
	doc = frappe.get_doc(
		{
			"doctype": "Sales Order",
			"customer": customer,
			"company": COMPANY,
			"transaction_date": day,
			"delivery_date": add_days(day, 3),
			"items": [{"item_code": item, "qty": qty, "rate": rate, "delivery_date": add_days(day, 3)}],
		}
	)
	doc.insert(ignore_permissions=True)
	doc.submit()
	return doc


def dn_from(order, days_ago):
	from erpnext.selling.doctype.sales_order.sales_order import make_delivery_note

	note = make_delivery_note(order.name)
	note.posting_date = add_days(nowdate(), -days_ago)
	note.set_posting_time = 1
	note.insert(ignore_permissions=True)
	note.submit()
	return note


def si_from_so(order, days_ago, qty=None):
	from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice

	invoice = make_sales_invoice(order.name)
	invoice.posting_date = add_days(nowdate(), -days_ago)
	invoice.set_posting_time = 1
	invoice.due_date = add_days(invoice.posting_date, 15)
	if qty is not None:
		invoice.items[0].qty = qty
	invoice.insert(ignore_permissions=True)
	invoice.submit()
	return invoice


def run():
	if frappe.db.exists("Customer", "Harbor Foods"):
		return "already seeded"
	setup_wizard()
	make_masters()
	order = so("Harbor Foods", "Widget A", 3, 1200, 60)
	dn_from(order, 55)
	si_from_so(order, 50)  # unpaid and overdue: gives the tests something to read
	frappe.db.commit()
	return "seeded"
