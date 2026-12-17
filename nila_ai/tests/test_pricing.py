# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

"""Quotation drafts are priced by ERPNext (price list and pricing rules), and what is read back is what gets created.

Each test stages a draft, applies it as the person who asked, and compares the real Quotation with what Nila said."""

import re
import unittest

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt

from nila_ai import api
from nila_ai.tests.test_phase1 import HAS_ERPNEXT, make_policy, make_user, set_enabled
from nila_ai.tools.registry import NilaError, get_tool, validate_args

CUSTOMER = "Harbor Foods"
ITEM = "Part D"


@unittest.skipUnless(
	HAS_ERPNEXT and frappe.db.exists("Company", "Demo Traders") and frappe.db.exists("Item", ITEM),
	"needs the Demo Traders dev data",
)
class TestQuotationPricing(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		set_enabled(1)
		self.addCleanup(self.finish)
		self.company = frappe.db.get_single_value("Global Defaults", "default_company")
		self.currency = frappe.db.get_value("Company", self.company, "default_currency")
		self.standard = flt(frappe.db.get_value("Item", ITEM, "standard_rate"))
		self.user = make_user("t.price.sales@example.com", ["Sales Manager", "Sales User"])
		for role in ("Desk User", "All"):
			frappe.db.delete("Nila Role Policy", {"role": role})
		make_policy("Sales Manager", ["draft_quotation"], mode="Draft")
		frappe.db.set_single_value("Selling Settings", "selling_price_list", "")
		frappe.db.set_value("Customer", CUSTOMER, "default_price_list", "")

	def finish(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def price_list(self, rate):
		"""A selling price list of its own, with one price for the item, set as the customer's default."""
		if not frappe.db.exists("Price List", "T Nila Price List"):
			frappe.get_doc(
				{
					"doctype": "Price List",
					"price_list_name": "T Nila Price List",
					"selling": 1,
					"currency": self.currency,
				}
			).insert(ignore_permissions=True)
		frappe.get_doc(
			{
				"doctype": "Item Price",
				"item_code": ITEM,
				"price_list": "T Nila Price List",
				"price_list_rate": rate,
				"selling": 1,
			}
		).insert(ignore_permissions=True)
		frappe.db.set_value("Customer", CUSTOMER, "default_price_list", "T Nila Price List")

	def pricing_rule(self, percent):
		frappe.get_doc(
			{
				"doctype": "Pricing Rule",
				"title": "T Nila ten percent",
				"apply_on": "Item Code",
				"items": [{"item_code": ITEM}],
				"price_or_product_discount": "Price",
				"rate_or_discount": "Discount Percentage",
				"discount_percentage": percent,
				"selling": 1,
				"company": self.company,
			}
		).insert(ignore_permissions=True)

	def stage(self, qty=3, rate=None, customer=CUSTOMER, item=ITEM):
		args = {"customer": customer, "item": item, "qty": qty}
		if rate is not None:
			args["rate"] = rate
		frappe.set_user(self.user)
		try:
			return get_tool("draft_quotation").handler(validate_args(get_tool("draft_quotation"), args))
		finally:
			frappe.set_user("Administrator")

	def apply(self, proposal):
		frappe.set_user(self.user)
		try:
			return frappe.get_doc("Quotation", api.apply_proposal(proposal)["name"])
		finally:
			frappe.set_user("Administrator")

	def said_total(self, staged):
		return flt(re.search(r"total [A-Z]{3} ([\d,]+\.\d\d)", staged["text"]).group(1).replace(",", ""))

	def test_with_no_price_list_the_items_standard_rate_is_used_and_the_read_back_matches(self):
		staged = self.stage(3)
		self.assertIn(f"{self.currency} {self.standard:,.2f}", staged["text"])
		quotation = self.apply(staged["proposal"])
		self.assertEqual(flt(quotation.items[0].rate), self.standard)
		self.assertEqual(flt(quotation.grand_total), self.said_total(staged))

	def test_a_price_on_the_customers_price_list_beats_the_standard_rate(self):
		self.price_list(77)
		staged = self.stage(3)
		self.assertIn("77.00", staged["text"])
		payload = frappe.parse_json(frappe.db.get_value("Nila Proposal", staged["proposal"], "payload"))
		self.assertEqual(
			(payload["selling_price_list"], payload["currency"]), ("T Nila Price List", self.currency)
		)
		quotation = self.apply(staged["proposal"])
		self.assertEqual(flt(quotation.items[0].rate), 77)
		self.assertEqual(quotation.selling_price_list, "T Nila Price List")
		self.assertEqual(flt(quotation.grand_total), self.said_total(staged))

	def test_a_pricing_rule_discount_is_in_the_staged_price_and_in_the_created_quotation(self):
		self.price_list(77)
		self.pricing_rule(10)
		staged = self.stage(3)
		self.assertIn("69.30", staged["text"])
		quotation = self.apply(staged["proposal"])
		self.assertEqual(flt(quotation.items[0].rate, 2), 69.3)
		self.assertEqual(flt(quotation.grand_total), self.said_total(staged))

	def test_a_rate_the_person_asks_for_is_used_when_nothing_in_erpnext_overrides_it(self):
		staged = self.stage(3, rate=95)
		quotation = self.apply(staged["proposal"])
		self.assertEqual(flt(quotation.items[0].rate), 95)
		self.assertEqual(flt(quotation.grand_total), self.said_total(staged))

	def test_a_rate_that_a_pricing_rule_would_override_is_refused_instead_of_misread(self):
		self.price_list(77)
		self.pricing_rule(10)
		before = frappe.db.count("Nila Proposal")
		with self.assertRaises(NilaError) as caught:
			self.stage(3, rate=95)
		self.assertIn("69.30", str(caught.exception))
		self.assertIn("cannot be set here", str(caught.exception))
		self.assertEqual(frappe.db.count("Nila Proposal"), before)

	def test_an_item_with_no_price_anywhere_is_never_staged_at_zero(self):
		group = frappe.db.get_value("Item", ITEM, "item_group")
		if not frappe.db.exists("Item", "T No Price Item"):
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": "T No Price Item",
					"item_name": "T No Price Item",
					"item_group": group,
					"stock_uom": "Nos",
					"is_stock_item": 0,
					"standard_rate": 0,
				}
			).insert(ignore_permissions=True)
		before = frappe.db.count("Nila Proposal")
		with self.assertRaises(NilaError) as caught:
			self.stage(1, item="T No Price Item")
		self.assertIn("no selling price", str(caught.exception))
		self.assertEqual(frappe.db.count("Nila Proposal"), before)

	def test_a_fractional_rate_is_accepted(self):
		self.assertEqual(
			validate_args(
				get_tool("draft_quotation"), {"customer": "a", "item": "b", "qty": 1, "rate": "95.5"}
			)["rate"],
			95.5,
		)
		with self.assertRaises(NilaError):
			validate_args(
				get_tool("draft_quotation"), {"customer": "a", "item": "b", "qty": 1, "rate": "lots"}
			)

	def test_a_spoken_read_back_states_the_total_once(self):
		from nila_ai import voice

		text = voice.readback_text(
			{"items": [{"qty": 3, "rate": 90}]},
			f"Quotation for X: 3 x Y at {self.currency} 90.00, total {self.currency} 270.00",
		)
		self.assertEqual(text.lower().count("total"), 1)
