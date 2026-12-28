import frappe
from frappe.utils import flt

def execute(filters=None):
    filters = filters or {}
    columns = [
        {"label": "Job Card", "fieldname": "name", "fieldtype": "Link", "options": "Workshop Job Card", "width": 135},
        {"label": "Date", "fieldname": "creation_date", "fieldtype": "Date", "width": 100},
        {"label": "Vehicle Reg", "fieldname": "reg_no", "fieldtype": "Data", "width": 115},
        {"label": "Customer", "fieldname": "customer_name", "fieldtype": "Data", "width": 160},
        {"label": "Service Bay", "fieldname": "bay_number", "fieldtype": "Data", "width": 110},
        {"label": "Technician", "fieldname": "technician", "fieldtype": "Data", "width": 145},
        {"label": "Status", "fieldname": "status", "fieldtype": "Data", "width": 115},
        {"label": "Parts Cost", "fieldname": "parts_cost", "fieldtype": "Currency", "width": 115},
        {"label": "Parts Sell", "fieldname": "parts_sell", "fieldtype": "Currency", "width": 115},
        {"label": "Buyouts Cost", "fieldname": "buyout_cost", "fieldtype": "Currency", "width": 115},
        {"label": "Buyouts Sell", "fieldname": "buyout_sell", "fieldtype": "Currency", "width": 115},
        {"label": "Labour + Sundries", "fieldname": "labour_sundries", "fieldtype": "Currency", "width": 135},
        {"label": "Total Cost", "fieldname": "total_cost", "fieldtype": "Currency", "width": 120},
        {"label": "Total Sell (Excl.)", "fieldname": "total_sell", "fieldtype": "Currency", "width": 130},
        {"label": "Gross Profit (R)", "fieldname": "gross_profit", "fieldtype": "Currency", "width": 130},
        {"label": "Margin %", "fieldname": "margin_pct", "fieldtype": "Percent", "width": 100},
    ]

    conditions = ["jc.docstatus < 2"]
    params = {}
    if filters.get("from_date"):
        conditions.append("DATE(jc.creation) >= %(from_date)s")
        params["from_date"] = filters["from_date"]
    if filters.get("to_date"):
        conditions.append("DATE(jc.creation) <= %(to_date)s")
        params["to_date"] = filters["to_date"]
    if filters.get("status"):
        conditions.append("jc.status = %(status)s")
        params["status"] = filters["status"]
    if filters.get("job_type"):
        conditions.append("jc.job_type = %(job_type)s")
        params["job_type"] = filters["job_type"]

    meta = frappe.get_meta("Workshop Job Card")
    tech_col = next((c for c in ("technician", "assigned_technician") if meta.has_field(c)), None)
    has_bay = meta.has_field("bay_number")

    if filters.get("technician") and tech_col:
        conditions.append(f"COALESCE(jc.{tech_col}, '') LIKE %(technician)s")
        params["technician"] = f"%{filters['technician'].strip()}%"
    if filters.get("bay_number") and has_bay:
        conditions.append("COALESCE(jc.bay_number, '') LIKE %(bay_number)s")
        params["bay_number"] = f"%{filters['bay_number'].strip()}%"

    bay_sql = "COALESCE(NULLIF(jc.bay_number, ''), '-')" if has_bay else "'-'"
    tech_sql = f"COALESCE(NULLIF(jc.{tech_col}, ''), '-')" if tech_col else "'-'"

    jobs = frappe.db.sql(f"""
        SELECT
            jc.name,
            DATE(jc.creation) AS creation_date,
            jc.vehicle,
            v.registration_number,
            c.customer_name,
            {bay_sql} AS bay_number,
            {tech_sql} AS technician,
            jc.status,
            IFNULL(jc.sundries_percent, 0) AS sundries_percent
        FROM `tabWorkshop Job Card` jc
        LEFT JOIN `tabVehicle Unit` v ON v.name = jc.vehicle
        LEFT JOIN `tabCustomer` c ON c.name = jc.customer
        WHERE {" AND ".join(conditions)}
        ORDER BY jc.creation DESC
    """, params, as_dict=True)

    data = []
    for j in jobs:
        p_row = frappe.db.sql("""
            SELECT
                SUM(IFNULL(qty, 0) * IFNULL(cost_rate, 0)) AS cost,
                SUM(IFNULL(qty, 0) * IFNULL(sell_rate, 0)) AS sell
            FROM `tabJob Card Part`
            WHERE parent = %s AND IFNULL(is_returned, 0) = 0
        """, (j.name,), as_dict=True)[0]

        b_row = frappe.db.sql("""
            SELECT
                SUM(IFNULL(cost_price, 0)) AS cost,
                SUM(IFNULL(sell_price, 0)) AS sell
            FROM `tabJob Card Buyout`
            WHERE parent = %s
        """, (j.name,), as_dict=True)[0]

        l_sell = flt(frappe.db.sql("""
            SELECT SUM(IFNULL(hours, 0) * IFNULL(hourly_rate, 0))
            FROM `tabJob Card Labour`
            WHERE parent = %s
        """, (j.name,))[0][0])

        p_cost, p_sell = flt(p_row.cost), flt(p_row.sell)
        b_cost, b_sell = flt(b_row.cost), flt(b_row.sell)
        sub_sell = p_sell + b_sell + l_sell
        sundries = sub_sell * (flt(j.sundries_percent) / 100.0)

        total_cost = p_cost + b_cost
        total_sell = sub_sell + sundries
        gp = total_sell - total_cost
        margin = (gp / total_sell * 100.0) if total_sell > 0 else 0.0

        data.append({
            "name": j.name,
            "creation_date": j.creation_date,
            "reg_no": j.registration_number or j.vehicle or "-",
            "customer_name": j.customer_name or "Internal Stock",
            "bay_number": j.bay_number,
            "technician": j.technician,
            "status": j.status,
            "parts_cost": round(p_cost, 2),
            "parts_sell": round(p_sell, 2),
            "buyout_cost": round(b_cost, 2),
            "buyout_sell": round(b_sell, 2),
            "labour_sundries": round(l_sell + sundries, 2),
            "total_cost": round(total_cost, 2),
            "total_sell": round(total_sell, 2),
            "gross_profit": round(gp, 2),
            "margin_pct": round(margin, 1),
        })

    tot_cost = round(sum(flt(r["total_cost"]) for r in data), 2)
    tot_sell = round(sum(flt(r["total_sell"]) for r in data), 2)
    tot_gp = round(sum(flt(r["gross_profit"]) for r in data), 2)
    overall_margin = round((tot_gp / tot_sell * 100.0), 1) if tot_sell > 0 else 0.0

    summary = [
        {"value": len(data), "label": "Jobs Analyzed", "datatype": "Int", "indicator": "Blue"},
        {"value": tot_cost, "label": "Total Cost", "datatype": "Currency", "indicator": "Orange"},
        {"value": tot_sell, "label": "Total Sell (Excl.)", "datatype": "Currency", "indicator": "Teal"},
        {"value": tot_gp, "label": "Total Gross Profit", "datatype": "Currency", "indicator": "Green" if tot_gp >= 0 else "Red"},
        {"value": overall_margin, "label": "Overall Margin %", "datatype": "Percent", "indicator": "Green" if overall_margin >= 25 else "Orange"},
    ]

    top_rows = data[:12]
    chart = {
        "data": {
            "labels": [f"{r['reg_no']} ({r['name']})" for r in top_rows],
            "datasets": [
                {"name": "Total Sell (Excl.)", "values": [r["total_sell"] for r in top_rows]},
                {"name": "Total Cost", "values": [r["total_cost"] for r in top_rows]},
                {"name": "Gross Profit (R)", "values": [r["gross_profit"] for r in top_rows]},
            ],
        },
        "type": "bar",
        "colors": ["#0f766e", "#f59e0b", "#16a34a"],
    }

    return columns, data, None, chart, summary
