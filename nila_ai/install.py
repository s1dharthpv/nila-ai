import frappe

from nila_ai import access, settings
from nila_ai.findings.registry import sync_checks
from nila_ai.tools.registry import sync_registry

WORKSPACE = "Nila AI"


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
	"""The Nila AI tile follows the workspace: whoever may open the Nila AI workspace sees the tile, and nobody else does.
	Giving a role access to the workspace is therefore enough; there is no second list to keep in step. Administrators always
	see it. A workspace with no roles is open to every desk user, as in Frappe."""
	if access.is_admin():
		return True
	roles = frappe.get_all("Has Role", filters={"parent": WORKSPACE, "parenttype": "Workspace"}, pluck="role")
	return not roles or bool(set(frappe.get_roles()) & set(roles))
