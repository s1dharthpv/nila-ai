# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

"""Structure rules for how the app sits inside Frappe and ERPNext: DocType metadata, permissions, hooks, and a few guards that
keep the code base tidy. Static checks read the files; the integration checks use the real framework."""

import json
import pathlib
import unittest

import frappe
from frappe.tests import IntegrationTestCase

from nila_ai import proposals
from nila_ai.tests.test_phase1 import HAS_ERPNEXT, make_user

APP = pathlib.Path(__file__).resolve().parent.parent
DOCTYPES = {}
for path in sorted((APP / "nila_ai" / "doctype").glob("*/*.json")):
	data = json.loads(path.read_text())
	if data.get("doctype") == "DocType":
		DOCTYPES[data["name"]] = data

LOG_LIKE = ("Nila Log", "Nila Model Call", "Nila Voice Clip", "Nila Voice Confirmation", "Nila Proposal")
CONFIG = ("Nila Settings", "Nila Role Policy", "Nila Provider", "Nila Check", "Nila Tool")


class TestDocTypeMetadata(unittest.TestCase):
	def test_field_descriptions_stay_short(self):
		for name, dt in DOCTYPES.items():
			for f in dt["fields"]:
				self.assertLessEqual(
					len(f.get("description", "")), 90, f"{name}.{f['fieldname']} description is too long"
				)

	def test_configuration_doctypes_keep_a_change_history(self):
		for name in CONFIG:
			self.assertTrue(DOCTYPES[name].get("track_changes"), name)

	def test_records_named_by_a_key_cannot_be_renamed(self):
		for name, dt in DOCTYPES.items():
			if str(dt.get("autoname", "")).startswith(("field:", "hash")):
				self.assertFalse(dt.get("allow_rename"), name)

	def test_only_system_managers_get_any_access_to_logs_and_nobody_can_edit_them(self):
		for name in ("Nila Log", "Nila Model Call", "Nila Voice Clip", "Nila Voice Confirmation"):
			for perm in DOCTYPES[name]["permissions"]:
				self.assertIn(perm["role"], ("System Manager", "Nila Admin"), name)
				self.assertFalse(perm.get("write") or perm.get("create"), name)

	def test_desk_users_can_only_read_their_own_proposals(self):
		desk = [p for p in DOCTYPES["Nila Proposal"]["permissions"] if p["role"] == "Desk User"]
		self.assertEqual(len(desk), 1)
		allowed = {k for k, v in desk[0].items() if v == 1}
		self.assertEqual(allowed, {"read", "if_owner"})

	def test_the_log_tables_have_the_indexes_the_limits_and_lookups_use(self):
		def indexed(name):
			return {f["fieldname"] for f in DOCTYPES[name]["fields"] if f.get("search_index")}

		self.assertLessEqual({"user", "route"}, indexed("Nila Log"))
		self.assertLessEqual({"asked_by", "status"}, indexed("Nila Proposal"))


class TestHousekeepingRules(unittest.TestCase):
	def test_no_console_calls_in_the_apps_own_javascript(self):
		files = [*(APP / "public" / "js").glob("*.js"), *(APP / "nila_ai").rglob("*.js")]
		self.assertTrue(files)
		for path in files:
			self.assertNotIn("console.", path.read_text(), str(path.relative_to(APP)))

	def test_no_empty_generated_test_or_script_files_are_kept(self):
		"""Saving a DocType in developer mode regenerates an empty test file and an empty form script. They must not be committed."""
		for path in (APP / "nila_ai" / "doctype").glob("*/test_*.py"):
			self.assertIn(
				"def test_", path.read_text(), f"{path.relative_to(APP)} is an empty generated stub"
			)
		for path in (APP / "nila_ai" / "doctype").glob("*/*.js"):
			code = [
				l
				for l in path.read_text().splitlines()
				if l.strip() and not l.strip().startswith(("//", "/*", "*"))
			]
			self.assertTrue(code, f"{path.relative_to(APP)} is an empty generated stub")

	def test_the_orb_tells_assistive_technology_whether_its_panel_is_open(self):
		js = (APP / "public" / "js" / "nila_orb.bundle.js").read_text()
		self.assertIn('aria-expanded="false"', js)  # closed when it first appears
		open_ = js[js.index("\t\topen() {") : js.index("\t\tclose() {")]
		close = js[js.index("\t\tclose() {") : js.index("\t\taddMsg(")]
		self.assertIn('"aria-expanded", "true"', open_)
		self.assertIn('"aria-expanded", "false"', close)

	def test_the_orb_says_why_voice_cannot_work_in_brave_and_does_not_try(self):
		js = (APP / "public" / "js" / "nila_orb.bundle.js").read_text()
		self.assertIn("navigator.brave", js)
		start = js[js.index("\t\tstartListening() {") : js.index("\t\tstopListening() {")]
		guard = start.index("if (this.brave)")
		self.assertIn("BRAVE_VOICE", start[guard : guard + 120])
		# the refusal comes before any recogniser is created
		self.assertLess(guard, start.index("new this.SR()"))
		# a blocked speech service is explained, not reported as a generic failure
		self.assertIn("Brave", js[js.index("network:") : js.index("network:") + 220])

	def test_hooks_hold_no_scaffold_comments(self):
		comments = [
			line for line in (APP / "hooks.py").read_text().splitlines() if line.lstrip().startswith("#")
		]
		self.assertLessEqual(len(comments), 3)


