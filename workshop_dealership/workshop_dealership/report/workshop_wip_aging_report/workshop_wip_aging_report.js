frappe.query_reports["Workshop WIP Aging Report"] = {
    filters: [
        {
            fieldname: "status",
            label: __("Status"),
            fieldtype: "Select",
            options: ["", "Check-In", "Waiting Quote Approval", "In Progress", "Waiting Parts", "Quality Control", "Ready"]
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
