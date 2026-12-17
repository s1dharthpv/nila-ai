# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

"""The Nila Admin role: it sets Nila up without being a System Manager, and nobody else can."""

import json
import pathlib

import frappe
from frappe.tests import IntegrationTestCase

from nila_ai import access, api, install, proposals
from nila_ai.tests.test_llm import make_provider
from nila_ai.tests.test_phase1 import make_policy, make_user

APP = pathlib.Path(__file__).resolve().parent.parent
FLAGS = ("read", "write", "create", "delete", "report", "export", "share", "print", "email", "if_owner")


class TestNilaAdminAccess(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(self.finish)
		self.admin = make_user("t.nilaadmin@example.com", ["Nila Admin"])
		self.plain = make_user("t.plain.admin@example.com", ["Website Manager"])
		self.saved = {
			f: frappe.db.get_single_value("Nila Settings", f)
			for f in ("enabled", "drafts_enabled", "llm_enabled")
		}

	def finish(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		for field, value in self.saved.items():
			frappe.db.set_single_value("Nila Settings", field, value)
		frappe.db.commit()
		frappe.clear_document_cache("Nila Settings", "Nila Settings")

	def as_user(self, user, fn, *args):
		frappe.set_user(user)
		try:
			return fn(*args)
		finally:
			frappe.set_user("Administrator")

	def test_the_role_exists_and_is_recognised_as_an_administrator(self):
		self.assertTrue(frappe.db.exists("Role", "Nila Admin"))
		frappe.set_user(self.admin)
		self.assertTrue(access.is_admin())
		frappe.set_user(self.plain)
		self.assertFalse(access.is_admin())

	def test_a_nila_admin_who_is_not_a_system_manager_can_add_enable_and_stop(self):
		self.assertNotIn("System Manager", frappe.get_roles(self.admin))
		self.assertIn("Groq", self.as_user(self.admin, api.provider_presets))
		added = self.as_user(self.admin, api.add_provider, "Groq", "some-model", "a-test-key")
		frappe.set_user(self.admin)
		try:
			self.assertEqual(api.enable_provider(added["name"])["enabled"], 1)
			self.assertEqual(api.emergency_stop()["enabled"], 0)
		finally:
			frappe.set_user("Administrator")

	def test_a_plain_user_cannot_do_any_of_it(self):
		make_provider("P1")
		for call in (
			(api.provider_presets,),
			(api.add_provider, "Groq", "m", "k"),
			(api.enable_provider, "P1"),
			(api.emergency_stop,),
			(api.test_provider, "P1"),
			(api.shadow_report,),
			(api.lint_policy, "Website Manager"),
		):
			with self.assertRaises(frappe.PermissionError, msg=call[0].__name__):
				self.as_user(self.plain, *call)

	def test_a_nila_admin_can_edit_settings_and_policies_but_not_the_audit_log(self):
		can = lambda doctype, ptype, user: frappe.has_permission(doctype, ptype, user=user)  # noqa: E731
		for doctype in ("Nila Settings", "Nila Role Policy", "Nila Provider", "Nila Check", "Nila Tool"):
			self.assertTrue(can(doctype, "write", self.admin), doctype)
			self.assertFalse(can(doctype, "write", self.plain), doctype)
		self.assertTrue(can("Nila Log", "read", self.admin))
		self.assertFalse(can("Nila Log", "write", self.admin))
		self.assertFalse(can("Nila Log", "read", self.plain))

	def test_a_nila_admin_can_reject_someone_elses_draft_and_a_plain_user_cannot(self):
		payload = {"doctype": "Quotation", "quotation_to": "Customer", "party_name": "x", "items": []}

		def staged():
			doc = frappe.get_doc(
				{
					"doctype": "Nila Proposal",
					"asked_by": self.plain,
					"status": "Pending",
					"tool": "draft_quotation",
					"target_doctype": "Quotation",
					"operation": "Create",
					"summary": "x",
					"payload": payload,
					"payload_hash": proposals.digest(payload),
				}
			)
			doc.flags.ignore_links = True
			return doc.insert(ignore_permissions=True).name

		other = make_user("t.other.reject@example.com", ["Website Manager"])
		with self.assertRaises(frappe.PermissionError):
			self.as_user(other, proposals.reject, staged())
		self.assertEqual(self.as_user(self.admin, proposals.reject, staged())["status"], "Rejected")

	def test_the_apps_screen_tile_is_for_administrators(self):
		self.assertTrue(self.as_user(self.admin, install.show_in_apps_screen))
		self.assertFalse(self.as_user(self.plain, install.show_in_apps_screen))

	def test_a_role_given_access_to_the_workspace_gets_the_tile(self):
		self.assertFalse(self.as_user(self.plain, install.show_in_apps_screen))
		workspace = frappe.get_doc("Workspace", install.WORKSPACE)
		workspace.append("roles", {"role": "Website Manager"})
		workspace.save(ignore_permissions=True)
		self.assertTrue(self.as_user(self.plain, install.show_in_apps_screen))
		other = make_user("t.other.tile@example.com", ["Translator"])
		self.assertFalse(self.as_user(other, install.show_in_apps_screen))

	def test_a_workspace_with_no_roles_is_open_to_every_desk_user(self):
		frappe.db.delete("Has Role", {"parent": install.WORKSPACE, "parenttype": "Workspace"})
		self.assertTrue(self.as_user(self.plain, install.show_in_apps_screen))

	def test_the_role_is_created_by_install_if_it_is_missing(self):
		frappe.delete_doc("Role", "Nila Admin", force=True, ignore_permissions=True)
		install.ensure_roles()
		self.assertTrue(frappe.db.exists("Role", "Nila Admin"))


class TestNilaAdminDefinition(IntegrationTestCase):
	def test_every_doctype_that_a_system_manager_can_use_gives_nila_admin_the_same_access(self):
		checked = 0
		for path in sorted((APP / "nila_ai" / "doctype").glob("*/*.json")):
			dt = json.loads(path.read_text())
			if dt.get("doctype") != "DocType" or dt.get("istable"):
				continue
			by_role = {p["role"]: p for p in dt.get("permissions", [])}
			self.assertIn("Nila Admin", by_role, dt["name"])
			for flag in FLAGS:
				self.assertEqual(
					bool(by_role["System Manager"].get(flag)),
					bool(by_role["Nila Admin"].get(flag)),
					f"{dt['name']} {flag}",
				)
			checked += 1
		self.assertGreaterEqual(checked, 10)

	def test_the_report_and_workspace_are_open_to_nila_admin(self):
		report = json.loads(
			(APP / "nila_ai" / "report" / "nila_shadow_accuracy" / "nila_shadow_accuracy.json").read_text()
		)
		self.assertIn("Nila Admin", [r["role"] for r in report["roles"]])
		workspace = json.loads((APP / "nila_ai" / "workspace" / "nila_ai" / "nila_ai.json").read_text())
		self.assertIn("Nila Admin", [r["role"] for r in workspace["roles"]])

	def test_no_code_outside_the_access_module_checks_for_system_manager_directly(self):
		for path in APP.rglob("*.py"):
			if "tests" in path.parts or path.name == "access.py":
				continue
			self.assertNotIn('"System Manager"', path.read_text(), str(path.relative_to(APP)))
