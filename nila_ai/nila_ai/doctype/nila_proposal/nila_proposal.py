# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from nila_ai.proposals import check_payload, digest


class NilaProposal(Document):
	def validate(self):
		payload = frappe.parse_json(self.payload)
		check_payload(payload)
		if digest(payload) != self.payload_hash:
			frappe.throw(_("The payload does not match its hash."))
