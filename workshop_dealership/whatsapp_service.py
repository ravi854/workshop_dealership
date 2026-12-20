import re
import requests
import frappe
from frappe.utils import flt

def normalize_sa_phone(raw_phone):
    """Converts South African local numbers (e.g. 082 123 4567) to international 27821234567 format."""
    digits = re.sub(r"\D", "", str(raw_phone or ""))
    if not digits:
        return ""
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("0") and len(digits) == 10:
        return "27" + digits[1:]
    if len(digits) == 9 and digits[0] in ("6", "7", "8"):
        return "27" + digits
    return digits

def _get_job_customer_context(jc):
    cust_name = "Valued Customer"
    raw_phone = ""
    if jc.customer:
        cust = frappe.db.get_value("Customer", jc.customer, ["customer_name", "mobile_no"], as_dict=True) or {}
        cust_name = cust.get("customer_name") or jc.customer
        raw_phone = cust.get("mobile_no") or ""
        if not raw_phone:
            contact_name = frappe.db.get_value(
                "Dynamic Link",
                {"link_doctype": "Customer", "link_name": jc.customer, "parenttype": "Contact"},
                "parent"
            )
            if contact_name:
                raw_phone = frappe.db.get_value("Contact", contact_name, "mobile_no") or frappe.db.get_value("Contact", contact_name, "phone") or ""

    veh = frappe.db.get_value("Vehicle Unit", jc.vehicle, ["registration_number", "make", "model"], as_dict=True) if jc.vehicle else {}
    reg_no = (veh or {}).get("registration_number") or jc.vehicle or "your vehicle"
    car_desc = " ".join(filter(None, [(veh or {}).get("make"), (veh or {}).get("model")]))
    vehicle_label = f"{reg_no} ({car_desc})" if car_desc else reg_no

    return {
        "customer_name": cust_name,
        "phone_27": normalize_sa_phone(raw_phone),
        "raw_phone": raw_phone,
        "reg_no": reg_no,
        "vehicle_label": vehicle_label,
        "grand_total": flt(jc.grand_total)
    }

@frappe.whitelist()
def get_whatsapp_message_payload(job_card_name, custom_status=None):
    """Builds a pre-filled South African WhatsApp message & wa.me/ URL for the Job Card."""
    jc = frappe.get_doc("Workshop Job Card", job_card_name)
    ctx = _get_job_customer_context(jc)
    comp_name = frappe.db.get_default("company") or "Our Workshop"
    status = custom_status or jc.status

    if status == "Waiting Parts":
        msg = (
            f"Hi {ctx['customer_name']}, update from {comp_name} regarding your vehicle {ctx['vehicle_label']} "
            f"(Job Card: {jc.name}): we are currently awaiting parts to arrive and will notify you as soon as they are fitted."
        )
    elif status == "Quality Control":
        msg = (
            f"Hi {ctx['customer_name']}, repairs on your vehicle {ctx['vehicle_label']} ({jc.name}) are complete "
            f"and it is now undergoing final Quality Control & road-testing at {comp_name}."
        )
    elif status in ("Ready", "Invoiced"):
        inv_ref = jc.customer_invoice_ref or jc.name
        msg = (
            f"Good news {ctx['customer_name']}! Your vehicle {ctx['vehicle_label']} is READY for collection at {comp_name}. "
            f"Total payable: R {ctx['grand_total']:,.2f} (Incl. VAT). Ref: {inv_ref}."
        )
    else:
        msg = (
            f"Hi {ctx['customer_name']}, thank you for booking your vehicle {ctx['vehicle_label']} with {comp_name}. "
            f"Your Job Card reference is {jc.name} (Status: {status})."
        )

    return {
        "customer_name": ctx["customer_name"],
        "phone_27": ctx["phone_27"],
        "message": msg,
        "wa_url": f"https://wa.me/{ctx['phone_27']}?text={frappe.utils.quote(msg)}" if ctx["phone_27"] else ""
    }

