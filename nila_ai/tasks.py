"""Scheduled housekeeping."""

import frappe
from frappe.utils import add_days, now_datetime, nowdate

from nila_ai import settings


def daily():
	run_checks()
	expire_proposals()
	purge_logs()


def expire_proposals():
	table = frappe.qb.DocType("Nila Proposal")
	frappe.qb.update(table).set(table.status, "Expired").where(
		(table.status == "Pending") & (table.expires_on < now_datetime())
	).run()


def purge_logs():
	days = settings.get("log_retention_days")
	table = frappe.qb.DocType("Nila Log")
	frappe.qb.from_(table).delete().where(table.creation < add_days(nowdate(), -days)).run()
	calls = frappe.qb.DocType("Nila Model Call")
	frappe.qb.from_(calls).delete().where(calls.creation < add_days(nowdate(), -days)).run()


def run_checks():
	"""One bad check must not stop the others or the housekeeping that follows."""
	from nila_ai.findings import engine, notify

	try:
		results = engine.run_all()
		if any(r.get("new") for r in results):
			notify.nudge_users()
	except Exception:
		frappe.log_error(title="Nila checks run failed")
