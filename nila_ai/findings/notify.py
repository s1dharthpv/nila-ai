"""Tell open desks that findings changed. The event carries no data: each desk refetches through
the permission-filtered API, so nothing about a finding is ever broadcast."""

import frappe

EVENT = "nila_findings_changed"
MAX_USERS = 500


def nudge_users() -> int:
	roles = frappe.get_all("Nila Role Policy", filters={"enabled": 1}, pluck="role")
	if not roles:
		return 0
	users = frappe.get_all(
		"Has Role",
		filters={"role": ["in", roles], "parenttype": "User"},
		pluck="parent",
		distinct=True,
		limit_page_length=MAX_USERS,
	)
	live = frappe.get_all(
		"User", filters={"name": ["in", users], "enabled": 1, "user_type": "System User"}, pluck="name"
	)
	for user in live:
		frappe.publish_realtime(EVENT, {}, user=user, after_commit=True)
	return len(live)
