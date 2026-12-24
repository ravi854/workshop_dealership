import frappe
from frappe.utils import flt

def execute(filters=None):
    filters = filters or {}
    from_date = filters.get("from_date")
    to_date = filters.get("to_date")
    tech_filter = filters.get("technician")

    meta = frappe.get_meta("Workshop Job Card")
    has_tech = meta.has_field("assigned_technician")
    has_csi = meta.has_field("csi_rating")

    columns = [
        {"label": "Rank", "fieldname": "rank", "fieldtype": "Int", "width": 65},
        {"label": "Technician", "fieldname": "technician", "fieldtype": "Data", "width": 195},
        {"label": "Rated Jobs", "fieldname": "rated_jobs", "fieldtype": "Int", "width": 100},
        {"label": "Avg CSI Rating (1–5)", "fieldname": "avg_rating", "fieldtype": "Float", "precision": 2, "width": 145},
        {"label": "Star Rating", "fieldname": "star_display", "fieldtype": "Data", "width": 115},
        {"label": "5-Star Jobs", "fieldname": "five_star_jobs", "fieldtype": "Int", "width": 100},
        {"label": "Low Scores (≤3★)", "fieldname": "low_score_jobs", "fieldtype": "Int", "width": 125},
        {"label": "Fixed First Time (%)", "fieldname": "first_time_fix_pct", "fieldtype": "Percent", "width": 145},
        {"label": "Latest Customer Comment", "fieldname": "latest_comment", "fieldtype": "Data", "width": 260},
    ]

    if not has_csi:
        return columns, []

    conditions = ["COALESCE(csi_rating, 0) > 0", "docstatus < 2"]
    params = []

    if from_date:
        conditions.append("DATE(COALESCE(csi_rated_on, modified)) >= %s")
        params.append(from_date)
    if to_date:
        conditions.append("DATE(COALESCE(csi_rated_on, modified)) <= %s")
        params.append(to_date)
    if has_tech and tech_filter:
        conditions.append("assigned_technician = %s")
        params.append(tech_filter)

    tech_expr = "COALESCE(NULLIF(assigned_technician, ''), 'Unassigned / General Bay')" if has_tech else "'Workshop Team'"
    where_sql = " AND ".join(conditions)

    rows_raw = frappe.db.sql(f"""
        SELECT
            {tech_expr} AS tech_id,
            COUNT(name) AS rated_jobs,
            AVG(csi_rating) AS avg_rating,
            SUM(CASE WHEN csi_rating = 5 THEN 1 ELSE 0 END) AS five_star_jobs,
            SUM(CASE WHEN csi_rating <= 3 THEN 1 ELSE 0 END) AS low_score_jobs,
            SUM(CASE WHEN COALESCE(csi_timeliness, '') = 'On Time & Fixed First Time' THEN 1 ELSE 0 END) AS ftf_jobs,
            MAX(COALESCE(NULLIF(csi_feedback, ''), '')) AS latest_comment
        FROM `tabWorkshop Job Card`
        WHERE {where_sql}
        GROUP BY {tech_expr}
        ORDER BY avg_rating DESC, rated_jobs DESC
    """, tuple(params), as_dict=True)

    data = []
    total_rated = 0
    weighted_sum = 0.0
    total_5_star = 0
    total_low = 0
    total_ftf = 0

    for idx, r in enumerate(rows_raw, start=1):
        tech_label = r.tech_id
        if frappe.db.exists("Employee", r.tech_id):
            emp_name = frappe.db.get_value("Employee", r.tech_id, "employee_name")
            if emp_name:
                tech_label = f"{emp_name} ({r.tech_id})"

        avg_val = round(flt(r.avg_rating), 2)
        full_stars = int(round(avg_val))
        star_str = ("★" * full_stars) + ("☆" * max(0, 5 - full_stars))
        ftf_pct = round((flt(r.ftf_jobs) / flt(r.rated_jobs)) * 100.0, 1) if r.rated_jobs else 0.0

        data.append({
            "rank": idx,
            "technician": tech_label,
            "rated_jobs": r.rated_jobs,
            "avg_rating": avg_val,
            "star_display": star_str,
            "five_star_jobs": r.five_star_jobs,
            "low_score_jobs": r.low_score_jobs,
            "first_time_fix_pct": ftf_pct,
            "latest_comment": r.latest_comment or "-",
        })

        total_rated += r.rated_jobs
        weighted_sum += flt(r.avg_rating) * r.rated_jobs
        total_5_star += r.five_star_jobs
        total_low += r.low_score_jobs
        total_ftf += r.ftf_jobs

    overall_avg = round(weighted_sum / total_rated, 2) if total_rated else 0.0
    overall_5_pct = round((total_5_star / total_rated) * 100.0, 1) if total_rated else 0.0
    overall_ftf_pct = round((total_ftf / total_rated) * 100.0, 1) if total_rated else 0.0

    report_summary = [
        {"value": f"{overall_avg:.2f} / 5.00", "label": "Overall Workshop CSI Score", "datatype": "Data", "indicator": "Green" if overall_avg >= 4.2 else ("Orange" if overall_avg >= 3.5 else "Red")},
        {"value": total_rated, "label": "Total Rated Job Cards", "datatype": "Int", "indicator": "Blue"},
        {"value": overall_5_pct, "label": "5-Star Excellence Rate", "datatype": "Percent", "indicator": "Green"},
        {"value": overall_ftf_pct, "label": "On Time & Fixed First Time", "datatype": "Percent", "indicator": "Green"},
        {"value": total_low, "label": "Low-Score Alerts (≤3★)", "datatype": "Int", "indicator": "Red" if total_low > 0 else "Green"},
    ]

    chart = {
        "data": {
            "labels": [d["technician"] for d in data[:12]],
            "datasets": [{"name": "Average CSI Rating (out of 5)", "values": [d["avg_rating"] for d in data[:12]]}],
        },
        "type": "bar",
        "colors": ["#0f766e"],
    }

    return columns, data, None, chart, report_summary
