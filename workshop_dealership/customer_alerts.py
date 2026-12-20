import urllib.parse
import requests
import frappe
from frappe.utils import cint, flt

def _format_za_phone(raw_phone):
    digits = "".join(ch for ch in (raw_phone or "") if ch.isdigit())
    if not digits:
        return ""
    if digits.startswith("0") and len(digits) == 10:
        return "27" + digits[1:]
    return digits

def _get_customer_contact(customer_id):
    if not customer_id or not frappe.db.exists("Customer", customer_id):
        return {"name": "Valued Customer", "email": "", "phone": ""}

    cust = frappe.get_doc("Customer", customer_id)
    email = (getattr(cust, "email_id", None) or "").strip()
    phone = (getattr(cust, "mobile_no", None) or "").strip()

    if not email or not phone:
        links = frappe.get_all("Dynamic Link", filters={"link_doctype": "Customer", "link_name": customer_id, "parenttype": "Contact"}, pluck="parent")
        for cname in links:
            c = frappe.db.get_value("Contact", cname, ["email_id", "mobile_no", "phone"], as_dict=True) or {}
            if not email and c.get("email_id"):
                email = c["email_id"].strip()
            if not phone and (c.get("mobile_no") or c.get("phone")):
                phone = (c.get("mobile_no") or c.get("phone")).strip()
            if email and phone:
                break

    return {
        "name": cust.customer_name or customer_id,
        "email": email,
        "phone": _format_za_phone(phone),
    }

def _build_milestone_message(milestone, company_name, cust_name, ref_doc, vehicle_label="", total_amt=0.0):
    titles = {
        "CHECKIN": ("Vehicle Checked In", f"Good day {cust_name}, your vehicle *{vehicle_label}* has been checked into *{company_name}* under Job Card *{ref_doc}*. We will keep you updated as soon as our inspection & estimate are ready."),
        "QUOTE": ("Repair Quotation Ready", f"Good day {cust_name}, your repair quotation *{ref_doc}* for vehicle *{vehicle_label}* is ready for approval (Total: *R {flt(total_amt):,.2f}* Incl. VAT). Review & approve online here: {frappe.get_attr('workshop_dealership.www.quote_approval.get_quote_approval_url')(ref_doc)}"),
        "IN_PROGRESS": ("Parts Arrived — Repair In Progress", f"Good day {cust_name}, good news! All required parts for your vehicle *{vehicle_label}* (Job Card *{ref_doc}*) have arrived and our technician is actively working on your vehicle."),
        "READY": ("Vehicle Ready for Collection", f"Good day {cust_name}, your vehicle *{vehicle_label}* (Job Card *{ref_doc}*) has passed final Quality Control and is *READY FOR COLLECTION* at *{company_name}*. Total Due: *R {flt(total_amt):,.2f}* Incl. VAT."),
    }
    return titles.get(milestone, ("Workshop Update", f"Good day {cust_name}, update on *{ref_doc}* ({vehicle_label}) from *{company_name}*."))

def _dispatch_customer_alert(company, customer_id, milestone, ref_doctype, ref_name, vehicle_label="", total_amt=0.0, force_manual=0):
    ws = frappe.get_single("Workshop Settings")
    if not cint(force_manual) and not cint(getattr(ws, "enable_customer_status_alerts", 0)):
        return None

    # Prevent duplicate automated alerts for the same milestone on the same document
    marker = f"[CUST-ALERT:{milestone}]"
    if not cint(force_manual):
        already_sent = frappe.db.exists("Comment", {"reference_doctype": ref_doctype, "reference_name": ref_name, "content": ["like", f"%{marker}%"]})
        if already_sent:
            return None

    contact = _get_customer_contact(customer_id)
    company_name = company or frappe.db.get_single_value("Global Defaults", "default_company") or "Our Workshop"
    subject_short, wa_text = _build_milestone_message(milestone, company_name, contact["name"], ref_name, vehicle_label, total_amt)
    subject = f"{company_name}: {subject_short} ({vehicle_label or ref_name})"

    # 1. Send Email if customer email exists
    if contact["email"]:
        html_msg = f"""
        <div style="font-family:Arial,sans-serif;max-width:580px;color:#1e293b;border:1px solid #cbd5e1;border-radius:8px;overflow:hidden;">
            <div style="background:#0f172a;color:#ffffff;padding:14px 18px;">
                <h3 style="margin:0;font-size:16px;">{company_name} — {subject_short}</h3>
            </div>
            <div style="padding:16px 18px;font-size:14px;line-height:1.55;">
                <p style="margin-top:0;">{wa_text.replace('*', '<b>').replace('</b>', '</b>')}</p>
                <p style="margin-bottom:0;color:#64748b;font-size:12px;">Reference: <b>{ref_name}</b> &bull; Vehicle: <b>{vehicle_label or 'N/A'}</b></p>
            </div>
        </div>
        """
        try:
            frappe.sendmail(recipients=[contact["email"]], subject=subject, message=html_msg, now=True)
        except Exception:
            frappe.log_error(frappe.get_traceback(), "Customer Status Alert Email Error")

    # 2. Send WhatsApp via Webhook (if configured) + generate wa.me/ URL
    webhook = (getattr(ws, "digest_whatsapp_webhook_url", None) or "").strip()
    wa_url = ""
    if contact["phone"]:
        if webhook:
            try:
                requests.post(webhook, json={"phone": contact["phone"], "message": wa_text}, timeout=8)
            except Exception:
                frappe.log_error(frappe.get_traceback(), "Customer WhatsApp Webhook Error")
        wa_url = f"https://wa.me/{contact['phone']}?text={urllib.parse.quote(wa_text)}"

    # Stamp milestone marker in timeline comments
    doc = frappe.get_doc(ref_doctype, ref_name)
    doc.add_comment("Comment", text=f"{marker} Sent <b>{subject_short}</b> alert to <b>{contact['name']}</b> ({contact['email'] or contact['phone'] or 'No contact'}).")

    return {"wa_url": wa_url, "wa_text": wa_text, "email": contact["email"], "phone": contact["phone"]}

