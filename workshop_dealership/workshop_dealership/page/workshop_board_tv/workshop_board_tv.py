import frappe

@frappe.whitelist()
def get_wallboard_jobs():
    cols = [
        "name",
        "status",
        "job_type",
        "customer_name",
        "customer",
        "vehicle_unit",
        "assigned_technician",
        "bay_number",
        "creation",
        "modified",
    ]
    meta = frappe.get_meta("Workshop Job Card")
    valid_cols = ["name", "status", "creation", "modified"] + [c for c in cols[2:-2] if meta.has_field(c)]

    jobs = frappe.get_all(
        "Workshop Job Card",
        filters={"docstatus": ["<", 2], "status": ["not in", ["Closed", "Completed", "Cancelled"]]},
        fields=valid_cols,
        order_by="modified desc",
        limit=100,
    )

    for j in jobs:
        veh = j.get("vehicle_unit") or ""
        reg = veh
        mm = ""
        if veh and frappe.db.exists("Vehicle Unit", veh):
            v = frappe.db.get_value("Vehicle Unit", veh, ["registration_number", "make", "model"], as_dict=True) or {}
            reg = v.get("registration_number") or veh
            mm = f"{v.get('make') or ''} {v.get('model') or ''}".strip()
        j["reg_display"] = reg or j["name"]
        j["model_display"] = mm or (j.get("customer_name") or j.get("customer") or "Workshop Job")

    return jobs
