app_name = "nila_ai"
app_title = "Nila AI"
app_publisher = "Sidharth PV"
app_description = "Governance layer for AI on ERPNext: role policy, staged writes, findings and audit"
app_email = "sidharth.thamban@gmail.com"
app_license = "mit"

required_apps = []

add_to_apps_screen = [
	{
		"name": "nila_ai",
		"logo": "/assets/nila_ai/images/nila-logo.png",
		"title": "Nila AI",
		"route": "/desk/nila-ai",
		"has_permission": "nila_ai.install.show_in_apps_screen",
	}
]

app_include_js = "nila_orb.bundle.js"
extend_bootinfo = "nila_ai.boot.extend_bootinfo"

after_install = "nila_ai.install.after_install"
after_migrate = ["nila_ai.install.after_migrate"]

doc_events = {"Raven Message": {"after_insert": "nila_ai.raven.on_message"}}

scheduler_events = {
	"daily": ["nila_ai.tasks.daily"],
	"daily_long": ["nila_ai.tasks.daily_long"],
}

# Findings and staged drafts point at business records. Without this, a finding about a draft invoice would stop
# the user from deleting that invoice.
ignore_links_on_delete = ["Nila Finding", "Nila Proposal"]
