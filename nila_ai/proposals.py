"""Staged writes. A tool never writes business data: it stores a proposal, and the person who asked applies it as themselves."""

import hashlib
import json

import frappe
from frappe import _
from frappe.utils import add_to_date, get_datetime, now_datetime

from nila_ai import access, settings
from nila_ai.tools.registry import NilaError

# What a proposal may create. Anything outside this list is refused at staging and again at apply.
ALLOWED = {
	"Quotation": {
		"keys": {
			"doctype",
			"quotation_to",
			"party_name",
			"order_type",
			"transaction_date",
			"valid_till",
			"company",
			"currency",
			"selling_price_list",
			"items",
		},
		"item_keys": {"item_code", "qty", "rate"},
	}
}


# Fixes that build a draft from an existing record with a standard ERPNext mapper. The person never supplies
# field values: only the mapper key and the source record, both of which are hashed with the proposal.
MAPPERS = {
	"sales_order_to_invoice": {
		"doctype": "Sales Invoice",
		"source_doctype": "Sales Order",
		"method": "erpnext.selling.doctype.sales_order.sales_order.make_sales_invoice",
	}
}


class ReadBackNeeded(Exception):
	"""Raised instead of staging when the request was spoken: the draft must be read back and confirmed first."""

	def __init__(self, tool_key: str, payload: dict, summary: str):
		super().__init__(summary)
		self.tool_key, self.payload, self.summary = tool_key, payload, summary


def digest(payload) -> str:
	blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
	return hashlib.sha256(blob.encode()).hexdigest()


def check_payload(payload: dict) -> None:
	if "mapper" in payload:
		if set(payload) != {"mapper", "source_name"} or payload["mapper"] not in MAPPERS:
			raise NilaError("This staged fix is not one Nila may apply.")
		return
	rule = ALLOWED.get(payload.get("doctype"))
	if not rule:
		raise NilaError(f"Nila cannot stage a {payload.get('doctype')}.")
	extra = set(payload) - rule["keys"]
	if extra:
		raise NilaError(f"Payload has fields Nila may not set: {', '.join(sorted(extra))}")
	for row in payload.get("items", []):
		if set(row) - rule["item_keys"]:
			raise NilaError("Item rows have fields Nila may not set.")


def create_proposal(tool_key: str, payload: dict, summary: str) -> str:
	"""Stage a create or a mapped draft. Called only from a draft tool that already passed the gate."""
	from nila_ai.brain import gate

	check_payload(payload)
	if frappe.flags.get("nila_voice"):
		raise ReadBackNeeded(tool_key, payload, summary)
	is_map = "mapper" in payload
	ttl = settings.get("proposal_ttl_hours")
	policy, _reason = gate.resolve_policy(frappe.session.user)
	shadow = bool(policy and policy.apply_modes.get(tool_key, "Shadow") == "Shadow")
	doc = frappe.get_doc(
		{
			"doctype": "Nila Proposal",
			"asked_by": frappe.session.user,
			"status": "Pending",
			"tool": tool_key,
			"target_doctype": MAPPERS[payload["mapper"]]["doctype"] if is_map else payload["doctype"],
			"operation": "Map" if is_map else "Create",
			"summary": summary,
			"expires_on": add_to_date(now_datetime(), hours=ttl),
			"payload": payload,
			"payload_hash": digest(payload),
			"shadow": 1 if shadow else 0,
			"shadow_outcome": "Pending" if shadow else "",
		}
	)
	doc.insert(ignore_permissions=True)  # staging only: nothing business-related is written here
	return doc.name


def apply(name: str) -> dict:
	"""Apply a pending proposal as the asking user. The document is inserted with that user's permissions and left as a draft."""
	from nila_ai.brain import gate

	user = frappe.session.user
	if frappe.db.get_value("Nila Proposal", name, "status", for_update=True) is None:
		raise NilaError(f"Proposal {name} was not found.")
	doc = frappe.get_doc("Nila Proposal", name)
	if doc.asked_by != user:
		raise frappe.PermissionError(_("Only the person who asked can apply this proposal."))
	if doc.status != "Pending":
		raise NilaError(f"Proposal {name} is {doc.status}.")
	if doc.expires_on and get_datetime(doc.expires_on) < now_datetime():
		doc.db_set("status", "Expired")
		raise NilaError(f"Proposal {name} has expired.")
	payload = frappe.parse_json(doc.payload)
	if digest(payload) != doc.payload_hash:
		raise frappe.ValidationError(
			_("The staged payload changed after it was created. It was not applied.")
		)
	check_payload(payload)
	policy, reason = gate.resolve_policy(user)
	if policy is None or doc.tool not in policy.tools:
		raise frappe.PermissionError(reason or _("Your role no longer allows this action."))
	if policy.apply_modes.get(doc.tool, "Shadow") == "Shadow":
		raise frappe.PermissionError(
			_(
				"Apply is switched off for this tool. Nila only suggests it until an administrator turns on one-click apply."
			)
		)
	if "mapper" in payload:
		target = build_mapped(payload)
	else:
		target = frappe.get_doc(dict(payload))
	target.insert()  # permission checks run for this user; the result stays a draft
	doc.db_set(
		{
			"status": "Applied",
			"applied_doctype": target.doctype,
			"applied_name": target.name,
			"applied_on": now_datetime(),
		}
	)
	return {"status": "Applied", "doctype": target.doctype, "name": target.name}


def build_mapped(payload: dict):
	"""Run the standard mapper as the current user. Reading the source is checked here as well as by the mapper."""
	rule = MAPPERS[payload["mapper"]]
	source = payload["source_name"]
	if not frappe.has_permission(rule["source_doctype"], "read", source):
		raise frappe.PermissionError(_("You cannot read {0} {1}.").format(rule["source_doctype"], source))
	return frappe.get_attr(rule["method"])(source)


def reject(name: str) -> dict:
	user = frappe.session.user
	doc = frappe.get_doc("Nila Proposal", name)
	if doc.asked_by != user and not access.is_admin(user):
		raise frappe.PermissionError(
			_("Only the person who asked or an administrator can reject this proposal.")
		)
	if doc.status != "Pending":
		raise NilaError(f"Proposal {name} is {doc.status}.")
	doc.db_set("status", "Rejected")
	return {"status": "Rejected"}