@frappe.whitelist()
def send_meta_cloud_message(job_card_name, status_override=None):
    """Sends a Meta WhatsApp Cloud API message (template or text) and logs the result on the Job Card."""
    ws = frappe.get_single("Workshop Settings")
    if not getattr(ws, "enable_meta_whatsapp", 0):
        return {"sent": False, "reason": "Meta Cloud API is disabled in Workshop Settings."}

    phone_id = (ws.meta_phone_number_id or "").strip()
    token = ws.get_password("meta_access_token") if ws.meta_access_token else ""
    api_ver = (ws.meta_api_version or "v21.0").strip()

    if not phone_id or not token:
        return {"sent": False, "reason": "Missing Meta Phone Number ID or Access Token."}

    jc = frappe.get_doc("Workshop Job Card", job_card_name)
    ctx = _get_job_customer_context(jc)
    if not ctx["phone_27"]:
        return {"sent": False, "reason": f"No mobile number found for customer {ctx['customer_name']}."}

    status = status_override or jc.status
    url = f"https://facebook.com{api_ver}/{phone_id}/messages"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    if status == "Waiting Parts":
        payload = {
            "messaging_product": "whatsapp",
            "to": ctx["phone_27"],
            "type": "template",
            "template": {
                "name": (ws.tpl_waiting_parts or "workshop_waiting_parts").strip(),
                "language": {"code": "en"},
                "components": [{
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": ctx["customer_name"]},
                        {"type": "text", "text": ctx["vehicle_label"]},
                        {"type": "text", "text": jc.name}
                    ]
                }]
            }
        }
    elif status in ("Ready", "Invoiced"):
        payload = {
            "messaging_product": "whatsapp",
            "to": ctx["phone_27"],
            "type": "template",
            "template": {
                "name": (ws.tpl_vehicle_ready or "workshop_vehicle_ready").strip(),
                "language": {"code": "en"},
                "components": [{
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": ctx["customer_name"]},
                        {"type": "text", "text": ctx["vehicle_label"]},
                        {"type": "text", "text": f"{ctx['grand_total']:,.2f}"},
                        {"type": "text", "text": jc.customer_invoice_ref or jc.name}
                    ]
                }]
            }
        }
    else:
        return {"sent": False, "reason": f"No auto-template configured for status '{status}'."}

    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=12)
        data = resp.json()
        if resp.status_code in (200, 201):
            msg_id = ((data.get("messages") or [{}])[0]).get("id", "OK")
            jc.add_comment("Comment", text=f"<b>WhatsApp Sent (Meta API)</b> to +{ctx['phone_27']} [{status}] — ID: {msg_id}")
            return {"sent": True, "message_id": msg_id}
        else:
            err = ((data.get("error") or {}).get("message")) or str(data)
            jc.add_comment("Comment", text=f"<span style='color:#dc2626;'><b>WhatsApp Failed (Meta API):</b> {err}</span>")
            return {"sent": False, "reason": err}
    except Exception as e:
        return {"sent": False, "reason": str(e)}

def trigger_whatsapp_on_status_change(doc, method=None):
    """Hooked to Workshop Job Card on_change: fires Meta Cloud API alert when status moves to Waiting Parts or Ready."""
    if getattr(doc, "docstatus", 0) != 0:
        return
    if doc.status not in ("Waiting Parts", "Ready"):
        return

    cache_key = f"ws_wa_sent:{doc.name}:{doc.status}"
    if frappe.cache.get_value(cache_key):
        return

    ws_enabled = frappe.db.get_single_value("Workshop Settings", "enable_meta_whatsapp")
    if not ws_enabled:
        return

    res = send_meta_cloud_message(doc.name, status_override=doc.status)
    if res.get("sent"):
        frappe.cache.set_value(cache_key, 1, expires_in_sec=3600)
