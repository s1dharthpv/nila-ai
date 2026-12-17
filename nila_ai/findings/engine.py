"""Run checks, keep findings, close them when the condition clears.

Rules that matter:
- Only checks that finished without error reconcile. A failing, disabled or truncated check never resolves anything.
- A finding that comes back after being Resolved is reopened, not left closed.
- Every non-final state closes by itself once the condition is gone. Nothing needs a person to tidy up.
- Checks read the whole site (they run as the system). People only see findings through `visible_to`, filtered by their own read rights.
"""

import time

import frappe
from frappe import _
from frappe.utils import add_days, cint, cstr, getdate, now_datetime, nowdate

from nila_ai import settings
from nila_ai.findings.registry import MAX_HITS, all_checks
from nila_ai.tools.registry import NilaError

LIVE = ("Open", "Acknowledged", "Snoozed", "Fix Drafted")
SEVERITY_ORDER = {"High": 0, "Medium": 1, "Low": 2}


def finding_key(check_key: str, ref_doctype: str, ref_name: str) -> str:
	return f"{check_key}:{ref_doctype}:{ref_name}"


def run_one(check_key: str) -> dict:
	"""Run a single check and reconcile its findings. Returns a small summary."""
	registry = all_checks()
	check = registry.get(check_key)
	if not check:
		raise NilaError(f"Unknown check {check_key}.")
	cfg = frappe.db.get_value("Nila Check", check_key, ["enabled", "severity", "threshold"], as_dict=True)
	if not cfg or not cfg.enabled:
		return {"check": check_key, "status": "Disabled", "count": 0}
	days = cint(cfg.threshold) or check.threshold
	started = time.monotonic()
	hits, status, error = {}, "OK", ""
	frappe.db.savepoint("nila_check")
	try:
		for hit in check.run(days):
			if len(hits) >= MAX_HITS:
				status = "Truncated"
				break
			hits[finding_key(check_key, hit.ref_doctype, hit.ref_name)] = hit
	except Exception as exc:
		status, error = "Error", f"{type(exc).__name__}: {exc}"
		frappe.db.rollback(save_point="nila_check")
		frappe.log_error(title=f"Nila check {check_key} failed")
	frappe.db.set_value(
		"Nila Check",
		check_key,
		{
			"last_run": now_datetime(),
			"last_status": status,
			"last_count": len(hits),
			"last_error": error[:500],
		},
		update_modified=False,
	)
	fresh = 0
	if status in ("OK", "Truncated"):
		fresh = reconcile(check_key, cfg.severity or check.severity, hits, close_missing=(status == "OK"))
	return {
		"check": check_key,
		"status": status,
		"count": len(hits),
		"new": fresh,
		"ms": int((time.monotonic() - started) * 1000),
	}


def run_all() -> list:
	if not settings.get("checks_enabled"):
		return []  # kill switch: no checks, existing findings stay as they are
	return [run_one(key) for key in all_checks()]


def reconcile(check_key: str, severity: str, hits: dict, close_missing: bool) -> int:
	"""Returns how many findings are new or came back, so the caller knows whether anyone needs a nudge."""
	fresh = 0
	now = now_datetime()
	existing = {
		r.name: r
		for r in frappe.get_all(
			"Nila Finding",
			filters={"check": check_key},
			fields=["name", "status", "snoozed_until", "proposal", "reopen_count"],
		)
	}
	for key, hit in hits.items():
		row = existing.get(key)
		if row is None:
			try:
				doc = frappe.get_doc(
					{
						"doctype": "Nila Finding",
						"finding_key": key,
						"check": check_key,
						"severity": severity,
						"status": "Open",
						"ref_doctype": hit.ref_doctype,
						"ref_name": hit.ref_name,
						"message": hit.message,
						"first_seen": now,
						"last_seen": now,
					}
				)
				doc.flags.ignore_links = True  # a check must never fail a run because a record is odd
				doc.insert(ignore_permissions=True)
				fresh += 1
			except frappe.DuplicateEntryError:
				pass  # a concurrent run created it first
			continue
		values = {"last_seen": now, "message": hit.message, "severity": severity}
		if row.status == "Resolved":
			values.update(
				{
					"status": "Open",
					"resolved_on": None,
					"resolution": "",
					"proposal": None,
					"snoozed_until": None,
					"reopen_count": cint(row.reopen_count) + 1,
				}
			)
			fresh += 1
		elif (
			row.status == "Snoozed" and row.snoozed_until and getdate(row.snoozed_until) <= getdate(nowdate())
		):
			values.update({"status": "Open", "snoozed_until": None})
		elif row.status == "Fix Drafted":
			state = frappe.db.get_value("Nila Proposal", row.proposal, "status") if row.proposal else None
			if state in (None, "Rejected", "Expired"):
				values.update({"status": "Open", "proposal": None})  # the staged fix will never land
		frappe.db.set_value("Nila Finding", key, values, update_modified=False)
	if not close_missing:
		return fresh
	for key, row in existing.items():
		if key not in hits and row.status in LIVE:
			frappe.db.set_value(
				"Nila Finding",
				key,
				{
					"status": "Resolved",
					"resolved_on": now,
					"resolution": "Auto-verified",
					"snoozed_until": None,
				},
				update_modified=False,
			)
	return fresh


