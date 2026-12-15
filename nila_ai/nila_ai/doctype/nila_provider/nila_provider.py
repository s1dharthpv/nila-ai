# Copyright (c) 2026, Sidharth PV and contributors
# For license information, please see license.txt

from urllib.parse import urlparse

import frappe
from frappe import _
from frappe.model.document import Document

from nila_ai.llm import registry


class NilaProvider(Document):
	def validate(self):
		parsed = urlparse((self.base_url or "").strip())
		if parsed.scheme not in ("https", "http") or not parsed.hostname:
			frappe.throw(_("Base URL must be a full http or https address."))
		if parsed.scheme == "http" and self.locality != "Local":
			frappe.throw(_("Only providers marked Local may use plain http. Cloud providers must use https."))
		if (self.adapter or "") not in registry.adapter_names():
			frappe.throw(_("Unknown adapter. Available: {0}").format(", ".join(registry.adapter_names())))
