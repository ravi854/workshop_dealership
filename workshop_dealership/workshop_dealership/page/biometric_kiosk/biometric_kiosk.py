import frappe
from frappe.utils import flt, today

@frappe.whitelist()
def get_kiosk_init_data():
    devices = frappe.get_all(
        "Workshop Biometric Device",
        filters={"is_active": 1},
        fields=["device_id", "device_name"],
        order_by="device_id asc"
    )
    open_jobs = frappe.get_all(
        "Workshop Job Card",
        filters={"docstatus": 0, "status": ["not in", ["Invoiced"]]},
        fields=["name", "vehicle", "status", "total_clocked_hours"],
        order_by="modified desc",
        limit=30
    )
    for j in open_jobs:
        veh = frappe.db.get_value("Vehicle Unit", j.vehicle, ["registration_number", "make", "model"], as_dict=True) if j.vehicle else {}
        j["reg_no"] = (veh or {}).get("registration_number") or j.vehicle or "No Reg"
        j["car_label"] = " ".join(filter(None, [(veh or {}).get("make"), (veh or {}).get("model")]))
        j["has_unissued"] = bool(frappe.db.exists("Job Card Part", {"parent": j.name, "is_issued": 0, "is_returned": 0}))
        running = frappe.db.get_value(
            "Job Card Time Log",
            {"parent": j.name, "log_status": "Running"},
            ["technician_user", "start_time"],
            as_dict=True
        )
        j["running_user"] = running.technician_user if running else None

    return {"devices": devices, "open_jobs": open_jobs}

@frappe.whitelist()
def verify_biometric_employee(biometric_id):
    bio_id = str(biometric_id or "").strip()
    if not bio_id:
        frappe.throw("Please scan or enter a Biometric ID.")

    emp = frappe.db.get_value(
        "Employee",
        {"custom_workshop_biometric_id": bio_id, "status": "Active"},
        ["name", "employee_name", "user_id", "image"],
        as_dict=True
    ) or frappe.db.get_value(
        "Employee",
        {"name": bio_id, "status": "Active"},
        ["name", "employee_name", "user_id", "image"],
        as_dict=True
    )

    if not emp or not emp.user_id:
        frappe.throw(f"No active Workshop Employee linked to Biometric ID <b>{bio_id}</b>.")

    active_log = frappe.db.get_value(
        "Job Card Time Log",
        {"technician_user": emp.user_id, "log_status": "Running"},
        ["parent", "start_time"],
        as_dict=True
    )
    return {
        "employee_id": emp.name,
        "employee_name": emp.employee_name,
        "user_id": emp.user_id,
        "image": emp.image or "",
        "active_job": active_log.parent if active_log else None,
        "active_start": str(active_log.start_time) if active_log else None
    }
