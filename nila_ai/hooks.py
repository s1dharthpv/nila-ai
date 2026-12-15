app_name = "nila_ai"
app_title = "Nila AI"
app_publisher = "Sidharth PV"
app_description = "Governance layer for AI on ERPNext: role policy, staged writes, findings and audit"
app_email = "sidharth.thamban@gmail.com"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "nila_ai",
# 		"logo": "/assets/nila_ai/logo.png",
# 		"title": "Nila AI",
# 		"route": "/nila_ai",
# 		"has_permission": "nila_ai.api.permission.has_app_permission",
# 	}
# ]

# The dock, the rail down the left of the desk, is a document rather than a hook. Author it in
# Manage Dock on a developer-mode site and press Export to App, and it is written to
# `nila_ai/dock/nila_ai/nila_ai.json` for git to carry. An app that ships none has no
# rail: its sidebar gets a switcher in the header instead.
#
# A companion app, one that extends a host app rather than standing on its own, says so with
# `mount_on` on that same record, and its entries are appended to the host's rail. Mounting keeps
# the companion off the apps screen, so it takes precedence over any add_to_apps_screen above.

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/nila_ai/css/nila_ai.css"
app_include_js = "nila_orb.bundle.js"
extend_bootinfo = "nila_ai.boot.extend_bootinfo"

# include js, css files in header of web template
# web_include_css = "/assets/nila_ai/css/nila_ai.css"
# web_include_js = "/assets/nila_ai/js/nila_ai.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "nila_ai/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_kanban_js = {"doctype" : "public/js/doctype_kanban.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "nila_ai/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "nila_ai.utils.jinja_methods",
# 	"filters": "nila_ai.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "nila_ai.install.before_install"
# after_install = "nila_ai.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "nila_ai.uninstall.before_uninstall"
# after_uninstall = "nila_ai.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "nila_ai.utils.before_app_install"
# after_app_install = "nila_ai.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "nila_ai.utils.before_app_uninstall"
# after_app_uninstall = "nila_ai.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "nila_ai.build.after_build"

# To hook into the build process of other apps
# The list of apps being built is passed as an argument

# after_app_build = "nila_ai.build.after_app_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "nila_ai.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["nila_ai.search.awesomebar_results"]

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------
# Hook on document methods and events

# One named doctype only, never "*". Harmless when Raven is not installed: nothing ever inserts that doctype.
doc_events = {"Raven Message": {"after_insert": "nila_ai.raven.on_message"}}

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"nila_ai.tasks.all"
# 	],
# 	"daily": [
# 		"nila_ai.tasks.daily"
# 	],
# 	"hourly": [
# 		"nila_ai.tasks.hourly"
# 	],
# 	"weekly": [
# 		"nila_ai.tasks.weekly"
# 	],
# 	"monthly": [
# 		"nila_ai.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "nila_ai.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "nila_ai.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "nila_ai.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "nila_ai.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["nila_ai.utils.before_request"]
# after_request = ["nila_ai.utils.after_request"]

# Job Events
# ----------
# before_job = ["nila_ai.utils.before_job"]
# after_job = ["nila_ai.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"nila_ai.auth.validate"
# ]

# on_social_login = "nila_ai.auth.on_social_login"

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []


# Nila AI hooks
# ------------------------------
required_apps = []

after_install = "nila_ai.install.after_install"
after_migrate = ["nila_ai.install.after_migrate"]

scheduler_events = {"daily": ["nila_ai.tasks.daily"]}
