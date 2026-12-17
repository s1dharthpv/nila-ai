"""Who may set Nila up. A System Manager always can. A Nila Admin can do the same without holding System Manager, so setup can be
delegated without handing over the whole site."""

import frappe

ADMIN_ROLES = ("System Manager", "Nila Admin")


def is_admin(user: str | None = None) -> bool:
	return bool(set(frappe.get_roles(user)) & set(ADMIN_ROLES))


def only_admin() -> None:
	frappe.only_for(list(ADMIN_ROLES))
