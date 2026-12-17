import frappe

from nila_ai import settings
from nila_ai.findings.registry import sync_checks
from nila_ai.tools.registry import sync_registry


def after_install():
	after_migrate()


def after_migrate():
	settings.ensure_defaults()
	sync_registry()
	sync_checks()


def show_in_apps_screen() -> bool:
	"""The Nila AI tile is for administrators. Everyone else meets Nila through the orb."""
	return "System Manager" in frappe.get_roles()
