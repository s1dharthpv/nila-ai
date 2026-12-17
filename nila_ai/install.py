import frappe

from nila_ai import access, settings
from nila_ai.findings.registry import sync_checks
from nila_ai.tools.registry import sync_registry


def after_install():
	after_migrate()


def ensure_roles():
	"""The Nila Admin role is created from the DocType permissions on migrate; this covers a site where that did not run."""
	if not frappe.db.exists("Role", "Nila Admin"):
		frappe.get_doc({"doctype": "Role", "role_name": "Nila Admin", "desk_access": 1}).insert(
			ignore_permissions=True
		)


def after_migrate():
	ensure_roles()
	settings.ensure_defaults()
	sync_registry()
	sync_checks()


def show_in_apps_screen() -> bool:
	"""The Nila AI tile is for administrators. Everyone else meets Nila through the orb."""
	return access.is_admin()