def can_see(user: str, finding: dict, registry: dict | None = None, seen: dict | None = None) -> bool:
	"""`seen` remembers doctype-level answers for one listing, so they are asked once, not once per finding."""
	registry = registry or all_checks()
	check = registry.get(finding["check"])
	if not check:
		return False
	seen = {} if seen is None else seen
	for doctype in check.read_doctypes:
		if doctype not in seen:
			try:
				allowed = frappe.has_permission(doctype, "read", user=user)
			except frappe.DoesNotExistError:
				allowed = False  # a doctype this check names is not on this site (for example an app was uninstalled)
			seen[doctype] = bool(allowed)
		if not seen[doctype]:
			return False
	if finding.get("ref_doctype") and finding.get("ref_name"):
		try:
			return bool(frappe.has_permission(finding["ref_doctype"], "read", finding["ref_name"], user=user))
		except frappe.DoesNotExistError:
			return False  # the record was deleted after the finding was raised
	return True


def visible_to(user: str, include_resolved: bool = False, limit: int = 100) -> list:
	"""Findings this user may see: they can read every doctype the check names and the referenced record."""
	statuses = ["Open", "Acknowledged", "Fix Drafted"] + (["Resolved"] if include_resolved else [])
	rows = frappe.get_all(
		"Nila Finding",
		filters={"status": ["in", statuses]},
		fields=[
			"name",
			"check",
			"severity",
			"status",
			"ref_doctype",
			"ref_name",
			"message",
			"first_seen",
			"last_seen",
			"proposal",
			"reopen_count",
		],
		order_by="last_seen desc",
		limit_page_length=500,
	)
	registry = all_checks()
	# Most severe first, then most recently seen. Checking in that order lets the loop stop once the list is full, so a long
	# backlog does not cost a permission check per finding.
	rows.sort(key=lambda r: SEVERITY_ORDER.get(r["severity"], 3))
	seen: dict = {}
	out = []
	for r in rows:
		if len(out) >= limit:
			break
		if can_see(user, r, registry, seen):
			r["can_draft_fix"] = bool(registry.get(r["check"]) and registry[r["check"]].fix_tool)
			out.append(r)
	return out


def _owned(finding_name: str) -> dict:
	"""Load a finding for an action, refusing when the current user may not see it."""
	row = frappe.db.get_value(
		"Nila Finding",
		finding_name,
		["name", "check", "status", "ref_doctype", "ref_name", "proposal"],
		as_dict=True,
	)
	if not row or not can_see(frappe.session.user, row):
		raise NilaError("That finding was not found.")  # same message for hidden and missing
	return row


def acknowledge(finding_name: str) -> dict:
	row = _owned(finding_name)
	if row.status != "Open":
		raise NilaError(f"This finding is {row.status}.")
	frappe.db.set_value(
		"Nila Finding",
		row.name,
		{"status": "Acknowledged", "acked_by": frappe.session.user},
		update_modified=False,
	)
	return {"status": "Acknowledged"}


def snooze(finding_name: str, days: int) -> dict:
	row = _owned(finding_name)
	days = cint(days)
	if not 1 <= days <= 90:
		raise NilaError("Snooze for 1 to 90 days.")
	if row.status not in ("Open", "Acknowledged"):
		raise NilaError(f"This finding is {row.status}.")
	until = add_days(nowdate(), days)
	frappe.db.set_value(
		"Nila Finding",
		row.name,
		{"status": "Snoozed", "snoozed_until": until, "acked_by": frappe.session.user},
		update_modified=False,
	)
	return {"status": "Snoozed", "until": until}


def draft_fix(finding_name: str) -> dict:
	"""Stage the fix as the current user, through the same gate as any draft tool. Nothing is saved until they apply it."""
	from nila_ai.brain import gate
	from nila_ai.tools.registry import get_tool

	row = _owned(finding_name)
	check = all_checks().get(row.check)
	if not check or not check.fix_tool:
		raise NilaError("This kind of finding has no automatic fix.")
	if row.status not in ("Open", "Acknowledged", "Snoozed"):
		raise NilaError(f"This finding is {row.status}.")
	policy, reason = gate.resolve_policy(frappe.session.user)
	if policy is None or check.fix_tool not in policy.tools:
		raise frappe.PermissionError(reason or _("Your role is not allowed to stage this fix."))
	tool = get_tool(check.fix_tool)
	out = tool.handler({"record": row.ref_name})
	frappe.db.set_value(
		"Nila Finding",
		row.name,
		{"status": "Fix Drafted", "proposal": out["proposal"]},
		update_modified=False,
	)
	return {"status": "Fix Drafted", "proposal": out["proposal"], "text": cstr(out["text"])}