def on_job_card_status_alert(doc, method=None):
    if not getattr(doc, "customer", None):
        return
    ws = frappe.get_single("Workshop Settings")
    if not cint(getattr(ws, "enable_customer_status_alerts", 0)):
        return

    veh_label = getattr(doc, "vehicle", None) or ""
    company = getattr(doc, "company", None)
    total_amt = flt(getattr(doc, "grand_total", 0))

    if doc.status == "Check-In" and cint(getattr(ws, "alert_cust_on_checkin", 0)):
        _dispatch_customer_alert(company, doc.customer, "CHECKIN", "Workshop Job Card", doc.name, veh_label, total_amt)
    elif doc.status == "In Progress" and cint(getattr(ws, "alert_cust_on_parts_arrived", 0)):
        _dispatch_customer_alert(company, doc.customer, "IN_PROGRESS", "Workshop Job Card", doc.name, veh_label, total_amt)
    elif doc.status == "Ready" and cint(getattr(ws, "alert_cust_on_vehicle_ready", 0)):
        _dispatch_customer_alert(company, doc.customer, "READY", "Workshop Job Card", doc.name, veh_label, total_amt)

def on_quotation_submit_alert(doc, method=None):
    if getattr(doc, "quotation_to", None) != "Customer" or not getattr(doc, "party_name", None):
        return
    ws = frappe.get_single("Workshop Settings")
    if not cint(getattr(ws, "enable_customer_status_alerts", 0)) or not cint(getattr(ws, "alert_cust_on_quote_ready", 0)):
        return

    veh_label = getattr(doc, "custom_registration_number", None) or getattr(doc, "custom_vehicle_unit", None) or ""
    _dispatch_customer_alert(getattr(doc, "company", None), doc.party_name, "QUOTE", "Quotation", doc.name, veh_label, flt(doc.grand_total))

@frappe.whitelist()
def send_manual_job_card_whatsapp(job_card_name):
    jc = frappe.get_doc("Workshop Job Card", job_card_name)
    if not jc.customer:
        frappe.throw("Please select a Customer on this Job Card first.")
    milestone_map = {"Check-In": "CHECKIN", "In Progress": "IN_PROGRESS", "Ready": "READY"}
    ms = milestone_map.get(jc.status, "READY" if jc.status == "Quality Control" else "CHECKIN")
    return _dispatch_customer_alert(getattr(jc, "company", None), jc.customer, ms, "Workshop Job Card", jc.name, jc.vehicle or "", flt(jc.grand_total), force_manual=1)

@frappe.whitelist()
def get_quotation_whatsapp_approval_link(qtn_name):
    qtn = frappe.get_doc("Quotation", qtn_name)
    portal_url = frappe.get_attr("workshop_dealership.www.quote_approval.get_quote_approval_url")(qtn.name)
    contact = _get_customer_contact(qtn.party_name if qtn.quotation_to == "Customer" else None)
    veh_label = getattr(qtn, "custom_registration_number", None) or getattr(qtn, "custom_vehicle_unit", None) or ""
    company_name = qtn.company or frappe.db.get_single_value("Global Defaults", "default_company") or "Our Workshop"
    msg = (
        f"Good day {contact['name']}, your repair quotation *{qtn.name}* "
        f"{'for vehicle *' + veh_label + '* ' if veh_label else ''}"
        f"from *{company_name}* is ready (Total: *R {flt(qtn.grand_total):,.2f}* Incl. VAT).\n\n"
        f"Please review and approve or decline online here:\n{portal_url}"
    )
    wa_url = f"https://wa.me/{contact['phone']}?text={urllib.parse.quote(msg)}" if contact["phone"] else ""
    return {"portal_url": portal_url, "wa_url": wa_url, "message": msg}
