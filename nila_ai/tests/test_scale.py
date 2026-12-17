# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

"""Behaviour that only shows up on a site with many records."""

import unittest

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import now

from nila_ai.brain import fastpath
from nila_ai.tests.test_phase1 import HAS_ERPNEXT, make_user


def add_customer(name, group, territory):
	frappe.get_doc(
		{
			"doctype": "Customer",
			"name": name,
			"customer_name": name,
			"customer_group": group,
			"territory": territory,
			"customer_type": "Company",
			"creation": now(),
			"modified": now(),
			"owner": "Administrator",
			"modified_by": "Administrator",
		}
	).db_insert()


@unittest.skipUnless(HAS_ERPNEXT, "needs ERPNext")
class TestNamesBeyondTheFirstFiveHundred(IntegrationTestCase):
	"""The fast path used to look at only the first 500 customers, so everyone after that could not be named in a command."""

	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(self.finish)
		group = frappe.db.get_value("Customer", {"disabled": 0}, "customer_group")
		territory = frappe.db.get_value("Customer", {"disabled": 0}, "territory")
		add_customer("Zz Oldest Quill Traders", group, territory)  # created first, so it is also the oldest
		for i in range(520):
			add_customer(f"Zz Filler {i:04d}", group, territory)

	def finish(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_a_customer_past_the_first_five_hundred_is_found_by_name(self):
		self.assertEqual(
			fastpath.find_entity("how much does Zz Oldest Quill Traders owe us", "Customer", "customer_name"),
			"Zz Oldest Quill Traders",
		)

	def test_the_longest_matching_name_wins(self):
		add_customer("Zz Oldest", "All Customer Groups", "All Territories")
		self.assertEqual(
			fastpath.find_entity("balance of Zz Oldest Quill Traders", "Customer", "customer_name"),
			"Zz Oldest Quill Traders",
		)

	def test_a_name_that_is_not_in_the_text_is_not_found(self):
		self.assertIsNone(fastpath.find_entity("how much does nobody owe us", "Customer", "customer_name"))

	def test_a_customer_the_person_may_not_read_is_not_revealed(self):
		user = make_user("t.scale.restricted@example.com", ["Sales User"])
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": user,
				"allow": "Customer",
				"for_value": "Zz Filler 0001",
				"apply_to_all_doctypes": 1,
			}
		).insert(ignore_permissions=True)
		frappe.set_user(user)
		try:
			self.assertIsNone(
				fastpath.find_entity(
					"how much does Zz Oldest Quill Traders owe us", "Customer", "customer_name"
				)
			)
			self.assertEqual(
				fastpath.find_entity("how much does Zz Filler 0001 owe us", "Customer", "customer_name"),
				"Zz Filler 0001",
			)
		finally:
			frappe.set_user("Administrator")

	def test_names_with_wildcard_characters_do_not_match_everything(self):
		group = frappe.db.get_value("Customer", {"disabled": 0}, "customer_group")
		territory = frappe.db.get_value("Customer", {"disabled": 0}, "territory")
		add_customer("100%_Real", group, territory)
		self.assertIsNone(fastpath.find_entity("how much does Acme owe us", "Customer", "customer_name"))
		self.assertEqual(
			fastpath.find_entity("balance of 100%_Real", "Customer", "customer_name"), "100%_Real"
		)