class TestInsideFrappe(IntegrationTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_the_hooks_that_keep_nila_out_of_the_way_are_registered(self):
		self.assertLessEqual(
			{"Nila Finding", "Nila Proposal"}, set(frappe.get_hooks("ignore_links_on_delete"))
		)
		apps = frappe.get_hooks("add_to_apps_screen")
		self.assertEqual([a["name"] for a in apps if a["name"] == "nila_ai"], ["nila_ai"])

	def test_a_finding_does_not_stop_anyone_deleting_the_record_it_points_at(self):
		if not frappe.db.exists("Nila Check", "structure_test"):
			frappe.get_doc(
				{"doctype": "Nila Check", "check_key": "structure_test", "title": "Structure test"}
			).insert(ignore_permissions=True)
		todo = frappe.get_doc({"doctype": "ToDo", "description": "referenced by a finding"}).insert(
			ignore_permissions=True
		)
		frappe.get_doc(
			{
				"doctype": "Nila Finding",
				"finding_key": f"structure|ToDo|{todo.name}",
				"check": "structure_test",
				"ref_doctype": "ToDo",
				"ref_name": todo.name,
				"status": "Open",
				"severity": "Low",
				"message": "test",
			}
		).insert(ignore_permissions=True)
		frappe.delete_doc("ToDo", todo.name)
		self.assertFalse(frappe.db.exists("ToDo", todo.name))

	def test_a_person_reads_their_own_proposal_but_cannot_edit_delete_or_read_anyone_elses(self):
		mine = make_user("t.struct.a@example.com", ["Website Manager"])
		other = make_user("t.struct.b@example.com", ["Website Manager"])
		payload = {"doctype": "Quotation", "quotation_to": "Customer", "party_name": "x", "items": []}
		doc = frappe.get_doc(
			{
				"doctype": "Nila Proposal",
				"asked_by": mine,
				"status": "Pending",
				"tool": "draft_quotation",
				"target_doctype": "Quotation",
				"operation": "Create",
				"summary": "x",
				"payload": payload,
				"payload_hash": proposals.digest(payload),
			}
		)
		doc.flags.ignore_links = True  # Quotation only exists when ERPNext is installed
		doc.insert(ignore_permissions=True)
		doc.db_set("owner", mine)
		can = lambda ptype, user: frappe.has_permission("Nila Proposal", ptype, doc, user=user)  # noqa: E731
		self.assertTrue(can("read", mine))
		self.assertFalse(can("write", mine))
		self.assertFalse(can("delete", mine))
		self.assertFalse(can("read", other))


@unittest.skipUnless(HAS_ERPNEXT, "needs ERPNext")
class TestErpnextAlignment(unittest.TestCase):
	def test_the_late_delivery_check_can_tell_orders_that_need_no_delivery_note(self):
		self.assertTrue(frappe.get_meta("Sales Order").has_field("skip_delivery_note"))

	def test_the_credit_helpers_nila_relies_on_exist_in_this_erpnext(self):
		from erpnext.selling.doctype.customer import customer

		self.assertTrue(callable(customer.get_credit_limit_settings))
		self.assertTrue(callable(customer.get_customer_outstanding))
