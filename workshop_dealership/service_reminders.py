import urllib.parse
import requests
import frappe
from frappe.utils import add_days, add_months, cint, flt, formatdate, getdate, nowdate

def update_vehicle_next_service_on_job_card(doc, method=None):
    """Updates Vehicle Unit last/next service date & km when a Job Card reaches Ready or Invoiced."""
    if not getattr(doc, "vehicle", None) or not frappe.db.exists("Vehicle Unit", doc.vehicle):
        return
    if getattr(doc, "status", None) not in ("Ready", "Invoiced") and getattr(doc, "docstatus", 0) != 1:
        return

    veh = frappe.get_doc("Vehicle Unit", doc.vehicle)
    ws = frappe.get_single("Workshop Settings")

    svc_date = getdate(getattr(doc, "posting_date", None) or nowdate())
    if veh.last_service_date and getdate(veh.last_service_date) >= svc_date:
        return

    odo = cint(getattr(doc, "odometer_out", None) or getattr(doc, "odometer_in", None) or getattr(veh, "current_odometer", 0))
    int_km = cint(getattr(veh, "service_interval_km", 0) or getattr(ws, "default_service_interval_km", 15000) or 15000)
    int_mo = cint(getattr(veh, "service_interval_months", 0) or getattr(ws, "default_service_interval_months", 12) or 12)

    next_date = add_months(svc_date, int_mo)
    next_km = (odo + int_km) if odo > 0 else 0

    frappe.db.set_value("Vehicle Unit", veh.name, {
        "current_odometer": max(odo, cint(getattr(veh, "current_odometer", 0))),
        "last_service_date": svc_date,
        "last_service_odometer": odo,
        "next_service_due_date": next_date,
        "next_service_due_km": next_km,
        "last_reminder_sent_on": None,
    }, update_modified=False)

def _get_vehicle_owner_contact(veh):
    cust_id = getattr(veh, "customer", None)
    if not cust_id or not frappe.db.exists("Customer", cust_id):
        return None
    from workshop_dealership.customer_alerts import _get_customer_contact
    info = _get_customer_contact(cust_id)
    info["customer_id"] = cust_id
    return info

def _send_reminder_for_vehicle(veh, company_name, webhook_url="", force_manual=0):
    contact = _get_vehicle_owner_contact(veh)
    if not contact:
        return None

    reg = (getattr(veh, "registration_number", None) or veh.name).strip()
    make_model = f"{getattr(veh, 'make', '') or ''} {getattr(veh, 'model', '') or ''}".strip() or "Vehicle"
    due_date_str = formatdate(getdate(veh.next_service_due_date), "dd MMM yyyy") if getattr(veh, "next_service_due_date", None) else ""
    due_km = cint(getattr(veh, "next_service_due_km", 0))

    due_parts = []
    if due_date_str:
        due_parts.append(f"Date: *{due_date_str}*")
    if due_km > 0:
        due_parts.append(f"Odometer: *{due_km:,} km*")
    due_summary = " or ".join(due_parts) if due_parts else "shortly"

    wa_text = (
        f"Good day {contact['name']}, friendly service reminder from *{company_name}*!\n\n"
        f"Your *{make_model}* (*{reg}*) is due for its scheduled maintenance ({due_summary}).\n"
        f"Reply to this message or call us to book your service bay slot at your convenience."
    )

    if contact["email"]:
        html_body = f"""
        <div style="font-family:Arial,sans-serif;max-width:580px;color:#1e293b;border:1px solid #cbd5e1;border-radius:8px;overflow:hidden;">
            <div style="background:#0f172a;color:#ffffff;padding:14px 18px;">
                <h3 style="margin:0;font-size:16px;">{company_name} — Scheduled Service Reminder</h3>
            </div>
            <div style="padding:16px 18px;font-size:14px;line-height:1.55;">
                <p>Good day <b>{contact['name']}</b>,</p>
                <p>Your <b>{make_model} ({reg})</b> is due for its scheduled maintenance (<b>{due_summary.replace('*', '')}</b>).</p>
                <p style="margin-bottom:0;">Please reply to this email or contact our service desk to book your preferred date and time.</p>
            </div>
        </div>
        """
        try:
            frappe.sendmail(
                recipients=[contact["email"]],
                subject=f"{company_name}: Service Due Reminder — {make_model} ({reg})",
                message=html_body,
                now=True
            )
        except Exception:
            frappe.log_error(frappe.get_traceback(), "Service Interval Reminder Email Error")

    wa_url = ""
    if contact["phone"]:
        if webhook_url:
            try:
                requests.post(webhook_url, json={"phone": contact["phone"], "message": wa_text}, timeout=8)
            except Exception:
                frappe.log_error(frappe.get_traceback(), "Service Interval Reminder WhatsApp Error")
        wa_url = f"https://wa.me/{contact['phone']}?text={urllib.parse.quote(wa_text)}"

    frappe.db.set_value("Vehicle Unit", veh.name, "last_reminder_sent_on", nowdate(), update_modified=False)
    veh.add_comment("Comment", text=f"<b>Service Interval Reminder Sent</b> to <b>{contact['name']}</b> ({contact['email'] or contact['phone'] or 'No contact'}).")

    return {"wa_url": wa_url, "wa_text": wa_text, "email": contact["email"]}

