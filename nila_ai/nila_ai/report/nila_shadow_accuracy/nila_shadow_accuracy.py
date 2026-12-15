# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

import frappe
from frappe import _

from nila_ai import shadow


def execute(filters=None):
	frappe.only_for("System Manager")
	columns = [
		{"fieldname": "tool", "label": _("Draft tool"), "fieldtype": "Data", "width": 220},
		{"fieldname": "scored", "label": _("Scored"), "fieldtype": "Int", "width": 90},
		{"fieldname": "exact", "label": _("Exact"), "fieldtype": "Int", "width": 90},
		{"fieldname": "partial", "label": _("Partial"), "fieldtype": "Int", "width": 90},
		{"fieldname": "not_used", "label": _("Not used"), "fieldtype": "Int", "width": 90},
		{"fieldname": "waiting", "label": _("Still waiting"), "fieldtype": "Int", "width": 110},
		{"fieldname": "exact_rate", "label": _("Exact %"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "useful_rate", "label": _("Exact or partial %"), "fieldtype": "Percent", "width": 130},
		{
			"fieldname": "ready",
			"label": _("Ready for one-click ({0}+ scored, {1}%+ exact)").format(
				shadow.MIN_SCORED, int(shadow.MIN_EXACT_RATE * 100)
			),
			"fieldtype": "Check",
			"width": 260,
		},
	]
	return columns, shadow.accuracy()
