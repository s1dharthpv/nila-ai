# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

"""Real ERPNext documents instead of stand-ins: invoices with payment terms and real payments, a second currency, a second company.

Each test builds what it needs, checks Nila against ERPNext's own behaviour, and rolls everything back."""

import re
import unittest

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, nowdate

from nila_ai import api
from nila_ai.findings import checks
from nila_ai.findings.registry import sync_checks
from nila_ai.tests.test_phase1 import HAS_ERPNEXT, make_policy, make_user, set_enabled
from nila_ai.tools.registry import get_tool, sync_registry, validate_args

COMPANY = "Demo Traders"
READY = HAS_ERPNEXT and frappe.db.exists("Company", COMPANY) and frappe.db.exists("Item", "Part D")


def service_item():
	if not frappe.db.exists("Item", "T Real Service"):
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": "T Real Service",
				"item_name": "T Real Service",
				"item_group": frappe.db.get_value("Item", "Part D", "item_group"),
				"stock_uom": "Nos",
				"is_stock_item": 0,
			}
		).insert(ignore_permissions=True)
	return "T Real Service"


def new_customer(name):
	if not frappe.db.exists("Customer", name):
		frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": name,
				"customer_group": frappe.db.get_value("Customer", "Harbor Foods", "customer_group"),
				"territory": frappe.db.get_value("Customer", "Harbor Foods", "territory"),
			}
		).insert(ignore_permissions=True)
	return name


def invoice(customer, company=COMPANY, posted_days_ago=0, rate=1000, template=None, paid_fraction=0):
	doc = {
		"doctype": "Sales Invoice",
		"customer": customer,
		"company": company,
		"set_posting_time": 1,
		"posting_date": add_days(nowdate(), -posted_days_ago),
		"items": [{"item_code": service_item(), "qty": 1, "rate": rate}],
	}
	if template:
		doc["payment_terms_template"] = template
	else:
		doc["due_date"] = add_days(nowdate(), -posted_days_ago + 15)
	si = frappe.get_doc(doc).insert(ignore_permissions=True)
	si.submit()
	if paid_fraction:
		from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

		pe = get_payment_entry("Sales Invoice", si.name, party_amount=rate * paid_fraction)
		pe.paid_to = frappe.db.get_value("Company", company, "default_cash_account") or frappe.db.get_value(
			"Company", company, "default_bank_account"
		)
		pe.reference_no, pe.reference_date = "TREAL", nowdate()
		pe.insert(ignore_permissions=True)
		pe.submit()
	return frappe.get_doc("Sales Invoice", si.name)


