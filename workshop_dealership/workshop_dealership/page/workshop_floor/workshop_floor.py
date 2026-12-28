import frappe
from frappe.utils import flt
from workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card import (
    get_part_defaults,
    scan_part_barcode,
)

@frappe.whitelist()
def get_bay_tech_meta():
    meta = frappe.get_meta("Workshop Job Card")
    bay_df = meta.get_field("bay_number")
    tech_df = meta.get_field("technician") or meta.get_field("assigned_technician")
    return {
        "has_bay": bool(bay_df),
        "bay_fieldtype": bay_df.fieldtype if bay_df else "Data",
        "bay_options": bay_df.options if bay_df else "",
        "tech_fieldname": tech_df.fieldname if tech_df else "",
        "tech_fieldtype": tech_df.fieldtype if tech_df else "Data",
        "tech_options": tech_df.options if tech_df else "",
    }

@frappe.whitelist()
def assign_mobile_bay_tech(job_card_name, bay_number="", technician=""):
    if not job_card_name or not frappe.db.exists("Workshop Job Card", job_card_name):
        frappe.throw("Workshop Job Card not found.")

    jc = frappe.get_doc("Workshop Job Card", job_card_name)
    meta = frappe.get_meta("Workshop Job Card")

    if meta.has_field("bay_number"):
        jc.bay_number = (bay_number or "").strip() or None

    tech_val = (technician or "").strip() or None
    if meta.has_field("technician"):
        jc.technician = tech_val
    elif meta.has_field("assigned_technician"):
        jc.assigned_technician = tech_val

    jc.save(ignore_permissions=True)
    frappe.db.commit()
    return {"ok": 1}

@frappe.whitelist()
def get_mobile_status_counts():
    rows = frappe.db.sql("""
        SELECT COALESCE(status, 'Check-In') AS status, COUNT(*) AS cnt
        FROM `tabWorkshop Job Card`
        WHERE docstatus = 0 AND COALESCE(status, '') != 'Invoiced'
        GROUP BY COALESCE(status, 'Check-In')
    """, as_dict=True)
    counts = {r["status"]: int(r["cnt"]) for r in rows}
    counts["Active"] = sum(counts.values())
    return counts

@frappe.whitelist()
def get_mobile_jobs(status_filter="Active"):
    filters = {"docstatus": 0}
    if status_filter and status_filter != "Active":
        filters["status"] = status_filter
    else:
        filters["status"] = ["not in", ["Invoiced"]]

    fields = ["name", "vehicle", "customer", "job_type", "status", "grand_total", "modified"]
    for col in ["bay_number", "technician", "assigned_technician", "total_clocked_hours", "active_timer_start", "timer_status"]:
        if frappe.db.has_column("Workshop Job Card", col):
            fields.append(col)

    jobs = frappe.get_all(
        "Workshop Job Card",
        filters=filters,
        fields=fields,
        order_by="modified desc",
        limit=50,
    )

    for j in jobs:
        veh = (
            frappe.db.get_value("Vehicle Unit", j.vehicle, ["registration_number", "make", "model"], as_dict=True)
            if j.vehicle
            else {}
        )
        j["reg_no"] = (veh or {}).get("registration_number") or j.vehicle or "No Reg"
        j["car_label"] = " ".join(filter(None, [(veh or {}).get("make"), (veh or {}).get("model")]))
        j["customer_name"] = frappe.db.get_value("Customer", j.customer, "customer_name") if j.customer else None
        j["bay_number"] = j.get("bay_number") or "-"
        j["unissued_count"] = frappe.db.count("Job Card Part", {"parent": j.name, "is_issued": 0, "is_returned": 0})
        j["total_parts"] = frappe.db.count("Job Card Part", {"parent": j.name, "is_returned": 0})
        j["total_clocked_hours"] = round(float(j.get("total_clocked_hours") or 0), 2)
        active_start = j.get("active_timer_start")
        if not active_start and frappe.db.exists("DocType", "Job Card Time Log"):
            open_log = frappe.db.get_value(
                "Job Card Time Log",
                {"parent": j.name, "end_time": ["is", "not set"]},
                "start_time",
                order_by="idx desc",
            )
            if open_log:
                active_start = open_log
        j["active_timer_start"] = str(active_start) if active_start else ""
        j["timer_status"] = (j.get("timer_status") or ("Running" if active_start else "")).strip()
        j["pause_reason"] = ""
        if not active_start and frappe.db.exists("DocType", "Job Card Time Log"):
            has_notes = frappe.db.has_column("Job Card Time Log", "notes")
            last_note = frappe.db.get_value(
                "Job Card Time Log",
                {"parent": j.name},
                "notes" if has_notes else "name",
                order_by="idx desc",
            )
            if last_note and (j["timer_status"] == "Paused" or j["total_clocked_hours"] > 0):
                j["timer_status"] = "Paused"
                if has_notes:
                    j["pause_reason"] = str(last_note).strip()

    return jobs

