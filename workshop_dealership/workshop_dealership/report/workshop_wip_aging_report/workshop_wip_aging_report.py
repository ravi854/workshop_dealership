import frappe
from frappe.utils import date_diff, today, flt

def execute(filters=None):
    filters = filters or {}
    columns = [
        {"label": "Job Card", "fieldname": "name", "fieldtype": "Link", "options": "Workshop Job Card", "width": 135},
        {"label": "Vehicle Reg", "fieldname": "reg_no", "fieldtype": "Data", "width": 115},
        {"label": "Make / Model", "fieldname": "car_label", "fieldtype": "Data", "width": 150},
        {"label": "Customer", "fieldname": "customer_name", "fieldtype": "Data", "width": 160},
        {"label": "Status", "fieldname": "status", "fieldtype": "Data", "width": 120},
        {"label": "Check-In Date", "fieldname": "checkin_date", "fieldtype": "Date", "width": 105},
        {"label": "Days Open", "fieldname": "days_open", "fieldtype": "Int", "width": 95},
        {"label": "Aging Bucket", "fieldname": "aging_bucket", "fieldtype": "Data", "width": 115},
        {"label": "Unissued Parts", "fieldname": "unissued_parts", "fieldtype": "Int", "width": 115},
        {"label": "Clocked Hrs", "fieldname": "clocked_hours", "fieldtype": "Float", "precision": 2, "width": 105},
        {"label": "Est. WIP Total (Incl.)", "fieldname": "grand_total", "fieldtype": "Currency", "width": 145},
    ]

    conditions = ["jc.docstatus = 0", "jc.status != 'Invoiced'"]
    params = {}
    if filters.get("status"):
        conditions.append("jc.status = %(status)s")
        params["status"] = filters["status"]
    if filters.get("job_type"):
        conditions.append("jc.job_type = %(job_type)s")
        params["job_type"] = filters["job_type"]

    jobs = frappe.db.sql(f"""
        SELECT
            jc.name,
            DATE(jc.creation) AS checkin_date,
            jc.vehicle,
            v.registration_number,
            v.make,
            v.model,
            c.customer_name,
            jc.status,
            IFNULL(jc.total_clocked_hours, 0) AS clocked_hours,
            IFNULL(jc.grand_total, 0) AS grand_total
        FROM `tabWorkshop Job Card` jc
        LEFT JOIN `tabVehicle Unit` v ON v.name = jc.vehicle
        LEFT JOIN `tabCustomer` c ON c.name = jc.customer
        WHERE {" AND ".join(conditions)}
        ORDER BY jc.creation ASC
    """, params, as_dict=True)

    cur_date = today()
    data = []
    for j in jobs:
        days = max(date_diff(cur_date, j.checkin_date), 0)
        if days <= 2:
            bucket = "0–2 Days"
        elif days <= 7:
            bucket = "3–7 Days"
        elif days <= 14:
            bucket = "8–14 Days"
        else:
            bucket = "15+ Days (Critical)"

        unissued = frappe.db.count("Job Card Part", {"parent": j.name, "is_issued": 0, "is_returned": 0})
        data.append({
            "name": j.name,
            "reg_no": j.registration_number or j.vehicle or "-",
            "car_label": " ".join(filter(None, [j.make, j.model])) or "-",
            "customer_name": j.customer_name or "Internal Stock",
            "status": j.status,
            "checkin_date": j.checkin_date,
            "days_open": days,
            "aging_bucket": bucket,
            "unissued_parts": unissued,
            "clocked_hours": flt(j.clocked_hours),
            "grand_total": flt(j.grand_total),
        })

    return columns, data
