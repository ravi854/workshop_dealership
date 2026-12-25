app_name = "workshop_dealership"
app_title = "Workshop Dealership"
app_publisher = "A1ITS"
app_description = "Complete Automotive Workshop, Service Bay, Parts & Vehicle Dealership ERP for ERPNext v16"
app_email = "info@a1its.net"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
add_to_apps_screen = [
    {
        "name": "workshop_dealership",
        "logo": "/files/workshop_icon.png",
        "title": "Workshop & Dealership",
        "route": "/desk/workshop-job-card",
        "route": "/desk/workshop-board",
    }
]

# The dock, the rail down the left of the desk, is a document rather than a hook. Author it in
# Manage Dock on a developer-mode site and press Export to App, and it is written to
# `workshop_dealership/dock/workshop_dealership/workshop_dealership.json` for git to carry. An app that ships none has no
# rail: its sidebar gets a switcher in the header instead.
#
# A companion app, one that extends a host app rather than standing on its own, says so with
# `mount_on` on that same record, and its entries are appended to the host's rail. Mounting keeps
# the companion off the apps screen, so it takes precedence over any add_to_apps_screen above.

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/workshop_dealership/css/workshop_dealership.css"
app_include_css = "/assets/workshop_dealership/css/workshop_mobile.css"
app_include_js = "/assets/workshop_dealership/js/workshop_print_whatsapp.js",

# app_include_js = "/assets/workshop_dealership/js/workshop_dealership.js"

# include js, css files in header of web template
# web_include_css = "/assets/workshop_dealership/css/workshop_dealership.css"
# web_include_js = "/assets/workshop_dealership/js/workshop_dealership.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "workshop_dealership/public/scss/website"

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
doctype_js = {
    "Material Request": "public/js/mr_alert.js",
    "Quotation": "public/js/quotation_job_card.js",
    "Sales Order": "public/js/sales_order_job_card.js",
    "Inspection_M": "public/js/inspection_m_quote.js",
}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "workshop_dealership/public/icons.svg"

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
# 	"methods": "workshop_dealership.utils.jinja_methods",
# 	"filters": "workshop_dealership.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "workshop_dealership.install.before_install"
# after_install = "workshop_dealership.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "workshop_dealership.uninstall.before_uninstall"
# after_uninstall = "workshop_dealership.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "workshop_dealership.utils.before_app_install"
# after_app_install = "workshop_dealership.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "workshop_dealership.utils.before_app_uninstall"
# after_app_uninstall = "workshop_dealership.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "workshop_dealership.build.after_build"

# To hook into the build process of other apps
# The list of apps being built is passed as an argument

# after_app_build = "workshop_dealership.build.after_app_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "workshop_dealership.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["workshop_dealership.search.awesomebar_results"]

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

# doc_events = {

# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }
doc_events = {
    "Purchase Order": {
        "before_insert": "workshop_dealership.procurement_hooks.apply_company_naming_series",
        "validate": "workshop_dealership.procurement_hooks.sync_po_job_card"
    },
    "Purchase Receipt": {
        "on_submit": "workshop_dealership.procurement_hooks.auto_allocate_received_parts"
    },
    "Purchase Invoice": {
        "before_insert": "workshop_dealership.procurement_hooks.apply_company_naming_series",
        "on_submit": "workshop_dealership.procurement_hooks.auto_allocate_received_parts"
    },
    "Payment Entry": {
        "before_insert": "workshop_dealership.procurement_hooks.apply_company_naming_series",
        "on_submit": "workshop_dealership.procurement_hooks.sync_advance_payment_to_job_card"
    },
    "Material Request": {
        "before_insert": "workshop_dealership.procurement_hooks.apply_company_naming_series",
        "before_insert": "workshop_dealership.procurement_hooks.apply_company_naming_series",
        "on_submit": "workshop_dealership.procurement_hooks.notify_buyer_on_material_request"
    },
    "Stock Entry": {
        "before_insert": "workshop_dealership.procurement_hooks.apply_company_naming_series",
        "before_submit": "workshop_dealership.procurement_hooks.route_job_card_stock_to_wip"
    },
    "Sales Invoice": {
        "before_insert": "workshop_dealership.procurement_hooks.apply_company_naming_series",
        "validate": "workshop_dealership.procurement_hooks.ensure_sales_order_for_job_card_invoice",
        "before_save": "workshop_dealership.procurement_hooks.ensure_sales_order_for_job_card_invoice",
        "before_submit": "workshop_dealership.procurement_hooks.ensure_sales_order_for_job_card_invoice",
        "on_submit": "workshop_dealership.procurement_hooks.clear_job_card_wip_on_invoice"
    },
    "Workshop Job Card": {
        "after_insert": "workshop_dealership.customer_alerts.on_job_card_status_alert",
        "on_update": [
            "workshop_dealership.customer_alerts.on_job_card_status_alert",
            "workshop_dealership.service_reminders.update_vehicle_next_service_on_job_card",
            "workshop_dealership.component_warranty.sync_job_card_component_warranties"
        ],
        "on_submit": "workshop_dealership.service_reminders.update_vehicle_next_service_on_job_card",
        "before_insert": "workshop_dealership.procurement_hooks.apply_company_naming_series",
        "before_save": "workshop_dealership.procurement_hooks.enforce_job_card_status_lock",
        "on_change": [
            "workshop_dealership.procurement_hooks.block_kanban_waiting_parts_move",
            "workshop_dealership.whatsapp_service.trigger_whatsapp_on_status_change",
        ],
    },
    "Inspection_M": {
        "before_insert": "workshop_dealership.procurement_hooks.apply_company_naming_series",
        "after_insert": "workshop_dealership.procurement_hooks.sync_inspection_to_job_card",
        "on_update": "workshop_dealership.procurement_hooks.sync_inspection_to_job_card",
    },
    "Inspection_Out": {
        "before_insert": "workshop_dealership.procurement_hooks.apply_company_naming_series",
        "after_insert": "workshop_dealership.procurement_hooks.sync_inspection_to_job_card",
        "on_update": "workshop_dealership.procurement_hooks.sync_inspection_to_job_card",
    },
       "Inspection_M": {
        "after_insert": "workshop_dealership.procurement_hooks.sync_inspection_to_job_card",
        "on_update": "workshop_dealership.procurement_hooks.sync_inspection_to_job_card",
    },
    "Inspection_Out": {
        "after_insert": "workshop_dealership.procurement_hooks.sync_inspection_to_job_card",
        "on_update": "workshop_dealership.procurement_hooks.sync_inspection_to_job_card",
    },
    "Sales Invoice": {
        "validate": "workshop_dealership.procurement_hooks.validate_workshop_sales_invoice",
        "after_insert": "workshop_dealership.procurement_hooks.sync_invoice_to_job_card",
        "before_submit": "workshop_dealership.procurement_hooks.validate_workshop_sales_invoice",
        "on_cancel": "workshop_dealership.procurement_hooks.unlink_invoice_from_job_card",
        "on_trash": "workshop_dealership.procurement_hooks.unlink_invoice_from_job_card",
    }
}

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"workshop_dealership.tasks.all"
# 	],
# 	"daily": [
# 		"workshop_dealership.tasks.daily"
# 	],
# 	"hourly": [
# 		"workshop_dealership.tasks.hourly"
# 	],
# 	"weekly": [
# 		"workshop_dealership.tasks.weekly"
# 	],
# 	"monthly": [
# 		"workshop_dealership.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "workshop_dealership.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "workshop_dealership.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
override_whitelisted_methods = {
    "frappe.desk.doctype.kanban_board.kanban_board.update_order": "workshop_dealership.procurement_hooks.guarded_kanban_bulk_order",
    "frappe.desk.doctype.kanban_board.kanban_board.update_order_for_single_card": "workshop_dealership.procurement_hooks.guarded_kanban_move",
    "frappe.client.set_value": "workshop_dealership.procurement_hooks.guarded_set_value",
}



#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "workshop_dealership.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["workshop_dealership.utils.before_request"]
# after_request = ["workshop_dealership.utils.after_request"]

# Job Events
# ----------
# before_job = ["workshop_dealership.utils.before_job"]
# after_job = ["workshop_dealership.utils.after_job"]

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
# 	"workshop_dealership.auth.validate"
# ]

# on_social_login = "workshop_dealership.auth.on_social_login"

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []


app_include_js = [
    "/assets/workshop_dealership/js/workshop_print_whatsapp.js",
    "/assets/workshop_dealership/js/inspection_m_quote.js",
    "/assets/workshop_dealership/js/workshop_settings_digest.js"
]

scheduler_events = {
    "daily_long": [
        "workshop_dealership.digest.send_scheduled_workshop_digest",
        "workshop_dealership.service_reminders.run_daily_service_reminders"
    ]
}


fixtures = [
    {"dt": "Custom Field", "filters": [["dt", "in", [
        "Job Card Time Log", "Quotation", "Sales Order", "Sales Invoice",
        "Purchase Order", "Purchase Invoice", "Material Request",
        "Stock Entry", "Customer", "Supplier", "Item"
    ]]]},
    {"dt": "Print Format", "filters": [["module", "=", "Workshop Dealership"]]},
    {"dt": "Workspace", "filters": [["module", "=", "Workshop Dealership"]]},
    {"dt": "Number Card", "filters": [["document_type", "=", "Workshop Job Card"]]},
]

doc_events["Vehicle Unit"] = {
    "validate": "workshop_dealership.component_warranty.calculate_vehicle_component_warranties"
}

website_route_rules = [
    {"from_route": "/service-rating", "to_route": "service_rating"},
    {"from_route": "/quote-approval", "to_route": "quote_approval"},
]


jinja = {
    "methods": [
        "workshop_dealership.evidence.get_inspection_out_before_after",
    ]
}