@frappe.whitelist()
def get_mobile_job_details(job_card_name):
    jc = frappe.get_doc("Workshop Job Card", job_card_name)
    veh = (
        frappe.db.get_value(
            "Vehicle Unit", jc.vehicle, ["registration_number", "make", "model", "year", "current_odometer"], as_dict=True
        )
        if jc.vehicle
        else {}
    )
    return {
        "name": jc.name,
        "status": jc.status,
        "job_type": jc.job_type,
        "vehicle": jc.vehicle,
        "reg_no": (veh or {}).get("registration_number") or jc.vehicle or "No Reg",
        "car_label": " ".join(filter(None, [(veh or {}).get("year"), (veh or {}).get("make"), (veh or {}).get("model")])),
        "customer_name": frappe.db.get_value("Customer", jc.customer, "customer_name") if jc.customer else "Internal Stock",
        "grand_total": flt(jc.grand_total),
        "total_clocked_hours": flt(getattr(jc, "total_clocked_hours", 0)),
        "has_unissued": any(not p.is_issued and not p.is_returned for p in jc.parts),
        "timer_state": (
            "Running" if any(t.log_status == "Running" for t in getattr(jc, "time_logs", []))
            else ("Completed" if any(t.log_status == "Completed" for t in getattr(jc, "time_logs", []))
else ("Paused" if any(t.log_status == "Paused" for t in getattr(jc, "time_logs", []))
else "Idle"))
),
        "parts": [
            {
                "name": p.name,
                "item_code": p.item_code,
                "item_name": p.item_name,
                "bin_location": p.bin_location or frappe.db.get_value("Item", p.item_code, "custom_bin_location") or "Stores - A",
                "qty": flt(p.qty),
                "sell_rate": flt(p.sell_rate),
                "amount": flt(p.amount),
                "is_issued": p.is_issued,
                "is_returned": p.is_returned,
                "mr_ref": p.material_request_ref,
            }
            for p in jc.parts
            if not p.is_returned
        ],
        "labour": [
            {
                "name": l.name,
                "service_item": l.service_item,
                "description": l.description,
                "hours": flt(l.hours),
                "hourly_rate": flt(l.hourly_rate),
                "amount": flt(l.amount),
            }
            for l in jc.labour
        ],
        "buyouts": [
            {
                "name": b.name,
                "supplier": b.supplier,
                "description": b.description,
                "sell_price": flt(b.sell_price),
                "po_ref": getattr(b, "purchase_order_ref", None),
                "pi_ref": b.purchase_invoice_ref,
            }
            for b in jc.buyouts
        ],
    }

@frappe.whitelist()
def mobile_add_or_step_part(job_card_name, item_code_or_barcode, delta_qty=1, row_name=None):
    jc = frappe.get_doc("Workshop Job Card", job_card_name)
    delta = flt(delta_qty)

    if row_name:
        row = next((p for p in jc.parts if p.name == row_name), None)
        if not row or row.is_issued:
            frappe.throw("Issued rows cannot be adjusted here.")
        new_qty = flt(row.qty) + delta
        if new_qty <= 0:
            jc.remove(row)
        else:
            row.qty = new_qty
        jc.save()
        return get_mobile_job_details(job_card_name)

    info = scan_part_barcode(item_code_or_barcode)
    if info.get("error"):
        frappe.throw(info["error"])

    item_code = info["item_code"]
    existing = next(
        (p for p in jc.parts if (p.item_code or "").lower() == item_code.lower() and not p.is_issued and not p.is_returned),
        None,
    )
    if existing:
        existing.qty = flt(existing.qty) + max(delta, 1)
    else:
        jc.append(
            "parts",
            {
                "item_code": item_code,
                "item_name": info.get("item_name"),
                "bin_location": info.get("bin_location") or "",
                "warehouse": info.get("default_warehouse") or "Stores - A",
                "qty": max(delta, 1),
                "cost_rate": flt(info.get("valuation_rate")),
                "sell_rate": flt(info.get("standard_rate")) or flt(info.get("valuation_rate")),
                "payer": "Internal Recon" if jc.job_type == "Dealership Vehicle Recon" else "Customer",
            },
        )
    jc.save()
    return get_mobile_job_details(job_card_name)

