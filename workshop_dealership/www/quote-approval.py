import hashlib
import hmac
import frappe
from frappe.utils import flt, now_datetime

no_cache = 1

def generate_quote_token(qtn_name):
    secret = (frappe.local.conf.get("encryption_key") or frappe.db.get_single_value("System Settings", "creation") or "a1its-workshop-secret").encode("utf-8")
    return hmac.new(secret, (qtn_name or "").encode("utf-8"), hashlib.sha256).hexdigest()[:24]

def get_quote_approval_url(qtn_name):
    token = generate_quote_token(qtn_name)
    return frappe.utils.get_url(f"/quote-approval?qtn={qtn_name}&token={token}")

def get_context(context):
    qtn_name = (frappe.form_dict.get("qtn") or "").strip()
    token = (frappe.form_dict.get("token") or "").strip()

    context.valid = False
    context.error_msg = ""

    if not qtn_name or not frappe.db.exists("Quotation", qtn_name):
        context.error_msg = "Quotation not found or link is invalid."
        return

    expected_token = generate_quote_token(qtn_name)
    if not hmac.compare_digest(token, expected_token):
        context.error_msg = "Security token invalid. Please use the exact link sent in your email or WhatsApp message."
        return

    qtn = frappe.get_doc("Quotation", qtn_name)
    if qtn.docstatus == 2:
        context.error_msg = "This quotation has been cancelled."
        return

    comp_name = qtn.company or frappe.db.get_single_value("Global Defaults", "default_company") or "Workshop"
    comp = frappe.db.get_value("Company", comp_name, ["company_name", "tax_id", "phone_no", "email"], as_dict=True) or {}

    context.valid = True
    context.qtn = qtn
    context.token = token
    context.company_name = comp.get("company_name") or comp_name
    context.company_vat = comp.get("tax_id") or ""
    context.company_phone = comp.get("phone_no") or ""
    context.portal_status = getattr(qtn, "custom_portal_approval_status", None) or "Pending"
    context.vehicle_reg = getattr(qtn, "custom_registration_number", None) or getattr(qtn, "custom_vehicle_unit", None) or ""
    context.vehicle_model = getattr(qtn, "custom_vehicle_model", None) or ""
    context.vin_number = getattr(qtn, "custom_vin_number", None) or ""
    context.odometer_in = getattr(qtn, "custom_odometer_in", None) or ""
    context.work_to_be_done = getattr(qtn, "custom_work_to_be_done", None) or ""

@frappe.whitelist(allow_guest=True)
def submit_quote_decision(qtn_name, token, decision, approver_name="", customer_notes=""):
    if not qtn_name or not frappe.db.exists("Quotation", qtn_name):
        frappe.throw("Quotation not found.")

    expected_token = generate_quote_token(qtn_name)
    if not hmac.compare_digest((token or "").strip(), expected_token):
        frappe.throw("Invalid security token.")

    if decision not in ("Approved", "Declined"):
        frappe.throw("Invalid decision.")

    approver_name = (approver_name or "").strip()
    if not approver_name:
        frappe.throw("Please enter your Full Name to confirm.")

    qtn = frappe.get_doc("Quotation", qtn_name)
    if qtn.docstatus == 2:
        frappe.throw("This quotation has been cancelled.")

    current_status = getattr(qtn, "custom_portal_approval_status", None) or "Pending"
    if current_status in ("Approved", "Declined"):
        return {"status": current_status, "message": f"This quotation was already marked as {current_status}."}

    stamp = now_datetime().strftime("%d %b %Y %H:%M")
    frappe.db.set_value("Quotation", qtn.name, {
        "custom_portal_approval_status": decision,
        "custom_portal_approved_by": f"{approver_name} ({stamp})",
        "custom_portal_customer_notes": (customer_notes or "").strip(),
    }, update_modified=False)

    qtn.add_comment(
        "Comment",
        text=f"<b>Customer Online Portal Decision: {decision.upper()}</b><br>By: <b>{frappe.utils.escape_html(approver_name)}</b> on {stamp}<br>Notes/Ref: {frappe.utils.escape_html(customer_notes or 'None')}"
    )

    # Notify Quotation Owner / Service Advisor
    if qtn.owner and frappe.db.exists("User", qtn.owner):
        frappe.get_doc({
            "doctype": "Notification Log",
            "subject": f"Customer {decision} Quotation {qtn.name} ({qtn.customer_name})",
            "for_user": qtn.owner,
            "type": "Alert",
            "document_type": "Quotation",
            "document_name": qtn.name,
            "email_content": f"<b>{approver_name}</b> has <b>{decision}</b> Quotation <b>{qtn.name}</b> online."
        }).insert(ignore_permissions=True)

    # If Approved and a Workshop Job Card is already linked, unlock Internal Approval & trigger Material Requests
    if decision == "Approved":
        jc_name = getattr(qtn, "custom_job_card", None) or frappe.db.get_value("Workshop Job Card", {"quotation_ref": qtn.name, "docstatus": 0}, "name")
        if jc_name and frappe.db.exists("Workshop Job Card", jc_name):
            jc = frappe.get_doc("Workshop Job Card", jc_name)
            if jc.docstatus == 0:
                jc.internal_approval_received = 1
                jc.approval_reference = f"Online Portal Approval: {approver_name}"[:140]
                if jc.status == "Waiting Quote Approval":
                    has_unissued = any(not p.is_issued and not p.is_returned for p in jc.parts)
                    jc.status = "Waiting Parts" if has_unissued else "Check-In"
                jc.save(ignore_permissions=True)
                jc.add_comment("Comment", text=f"<b>Unlocked via Customer Online Quote Approval</b> by <b>{frappe.utils.escape_html(approver_name)}</b>.")

    frappe.db.commit()
    return {"status": decision, "message": f"Thank you, {approver_name}. Your response ({decision}) has been recorded."}
