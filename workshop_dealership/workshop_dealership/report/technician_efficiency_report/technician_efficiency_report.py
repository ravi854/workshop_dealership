import frappe
from frappe.utils import flt

def execute(filters=None):
    filters = filters or {}
    from_date = filters.get("from_date")
    to_date = filters.get("to_date")
    tech_user = filters.get("technician_user")

    columns = [
        {"label": "Technician / User", "fieldname": "technician_user", "fieldtype": "Link", "options": "User", "width": 200},
        {"label": "Full Name", "fieldname": "full_name", "fieldtype": "Data", "width": 170},
        {"label": "Jobs Clocked", "fieldname": "jobs_count", "fieldtype": "Int", "width": 110},
        {"label": "Billed Hours", "fieldname": "billed_hours", "fieldtype": "Float", "precision": 2, "width": 120},
        {"label": "Clocked Hours", "fieldname": "clocked_hours", "fieldtype": "Float", "precision": 2, "width": 120},
        {"label": "Variance (Hrs)", "fieldname": "variance_hours", "fieldtype": "Float", "precision": 2, "width": 120},
        {"label": "Efficiency %", "fieldname": "efficiency_pct", "fieldtype": "Percent", "width": 115},
        {"label": "Billed Labour (R)", "fieldname": "billed_amount", "fieldtype": "Currency", "width": 145},
    ]

    conditions = ["jc.docstatus < 2"]
    params = {}
    if from_date:
        conditions.append("DATE(tl.start_time) >= %(from_date)s")
        params["from_date"] = from_date
    if to_date:
        conditions.append("DATE(tl.start_time) <= %(to_date)s")
        params["to_date"] = to_date
    if tech_user:
        conditions.append("tl.technician_user = %(tech_user)s")
        params["tech_user"] = tech_user

    where_clause = " AND ".join(conditions)

    clocked_rows = frappe.db.sql(f"""
        SELECT
            tl.technician_user,
            COUNT(DISTINCT tl.parent) AS jobs_count,
            SUM(IFNULL(tl.duration_hours, 0)) AS clocked_hours
        FROM `tabJob Card Time Log` tl
        INNER JOIN `tabWorkshop Job Card` jc ON jc.name = tl.parent
        WHERE {where_clause}
        GROUP BY tl.technician_user
    """, params, as_dict=True)

    data = []
    for r in clocked_rows:
        user = r.technician_user
        full_name = frappe.db.get_value("User", user, "full_name") or user

        # Sum billed labour hours & revenue on the jobs this technician worked on
        job_names = frappe.db.sql_list(f"""
            SELECT DISTINCT tl.parent
            FROM `tabJob Card Time Log` tl
            INNER JOIN `tabWorkshop Job Card` jc ON jc.name = tl.parent
            WHERE {where_clause} AND tl.technician_user = %(u)s
        """, dict(params, u=user))

        billed_hrs, billed_amt = 0.0, 0.0
        if job_names:
            lab = frappe.db.sql("""
                SELECT SUM(IFNULL(hours, 0)) AS hrs, SUM(IFNULL(amount, 0)) AS amt
                FROM `tabJob Card Labour`
                WHERE parent IN %(jobs)s
            """, {"jobs": tuple(job_names)}, as_dict=True)[0]
            billed_hrs = flt(lab.hrs)
            billed_amt = flt(lab.amt)

        clocked_hrs = flt(r.clocked_hours)
        eff_pct = (billed_hrs / clocked_hrs * 100.0) if clocked_hrs > 0 else 0.0

        data.append({
            "technician_user": user,
            "full_name": full_name,
            "jobs_count": r.jobs_count,
            "billed_hours": round(billed_hrs, 2),
            "clocked_hours": round(clocked_hrs, 2),
            "variance_hours": round(billed_hrs - clocked_hrs, 2),
            "efficiency_pct": round(eff_pct, 1),
            "billed_amount": round(billed_amt, 2),
        })

    data.sort(key=lambda x: x["efficiency_pct"], reverse=True)
    return columns, data
