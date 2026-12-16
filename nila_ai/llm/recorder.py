"""Data flight recorder: keeps the exact request body sent to a provider, so an admin can see what left the site.

The API key lives in request headers, which are never recorded. Bodies are capped and marked when cut.
"""

import json

import frappe
from frappe.utils import cstr

from nila_ai import settings

MAX_CHARS = 60000


def record(req, result=None, error=None, withheld=()) -> None:
	if not settings.get("record_model_calls"):
		return
	try:
		body = json.dumps(req.wire, ensure_ascii=False, default=str, indent=1) if req.wire is not None else ""
		if len(body) > MAX_CHARS:
			body = body[:MAX_CHARS] + "\n[cut: body longer than the recorder keeps]"
		frappe.get_doc(
			{
				"doctype": "Nila Model Call",
				"user": frappe.session.user,
				"provider": getattr(result, "provider", "") if result else "",
				"model": getattr(result, "model", "") if result else "",
				"status": "OK" if error is None else "Error",
				"tokens_in": getattr(result, "tokens_in", 0) if result else 0,
				"tokens_out": getattr(result, "tokens_out", 0) if result else 0,
				"latency_ms": getattr(result, "latency_ms", 0) if result else 0,
				"withheld": ", ".join(sorted(set(withheld))),
				"request_body": body,
				"response_text": cstr(getattr(result, "text", ""))[:2000] if result else "",
				"error": cstr(error)[:500] if error is not None else "",
			}
		).insert(ignore_permissions=True)
	except Exception:
		frappe.log_error(title="Nila flight recorder failed")  # recording never breaks a request
