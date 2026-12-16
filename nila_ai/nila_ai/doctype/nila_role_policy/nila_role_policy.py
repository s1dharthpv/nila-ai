# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from nila_ai.policy_lint import lint


class NilaRolePolicy(Document):
	def validate(self):
		seen = set()
		for row in self.tools:
			if row.tool in seen:
				frappe.throw(_("Tool {0} is listed twice.").format(row.tool))
			seen.add(row.tool)
			if self.mode != "Draft" and frappe.db.get_value("Nila Tool", row.tool, "risk_tier") == "Draft":
				frappe.throw(
					_("{0} can stage drafts, so this policy must be in Draft mode.").format(row.tool)
				)

		warnings = lint(
			self.role, [r.tool for r in self.tools], self.mode, {r.tool: r.apply_mode for r in self.tools}
		)
		if warnings:
			frappe.msgprint(
				_("Saved, but check these:") + "<br>" + "<br>".join(warnings),
				indicator="orange",
				title=_("Policy check"),
			)
