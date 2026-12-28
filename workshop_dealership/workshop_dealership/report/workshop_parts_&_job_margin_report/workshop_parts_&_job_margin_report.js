frappe.query_reports["Workshop Parts & Job Margin Report"] = {
    filters: [
        {
            fieldname: "from_date",
            label: __("From Date"),
            fieldtype: "Date",
            default: frappe.datetime.month_start(),
            reqd: 1
        },
        {
            fieldname: "to_date",
            label: __("To Date"),
            fieldtype: "Date",
            default: frappe.datetime.get_today(),
            reqd: 1
        },
        {
            fieldname: "status",
            label: __("Status"),
            fieldtype: "Select",
            options: ["", "Check-In", "In Progress", "Waiting Parts", "Quality Control", "Ready", "Invoiced"]
        },
        {
            fieldname: "job_type",
            label: __("Job Type"),
            fieldtype: "Select",
            options: ["", "Customer Service / Repair", "Insurance / Panel Claim", "Dealership Vehicle Recon", "Warranty"]
        },
        {
            fieldname: "technician",
            label: __("Technician"),
            fieldtype: "Data"
        },
        {
            fieldname: "bay_number",
            label: __("Service Bay"),
            fieldtype: "Data"
        }
    ]
};
