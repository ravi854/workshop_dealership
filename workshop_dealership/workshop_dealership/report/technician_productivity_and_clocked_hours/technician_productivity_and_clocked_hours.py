import frappe
from frappe.utils import flt

def execute(filters=None):
    filters = filters or {}
    from_date = filters.get("from_date")
    to_date = filters.get("to_date")
    tech_filter = (filters.get("technician") or "").strip()
    bay_filter = (filters.get("bay_number") or "").strip()

    columns = [
        {"label": "Technician", "fieldname": "technician", "fieldtype": "Data", "width": 185},
        {"label": "Service Bay(s)", "fieldname": "bays", "fieldtype": "Data", "width": 135},
        {"label": "Total Jobs", "fieldname": "total_jobs", "fieldtype": "Int", "width": 95},
        {"label": "Completed / Ready", "fieldname": "completed_jobs", "fieldtype": "Int", "width": 135},
        {"label": "Active / Open", "fieldname": "open_jobs", "fieldtype": "Int", "width": 110},
        {"label": "Clocked Hours", "fieldname": "clocked_hours", "fieldtype": "Float", "precision": 2, "width": 120},
        {"label": "Billed Labour Hours", "fieldname": "billed_hours", "fieldtype": "Float", "precision": 2, "width": 140},
        {"label": "Efficiency %", "fieldname": "efficiency_pct", "fieldtype": "Float", "precision": 1, "width": 115},
    ]

    if not frappe.db.exists("DocType", "Workshop Job Card"):
        return columns, []

    meta = frappe.get_meta("Workshop Job Card")
    tech_col = next((c for c in ("technician", "assigned_technician") if meta.has_field(c)), None)
    has_bay = meta.has_field("bay_number")
    has_clocked = meta.has_field("total_clocked_hours")

    conditions = ["jc.docstatus < 2"]
    params = []
    if from_date:
        conditions.append("DATE(jc.creation) >= %s")
        params.append(from_date)
    if to_date:
        conditions.append("DATE(jc.creation) <= %s")
        params.append(to_date)

    tech_expr = f"COALESCE(NULLIF(jc.{tech_col}, ''), 'Unassigned')" if tech_col else "'Unassigned'"
    if tech_filter and tech_col:
        conditions.append(f"COALESCE(jc.{tech_col}, '') LIKE %s")
        params.append(f"%{tech_filter}%")

    bay_expr = "COALESCE(NULLIF(jc.bay_number, ''), '')" if has_bay else "''"
    if bay_filter and has_bay:
        conditions.append("COALESCE(jc.bay_number, '') LIKE %s")
        params.append(f"%{bay_filter}%")

    clocked_expr = "COALESCE(jc.total_clocked_hours, 0)" if has_clocked else "0"
    where_sql = " AND ".join(conditions)

    job_rows = frappe.db.sql(f"""
        SELECT
            jc.name,
            {tech_expr} AS technician,
            {bay_expr} AS bay_number,
            COALESCE(jc.status, 'Check-In') AS status,
            {clocked_expr} AS clocked_hours
        FROM `tabWorkshop Job Card` jc
        WHERE {where_sql}
    """, tuple(params), as_dict=True)

    log_hours_by_jc = {}
    if frappe.db.exists("DocType", "Job Card Time Log") and job_rows:
        tl_meta = frappe.get_meta("Job Card Time Log")
        hrs_col = next((c for c in ("hours", "duration_hours", "time_in_hours") if tl_meta.has_field(c)), None)
        if hrs_col:
            jc_names = [r.name for r in job_rows]
            tl_rows = frappe.db.sql(f"""
                SELECT parent, SUM(COALESCE({hrs_col}, 0)) AS total_hrs
                FROM `tabJob Card Time Log`
                WHERE parent IN %s
                GROUP BY parent
            """, (tuple(jc_names),), as_dict=True)
            log_hours_by_jc = {r.parent: flt(r.total_hrs) for r in tl_rows}

    billed_by_jc = {}
    for child_dt in ("Job Card Labour", "Job Card Service", "Workshop Job Card Labour"):
        if frappe.db.exists("DocType", child_dt) and job_rows:
            c_meta = frappe.get_meta(child_dt)
            b_col = next((c for c in ("hours", "qty") if c_meta.has_field(c)), None)
            if b_col:
                jc_names = [r.name for r in job_rows]
                b_rows = frappe.db.sql(f"""
                    SELECT parent, SUM(COALESCE({b_col}, 0)) AS billed_hrs
                    FROM `tab{child_dt}`
                    WHERE parent IN %s
                    GROUP BY parent
                """, (tuple(jc_names),), as_dict=True)
                billed_by_jc = {r.parent: flt(r.billed_hrs) for r in b_rows}
                break

    summary_map = {}
    for r in job_rows:
        tech = r.technician
        rec = summary_map.setdefault(tech, {
            "technician": tech,
            "_bays": set(),
            "bays": "-",
            "total_jobs": 0,
            "completed_jobs": 0,
            "open_jobs": 0,
            "clocked_hours": 0.0,
            "billed_hours": 0.0,
            "efficiency_pct": 0.0,
        })
        if r.bay_number:
            rec["_bays"].add(str(r.bay_number).strip())
        rec["total_jobs"] += 1
        if r.status in ("Ready", "Invoiced", "Completed"):
            rec["completed_jobs"] += 1
        else:
            rec["open_jobs"] += 1

        c_hrs = flt(r.clocked_hours) or log_hours_by_jc.get(r.name, 0.0)
        b_hrs = billed_by_jc.get(r.name, 0.0)
        rec["clocked_hours"] += c_hrs
        rec["billed_hours"] += b_hrs

    rows = []
    for rec in summary_map.values():
        bays_sorted = sorted(rec.pop("_bays"))
        rec["bays"] = ", ".join(bays_sorted) if bays_sorted else "-"
        rec["clocked_hours"] = round(rec["clocked_hours"], 2)
        rec["billed_hours"] = round(rec["billed_hours"], 2)
        if rec["clocked_hours"] > 0 and rec["billed_hours"] > 0:
            rec["efficiency_pct"] = round((rec["billed_hours"] / rec["clocked_hours"]) * 100.0, 1)
        elif rec["total_jobs"] > 0:
            rec["efficiency_pct"] = round((rec["completed_jobs"] / rec["total_jobs"]) * 100.0, 1)
        rows.append(rec)

    rows.sort(key=lambda x: (-x["clocked_hours"], -x["completed_jobs"], x["technician"]))

    tot_clocked = round(sum(r["clocked_hours"] for r in rows), 2)
    tot_billed = round(sum(r["billed_hours"] for r in rows), 2)
    tot_completed = sum(r["completed_jobs"] for r in rows)
    avg_eff = round((tot_billed / tot_clocked) * 100.0, 1) if (tot_clocked > 0 and tot_billed > 0) else 0.0

    chart = {
        "data": {
            "labels": [r["technician"] for r in rows[:10]],
            "datasets": [
                {"name": "Clocked Hours", "values": [r["clocked_hours"] for r in rows[:10]]},
                {"name": "Billed Labour Hours", "values": [r["billed_hours"] for r in rows[:10]]},
            ],
        },
        "type": "bar",
        "colors": ["#0f766e", "#f59e0b"],
    }

    kpi = [
        {"value": len(rows), "label": "Active Technicians", "datatype": "Int", "indicator": "Blue"},
        {"value": tot_clocked, "label": "Total Clocked Hours", "datatype": "Float", "indicator": "Teal"},
        {"value": tot_billed, "label": "Total Billed Labour Hours", "datatype": "Float", "indicator": "Orange"},
        {"value": tot_completed, "label": "Completed / Ready Jobs", "datatype": "Int", "indicator": "Green"},
        {"value": avg_eff, "label": "Floor Labour Efficiency %", "datatype": "Percent", "indicator": "Green" if avg_eff >= 85 else "Orange"},
    ]

    return columns, rows, None, chart, kpi