@frappe.whitelist()
def run_daily_service_reminders(force_manual=0):
    ws = frappe.get_single("Workshop Settings")
    if not cint(force_manual) and not cint(getattr(ws, "enable_service_reminders", 0)):
        return {"status": "disabled"}

    today_dt = getdate(nowdate())
    lead_days = cint(getattr(ws, "reminder_lead_days", 14) or 14)
    lead_km = cint(getattr(ws, "reminder_lead_km", 1000) or 1000)
    cutoff_date = add_days(today_dt, lead_days)
    company_name = frappe.db.get_single_value("Global Defaults", "default_company") or "Our Workshop"
    webhook = (getattr(ws, "digest_whatsapp_webhook_url", None) or "").strip()

    vehicles = frappe.get_all(
        "Vehicle Unit",
        filters={"ownership_type": ["!=", "Sold"]},
        fields=["name", "customer", "next_service_due_date", "next_service_due_km", "current_odometer", "last_reminder_sent_on"]
    )

    sent_count = 0
    for v in vehicles:
        if not v.customer:
            continue
        # Skip if reminder already sent within the last 60 days for this service cycle
        if v.last_reminder_sent_on and (today_dt - getdate(v.last_reminder_sent_on)).days < 60:
            continue

        due_by_date = bool(v.next_service_due_date and getdate(v.next_service_due_date) <= cutoff_date)
        due_by_km = bool(cint(v.next_service_due_km) > 0 and cint(v.current_odometer) >= (cint(v.next_service_due_km) - lead_km))

        if due_by_date or due_by_km:
            veh_doc = frappe.get_doc("Vehicle Unit", v.name)
            if _send_reminder_for_vehicle(veh_doc, company_name, webhook_url=webhook):
                sent_count += 1

    frappe.db.commit()
    return {"status": "completed", "reminders_sent": sent_count}

@frappe.whitelist()
def send_manual_vehicle_service_reminder(vehicle_name):
    veh = frappe.get_doc("Vehicle Unit", vehicle_name)
    if not getattr(veh, "customer", None):
        frappe.throw("Please link a Customer (Owner) on this Vehicle Unit first.")
    ws = frappe.get_single("Workshop Settings")
    company_name = frappe.db.get_single_value("Global Defaults", "default_company") or "Our Workshop"
    webhook = (getattr(ws, "digest_whatsapp_webhook_url", None) or "").strip()
    res = _send_reminder_for_vehicle(veh, company_name, webhook_url=webhook, force_manual=1)
    frappe.db.commit()
    return res
