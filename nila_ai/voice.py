"""Voice: Nila reads a draft back to the person before it is staged.

Speech recognition mishears names and amounts, so a spoken request for a draft does not stage anything. It stores a short-lived
confirmation holding exactly what would be staged, Nila reads that back (names and amounts), and only a separate confirm call
from the same person stages it. Voice can never apply a draft: staging and applying stay separate steps with their own checks.
Audio never reaches the server; the browser turns speech into text, and only the text is logged.
"""

import frappe
from frappe import _
from frappe.utils import add_to_date, flt, get_datetime, now_datetime

from nila_ai import proposals
from nila_ai.tools.registry import NilaError

TTL_SECONDS = 120


def readback_text(payload: dict, summary: str) -> str:
	"""What is spoken to the person: the summary, the total when there are priced lines, and how to answer."""
	lines = payload.get("items") or []
	total = sum(flt(i.get("qty")) * flt(i.get("rate")) for i in lines)
	spoken = summary.rstrip(".")
	if (
		lines and total and "total" not in spoken.lower()
	):  # a summary that already states the total is not repeated
		spoken += f". Total {total:,.2f}"
	return f"{spoken}. Say confirm to stage it, or cancel."


def store(rb: proposals.ReadBackNeeded) -> dict:
	text = readback_text(rb.payload, rb.summary)
	doc = frappe.get_doc(
		{
			"doctype": "Nila Voice Confirmation",
			"user": frappe.session.user,
			"tool": rb.tool_key,
			"status": "Waiting",
			"summary": rb.summary,
			"readback": text,
			"expires_on": add_to_date(now_datetime(), seconds=TTL_SECONDS),
			"payload": rb.payload,
			"payload_hash": proposals.digest(rb.payload),
		}
	)
	doc.insert(ignore_permissions=True)
	return {"name": doc.name, "text": text, "expires_in": TTL_SECONDS}


def _mine(name: str):
	"""The confirmation, if it exists and belongs to the current user. Missing and someone else's look the same."""
	doc = (
		frappe.get_doc("Nila Voice Confirmation", name)
		if frappe.db.exists("Nila Voice Confirmation", name)
		else None
	)
	if doc is None or doc.user != frappe.session.user:
		raise NilaError("That confirmation was not found.")
	return doc


def confirm(name: str) -> dict:
	"""Stage the draft that was read back. Applying it is a different step."""
	from nila_ai.brain import gate

	doc = _mine(name)
	if doc.status != "Waiting":
		raise NilaError(f"That request is already {doc.status.lower()}.")
	if get_datetime(doc.expires_on) < now_datetime():
		doc.db_set("status", "Expired")
		raise NilaError("That confirmation has expired. Please ask again.")
	payload = frappe.parse_json(doc.payload)
	if proposals.digest(payload) != doc.payload_hash:
		raise frappe.ValidationError(
			_("The confirmation changed after it was read back. Nothing was staged.")
		)
	policy, reason = gate.resolve_policy(frappe.session.user)
	if policy is None or doc.tool not in policy.tools:
		raise frappe.PermissionError(reason or _("Your role no longer allows this action."))
	proposal = proposals.create_proposal(doc.tool, payload, doc.summary)
	doc.db_set({"status": "Confirmed", "proposal": proposal})
	return {"proposal": proposal}


def cancel(name: str) -> dict:
	doc = _mine(name)
	if doc.status == "Waiting":
		doc.db_set("status", "Cancelled")
	return {"status": doc.status}


def expire_old() -> None:
	table = frappe.qb.DocType("Nila Voice Confirmation")
	frappe.qb.update(table).set(table.status, "Expired").where(
		(table.status == "Waiting") & (table.expires_on < now_datetime())
	).run()
