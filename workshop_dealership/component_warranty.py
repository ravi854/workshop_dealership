import frappe
from frappe.utils import add_months, cint, getdate, nowdate

def _infer_component_type(item_name):
    txt = (item_name or "").lower()
    if "batt" in txt or "willard" in txt or "sabat" in txt:
        return "Battery"
    if "tyre" in txt or "tire" in txt:
        if "front left" in txt or "fl" in txt:
            return "Tyre (Front Left)"
        if "front right" in txt or "fr" in txt:
            return "Tyre (Front Right)"
        if "rear left" in txt or "rl" in txt:
            return "Tyre (Rear Left)"
        if "rear right" in txt or "rr" in txt:
            return "Tyre (Rear Right)"
        return "Tyre (Spare / Other)"
    if "alternator" in txt or "starter" in txt:
        return "Alternator / Starter"
    if "turbo" in txt:
        return "Turbocharger"
    if "clutch" in txt or "gearbox" in txt:
        return "Clutch / Gearbox"
    if "shock" in txt or "brake" in txt or "disc" in txt or "pad" in txt:
        return "Suspension / Brakes"
    return "Other Component"

def calculate_vehicle_component_warranties(doc, method=None):
    """Auto-calculates expiry date, expiry km, and Active/Expired status on Vehicle Unit validate."""
    today_dt = getdate(nowdate())
    cur_odo = cint(getattr(doc, "current_odometer", 0))

    for row in getattr(doc, "component_warranties", []) or []:
        f_date = getdate(row.fitted_date or today_dt)
        row.fitted_date = f_date
        w_months = cint(row.warranty_months)
        w_km = cint(row.warranty_km)

        row.warranty_expiry_date = add_months(f_date, w_months) if w_months > 0 else None
        row.warranty_expiry_km = (cint(row.fitted_odometer) + w_km) if (cint(row.fitted_odometer) > 0 and w_km > 0) else 0

        if row.warranty_status == "Claimed / Replaced":
            continue

        expired_date = bool(row.warranty_expiry_date and today_dt > getdate(row.warranty_expiry_date))
        expired_km = bool(row.warranty_expiry_km > 0 and cur_odo > row.warranty_expiry_km)
        row.warranty_status = "Expired" if (expired_date or expired_km) else "Active"

def sync_job_card_component_warranties(doc, method=None):
    """Registers any Job Card Part with a Serial/DOT No or Warranty Months onto the Vehicle Unit."""
    if not getattr(doc, "vehicle", None) or not frappe.db.exists("Vehicle Unit", doc.vehicle):
        return

    tracked_parts = [
        p for p in getattr(doc, "parts", []) or []
        if not getattr(p, "is_returned", 0)
        and ((getattr(p, "serial_or_dot_no", None) or "").strip() or cint(getattr(p, "warranty_months", 0)) > 0)
    ]
    if not tracked_parts:
        return

    veh = frappe.get_doc("Vehicle Unit", doc.vehicle)
    existing_keys = {
        ((r.serial_or_dot_no or "").strip().upper(), r.job_card_ref or "")
        for r in getattr(veh, "component_warranties", []) or []
    }

    odo = cint(getattr(doc, "odometer_out", None) or getattr(doc, "odometer_in", None) or getattr(veh, "current_odometer", 0))
    svc_date = getdate(getattr(doc, "posting_date", None) or nowdate())
    added = 0

    for p in tracked_parts:
        serial = ((getattr(p, "serial_or_dot_no", None) or "").strip() or f"NO-SERIAL-{p.name}").upper()
        if (serial, doc.name) in existing_keys:
            continue

        w_months = cint(getattr(p, "warranty_months", 0)) or 12
        label = (p.item_name or p.item_code or "Component").strip()
        veh.append("component_warranties", {
            "component_type": _infer_component_type(label),
            "brand_model": label[:140],
            "serial_or_dot_no": serial,
            "fitted_date": svc_date,
            "fitted_odometer": odo,
            "warranty_months": w_months,
            "warranty_status": "Active",
            "job_card_ref": doc.name,
        })
        existing_keys.add((serial, doc.name))
        added += 1

    if added:
        veh.save(ignore_permissions=True)

@frappe.whitelist()
def get_vehicle_component_warranties(vehicle):
    if not vehicle or not frappe.db.exists("Vehicle Unit", vehicle):
        return []
    veh = frappe.get_doc("Vehicle Unit", vehicle)
    calculate_vehicle_component_warranties(veh)
    return [
        {
            "component_type": r.component_type,
            "brand_model": r.brand_model,
            "serial_or_dot_no": r.serial_or_dot_no,
            "fitted_date": str(r.fitted_date or ""),
            "fitted_odometer": r.fitted_odometer or 0,
            "warranty_expiry_date": str(r.warranty_expiry_date or ""),
            "warranty_expiry_km": r.warranty_expiry_km or 0,
            "warranty_status": r.warranty_status,
            "job_card_ref": r.job_card_ref or "",
        }
        for r in getattr(veh, "component_warranties", []) or []
    ]
