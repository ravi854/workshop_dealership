import frappe

@frappe.whitelist()
def get_board_data():
    """Fetches all active (unsubmitted/open) Job Cards enriched with Vehicle & Technician details."""
    statuses = ["Check-In", "Waiting Quote Approval", "In Progress", "Waiting Parts", "Quality Control", "Ready"]

    job_cards = frappe.db.sql("""
        SELECT
            jc.name,
            jc.job_type,
            jc.status,
            jc.vehicle,
            v.registration_number,
            v.make,
            v.model,
            jc.customer,
            c.customer_name,
            jc.bay_number,
            jc.assigned_technician,
            e.employee_name AS technician_name,
            jc.grand_total,
            jc.creation
        FROM `tabWorkshop Job Card` jc
        LEFT JOIN `tabVehicle Unit` v ON jc.vehicle = v.name
        LEFT JOIN `tabCustomer` c ON jc.customer = c.name
        LEFT JOIN `tabEmployee` e ON jc.assigned_technician = e.name
        WHERE jc.docstatus = 0
          AND jc.status IN %(statuses)s
        ORDER BY jc.modified DESC
    """, {"statuses": statuses}, as_dict=True)

    return job_cards

@frappe.whitelist()
def update_job_status(job_card, new_status):
    """Updates Job Card status when dragged & dropped into a new Kanban column."""
    allowed = ["Check-In", "Waiting Quote Approval", "In Progress", "Waiting Parts", "Quality Control", "Ready"]
    if new_status not in allowed:
        frappe.throw("Invalid workshop status.")

    from workshop_dealership.procurement_hooks import _check_job_card_parts_issued
    _check_job_card_parts_issued(job_card, new_status)
    frappe.db.set_value("Workshop Job Card", job_card, "status", new_status)
    return {"status": "ok", "job_card": job_card, "new_status": new_status}
