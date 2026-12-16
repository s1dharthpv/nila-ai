"""Tells the desk whether to show the orb. The server rechecks the gate on every call, so this is a convenience, not a control."""

import frappe

from nila_ai import settings, tts
from nila_ai.brain import gate

# One suggestion per tool, shown only when the user's policy includes that tool.
SUGGESTIONS = {
	"my_todos": "What needs me today?",
	"sales_invoices_unpaid": "Overdue invoices",
	"sales_orders_open": "Open sales orders",
	"stock_balance": "Stock of an item",
	"quotations_open": "Open quotations",
	"draft_quotation": "Draft a quotation",
}


def extend_bootinfo(bootinfo):
	user = frappe.session.user
	if not user or user == "Guest":
		return
	try:
		policy, _reason = gate.resolve_policy(user)
	except Exception:
		frappe.log_error(title="Nila boot check failed")
		return
	if policy is None:
		return
	chips = [text for key, text in SUGGESTIONS.items() if key in policy.tools][:4]
	bootinfo.nila = {
		"enabled": True,
		"voice": bool(policy.voice),
		"voice_language": settings.get_text("voice_language"),
		"voice_name": settings.get_text("voice_name"),
		"voice_server": bool(policy.voice and tts.configured()),
		"chips": chips,
	}