@frappe.whitelist()
def mobile_add_labour(job_card_name, description, hours=1.0, hourly_rate=650.0, service_item="LABOUR-STD"):
    jc = frappe.get_doc("Workshop Job Card", job_card_name)
    jc.append(
        "labour",
        {
            "service_item": service_item or "LABOUR-STD",
            "description": description,
            "hours": flt(hours),
            "hourly_rate": flt(hourly_rate),
            "payer": "Internal Recon" if jc.job_type == "Dealership Vehicle Recon" else "Customer",
        },
    )
    jc.save()
    return get_mobile_job_details(job_card_name)

@frappe.whitelist()
def mobile_step_labour(job_card_name, row_name, delta_hours=0.5):
    jc = frappe.get_doc("Workshop Job Card", job_card_name)
    row = next((l for l in jc.labour if l.name == row_name), None)
    if row:
        new_hrs = flt(row.hours) + flt(delta_hours)
        if new_hrs <= 0:
            jc.remove(row)
        else:
            row.hours = new_hrs
        jc.save()
    return get_mobile_job_details(job_card_name)

@frappe.whitelist()
def mobile_add_buyout(job_card_name, supplier, description, cost_price, markup_percent=25.0):
    jc = frappe.get_doc("Workshop Job Card", job_card_name)
    jc.append(
        "buyouts",
        {
            "supplier": supplier,
            "description": description,
            "cost_price": flt(cost_price),
            "markup_percent": flt(markup_percent),
            "payer": "Internal Recon" if jc.job_type == "Dealership Vehicle Recon" else "Customer",
        },
    )
    jc.save()
    return get_mobile_job_details(job_card_name)

@frappe.whitelist()
def mobile_update_status(job_card_name, new_status):
    jc = frappe.get_doc("Workshop Job Card", job_card_name)
    if jc.docstatus != 0:
        frappe.throw("Job Card is already closed.")
    jc.status = new_status
    jc.save()
    return jc.status

@frappe.whitelist()
def mobile_get_vehicle_defaults(vehicle):
    if not vehicle or not frappe.db.exists("Vehicle Unit", vehicle):
        return {}
    veh = frappe.db.get_value(
        "Vehicle Unit",
        vehicle,
        ["customer", "current_odometer", "ownership_type", "registration_number", "make", "model"],
        as_dict=True,
    )
    return veh or {}

@frappe.whitelist()
def mobile_create_job_card(
    job_type="Customer Service / Repair",
    vehicle=None,
    new_reg_no=None,
    new_vin=None,
    new_make=None,
    new_model=None,
    customer=None,
    odometer_in=0,
    customer_complaint=None,
):
    veh_id = (vehicle or "").strip()

    # Quick-create a new Vehicle Unit on the spot if walk-in registration/VIN was entered
    if not veh_id:
        reg = (new_reg_no or "").strip().upper()
        vin = (new_vin or "").strip().upper() or reg
        if not reg and not vin:
            frappe.throw("Please select an existing Vehicle or enter a Registration / VIN number.")

        existing = (vin if frappe.db.exists("Vehicle Unit", vin) else None) or (frappe.db.get_value("Vehicle Unit", {"registration_number": reg}, "name") if reg else None)
        if existing:
            veh_id = existing
        else:
            veh_doc = frappe.new_doc("Vehicle Unit")
            veh_doc.vin_number = vin
            veh_doc.vin = vin
            veh_doc.registration_number = reg or None
            veh_doc.make = (new_make or "").strip()
            veh_doc.model = (new_model or "").strip()
            veh_doc.ownership_type = "Dealership Stock" if job_type == "Dealership Vehicle Recon" else "Customer Owned"
            if customer:
                veh_doc.customer = customer
            veh_doc.current_odometer = flt(odometer_in)
            veh_doc.insert(ignore_permissions=True)
            veh_id = veh_doc.name

    jc = frappe.new_doc("Workshop Job Card")
    jc.job_type = job_type or "Customer Service / Repair"
    jc.status = "Check-In"
    jc.vehicle = veh_id
    if customer:
        jc.customer = customer
    if flt(odometer_in) > 0:
        jc.odometer_in = flt(odometer_in)
    if customer_complaint and frappe.db.has_column("Workshop Job Card", "customer_complaint"):
        jc.customer_complaint = customer_complaint

    jc.insert()
    return get_mobile_job_details(jc.name)