@unittest.skipUnless(READY, "needs the Demo Traders dev data")
class RealDocuments(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		set_enabled(1)
		self.addCleanup(self.finish)

	def finish(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()


class TestInvoicesWithPaymentTerms(RealDocuments):
	def setUp(self):
		super().setUp()
		for name, portion, days in (("T Real Advance", 40, 15), ("T Real Balance", 60, 45)):
			if not frappe.db.exists("Payment Term", name):
				frappe.get_doc(
					{
						"doctype": "Payment Term",
						"payment_term_name": name,
						"invoice_portion": portion,
						"credit_days": days,
						"due_date_based_on": "Day(s) after invoice date",
					}
				).insert(ignore_permissions=True)
		if not frappe.db.exists("Payment Terms Template", "T Real 40-60"):
			frappe.get_doc(
				{
					"doctype": "Payment Terms Template",
					"template_name": "T Real 40-60",
					"terms": [
						{
							"payment_term": "T Real Advance",
							"invoice_portion": 40,
							"credit_days": 15,
							"due_date_based_on": "Day(s) after invoice date",
						},
						{
							"payment_term": "T Real Balance",
							"invoice_portion": 60,
							"credit_days": 45,
							"due_date_based_on": "Day(s) after invoice date",
						},
					],
				}
			).insert(ignore_permissions=True)
		self.customer = new_customer("T Real Terms Customer")

	def flagged(self, inv, days=0):
		return inv.name in {h.ref_name for h in checks.overdue_invoice(days)}

	def erpnext_says(self, inv):
		from erpnext.accounts.doctype.sales_invoice.sales_invoice import (
			get_total_in_party_account_currency,
			is_overdue,
		)

		return bool(is_overdue(inv, get_total_in_party_account_currency(inv)))

	def build(self, posted, paid):
		inv = invoice(self.customer, posted_days_ago=posted, template="T Real 40-60", paid_fraction=paid)
		self.assertEqual(len(inv.payment_schedule), 2)
		return inv

	def test_nila_agrees_with_erpnext_on_real_two_term_invoices_with_real_payments(self):
		for posted, paid in ((60, 0), (60, 0.4), (30, 0), (30, 0.4), (30, 0.3), (5, 0)):
			inv = self.build(posted, paid)
			self.assertEqual(
				self.flagged(inv), self.erpnext_says(inv), f"posted {posted} days ago, {paid:.0%} paid"
			)

	def test_an_invoice_whose_first_term_is_late_is_overdue_although_its_last_due_date_is_in_the_future(self):
		inv = self.build(30, 0)  # the 40% term fell due 15 days ago, the 60% term is due in 15 days
		self.assertGreater(str(inv.due_date), nowdate())
		self.assertTrue(self.flagged(inv))

	def test_paying_the_first_term_in_full_clears_it_until_the_second_falls_due(self):
		self.assertFalse(self.flagged(self.build(30, 0.4)))
		self.assertTrue(self.flagged(self.build(30, 0.3)))

	def test_the_days_threshold_counts_from_each_terms_own_due_date(self):
		inv = self.build(30, 0)  # first term is 15 days late
		self.assertTrue(self.flagged(inv, 10))
		self.assertFalse(self.flagged(inv, 20))


@unittest.skipUnless(READY, "needs the Demo Traders dev data")
class TestQuotationInAnotherCurrency(RealDocuments):
	def setUp(self):
		super().setUp()
		self.company_currency = frappe.db.get_value("Company", COMPANY, "default_currency")
		self.foreign = "USD" if self.company_currency != "USD" else "EUR"
		frappe.db.set_value("Currency", self.foreign, "enabled", 1)
		frappe.get_doc(
			{
				"doctype": "Currency Exchange",
				"date": nowdate(),
				"from_currency": self.foreign,
				"to_currency": self.company_currency,
				"exchange_rate": 83,
				"for_selling": 1,
				"for_buying": 1,
			}
		).insert(ignore_permissions=True)
		frappe.get_doc(
			{
				"doctype": "Price List",
				"price_list_name": "T Real Foreign",
				"selling": 1,
				"currency": self.foreign,
			}
		).insert(ignore_permissions=True)
		frappe.get_doc(
			{
				"doctype": "Item Price",
				"item_code": "Part D",
				"price_list": "T Real Foreign",
				"price_list_rate": 1.2,
				"selling": 1,
			}
		).insert(ignore_permissions=True)
		self.customer = new_customer("T Real Foreign Customer")
		frappe.db.set_value(
			"Customer",
			self.customer,
			{"default_price_list": "T Real Foreign", "default_currency": self.foreign},
		)
		self.user = make_user("t.real.sales@example.com", ["Sales Manager", "Sales User"])
		for role in ("Desk User", "All"):
			frappe.db.delete("Nila Role Policy", {"role": role})
		make_policy("Sales Manager", ["draft_quotation"], mode="Draft")
		sync_registry()

	def test_a_foreign_currency_customer_is_quoted_in_that_currency_and_the_applied_total_matches(self):
		frappe.set_user(self.user)
		try:
			staged = get_tool("draft_quotation").handler(
				validate_args(
					get_tool("draft_quotation"), {"customer": self.customer, "item": "Part D", "qty": 3}
				)
			)
			quotation = frappe.get_doc("Quotation", api.apply_proposal(staged["proposal"])["name"])
		finally:
			frappe.set_user("Administrator")
		self.assertIn(f"{self.foreign} 1.20", staged["text"])
		said = flt(re.search(rf"total {self.foreign} ([\d,]+\.\d\d)", staged["text"]).group(1))
		self.assertEqual(quotation.currency, self.foreign)
		self.assertEqual(flt(quotation.grand_total, 2), said)
		self.assertEqual(flt(quotation.grand_total, 2), 3.6)
		self.assertEqual(flt(quotation.conversion_rate), 83)
		self.assertEqual(flt(quotation.base_grand_total, 2), 298.8)


@unittest.skipUnless(READY, "needs the Demo Traders dev data")
class TestASecondCompany(RealDocuments):
	def setUp(self):
		super().setUp()
		self.second = "T Real Second Co"
		frappe.get_doc(
			{
				"doctype": "Company",
				"company_name": self.second,
				"abbr": "TRSC",
				"default_currency": "INR",
				"country": "India",
			}
		).insert(ignore_permissions=True)
		sync_checks()
		sync_registry()

	def credit_hits(self, customer):
		return [h.message for h in checks.over_credit_limit(0) if h.ref_name == customer]

	def limits(self, customer, first, second):
		"""Set the limits. ERPNext refuses to save a limit below the current balance, so a limit that has fallen below it
		(a limit that was lowered, or a balance that grew past it) is set on the rows directly."""
		if not frappe.db.exists("Customer Credit Limit", {"parent": customer}):
			frappe.get_doc("Customer", customer).update(
				{
					"credit_limits": [
						{"company": COMPANY, "credit_limit": 10**7},
						{"company": self.second, "credit_limit": 10**7},
					]
				}
			).save(ignore_permissions=True)
		for company, value in ((COMPANY, first), (self.second, second)):
			frappe.db.set_value(
				"Customer Credit Limit", {"parent": customer, "company": company}, "credit_limit", value
			)

	def test_a_credit_limit_applies_to_the_company_it_was_set_for(self):
		customer = new_customer("T Real Credit Customer")
		invoice(customer, COMPANY, rate=5000)
		invoice(customer, self.second, rate=5000)
		self.limits(customer, 1000, 100000)  # over the limit in the first company only
		hits = self.credit_hits(customer)
		self.assertEqual(len(hits), 1)
		self.assertIn(f"({COMPANY})", hits[0])
		self.limits(customer, 100000, 1000)  # now the other way round
		hits = self.credit_hits(customer)
		self.assertEqual(len(hits), 1)
		self.assertIn(f"({self.second})", hits[0])
		self.limits(customer, 100000, 100000)
		self.assertEqual(self.credit_hits(customer), [])

	def test_a_person_limited_to_one_company_sees_only_that_companys_findings(self):
		from nila_ai.findings import engine

		customer = new_customer("T Real Visibility Customer")
		mine = invoice(customer, COMPANY, posted_days_ago=60)
		theirs = invoice(customer, self.second, posted_days_ago=60)
		user = make_user("t.real.company@example.com", ["Accounts Manager", "Accounts User"])
		make_policy("Accounts Manager", ["my_todos"])
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": user,
				"allow": "Company",
				"for_value": COMPANY,
				"apply_to_all_doctypes": 1,
			}
		).insert(ignore_permissions=True)
		for inv in (mine, theirs):
			frappe.get_doc(
				{
					"doctype": "Nila Finding",
					"finding_key": f"real|{inv.name}",
					"check": "overdue_invoice",
					"ref_doctype": "Sales Invoice",
					"ref_name": inv.name,
					"status": "Open",
					"severity": "High",
					"message": f"{inv.name} overdue",
				}
			).insert(ignore_permissions=True)
		visible = {r["ref_name"] for r in engine.visible_to(user) if r["check"] == "overdue_invoice"}
		self.assertIn(mine.name, visible)
		self.assertNotIn(theirs.name, visible)

	def test_a_drafted_quotation_belongs_to_the_company_the_person_works_in(self):
		user = make_user("t.real.second@example.com", ["Sales Manager", "Sales User"])
		for role in ("Desk User", "All"):
			frappe.db.delete("Nila Role Policy", {"role": role})
		make_policy("Sales Manager", ["draft_quotation"], mode="Draft")
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": user,
				"allow": "Company",
				"for_value": self.second,
				"is_default": 1,
				"apply_to_all_doctypes": 1,
			}
		).insert(ignore_permissions=True)
		frappe.clear_cache(user=user)
		frappe.set_user(user)
		try:
			staged = get_tool("draft_quotation").handler(
				validate_args(
					get_tool("draft_quotation"), {"customer": "Harbor Foods", "item": "Part D", "qty": 2}
				)
			)
			payload = frappe.parse_json(frappe.db.get_value("Nila Proposal", staged["proposal"], "payload"))
			quotation = frappe.get_doc("Quotation", api.apply_proposal(staged["proposal"])["name"])
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(payload["company"], self.second)
		self.assertEqual(quotation.company, self.second)
