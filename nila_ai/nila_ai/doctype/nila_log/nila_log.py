# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class NilaLog(Document):
	"""Append only. Rows leave the table only through the retention job."""

	def before_save(self):
		if not self.is_new():
			frappe.throw(_("Nila Log is append only."))

	def on_trash(self):
		frappe.throw(_("Nila Log rows are removed only by the retention job."))
