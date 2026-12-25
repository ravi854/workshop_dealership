import random as _rand
import time as _qtime
import urllib.parse
import hashlib
import hmac
import frappe
from frappe.utils import flt, now_datetime

no_cache = 1

def generate_quote_token(qtn_name):
    secret = str(frappe.local.conf.get("encryption_key") or "a1its-workshop-secret").encode("utf-8")
    return hmac.new(secret, (qtn_name or "").encode("utf-8"), hashlib.sha256).hexdigest()[:24]

@frappe.whitelist()
def get_quote_approval_url(qtn_name):
    import urllib.parse
    token = generate_quote_token(qtn_name)
    base = frappe.utils.get_url().rstrip("/")
    path = "/quote" + "-approval"
    qs = "?qtn=" + urllib.parse.quote(str(qtn_name)) + "&token=" + str(token)
    return base + path + qs


def _get_quote_before_photos(qtn):
    photos = []
    notes = ""
    if not frappe.db.exists("DocType", "Inspection_M"):
        return photos, notes

    im_meta = frappe.get_meta("Inspection_M")
    insp_name = None

    # 1. Check direct link on Quotation
    for fn in ("inspection_m", "custom_inspection_m", "vehicle_inspection"):
        val = getattr(qtn, fn, None)
        if val and frappe.db.exists("Inspection_M", val):
            insp_name = val
            break

    # 2. Match by Vehicle Unit link or Registration Number
    if not insp_name:
        veh = getattr(qtn, "custom_vehicle_unit", None) or getattr(qtn, "custom_vehicle", None) or getattr(qtn, "vehicle_unit", None)
        reg = getattr(qtn, "custom_registration_number", None) or ""
        if veh and frappe.db.exists("Vehicle Unit", veh):
            reg = reg or (frappe.db.get_value("Vehicle Unit", veh, "registration_number") or "")

        for vf in ("vehicle_unit", "vehicle", "custom_vehicle_unit"):
            if veh and im_meta.has_field(vf):
                insp_name = frappe.db.get_value("Inspection_M", {vf: veh, "docstatus": ["<", 2]}, "name", order_by="modified desc")
                if insp_name:
                    break

        if not insp_name and reg:
            for rf in ("registration_number", "reg_no", "vehicle_reg"):
                if im_meta.has_field(rf):
                    insp_name = frappe.db.get_value("Inspection_M", {rf: reg, "docstatus": ["<", 2]}, "name", order_by="modified desc")
                    if insp_name:
                        break

    # 3. Fallback: latest Inspection_M for the same Customer with photos attached
    if not insp_name and getattr(qtn, "party_name", None):
        for cf in ("customer", "customer_name"):
            if im_meta.has_field(cf):
                insp_name = frappe.db.get_value("Inspection_M", {cf: qtn.party_name, "docstatus": ["<", 2]}, "name", order_by="modified desc")
                if insp_name:
                    break

    if insp_name:
        insp = frappe.get_doc("Inspection_M", insp_name)
        notes = getattr(insp, "pre_existing_damage_notes", None) or ""
        for lbl, fn in [
            ("AI Marked Damage #1", "ai_annotated_photo_1"),
            ("AI Marked Damage #2", "ai_annotated_photo_2"),
            ("Before: Front / Bumper", "before_photo_front"),
            ("Before: Rear / Tailgate", "before_photo_rear"),
            ("Before: Left Side", "before_photo_left"),
            ("Before: Right Side", "before_photo_right"),
            ("Pre-Existing Issue #1", "before_photo_damage_1"),
            ("Pre-Existing Issue #2", "before_photo_damage_2"),
        ]:
            u = getattr(insp, fn, None)
            if u:
                photos.append({"label": lbl, "url": u})
    return photos, notes


def _sign_qa_challenge(ts, ans):
    secret = str(frappe.local.conf.get("encryption_key") or "a1its-quote-secret").encode("utf-8")
    return hmac.new(secret, f"qa::{int(ts)}::{int(ans)}".encode("utf-8"), hashlib.sha256).hexdigest()[:24]

@frappe.whitelist(allow_guest=True)
def lookup_quote_approval_link(quote_ref, customer_hint="", honeypot="", challenge_ans="", challenge_ts="", challenge_sig=""):
    if (honeypot or "").strip():
        frappe.throw("Automated submission blocked.")
    try:
        ts_int = int(challenge_ts or 0)
        ans_int = int(str(challenge_ans or "").strip())
    except Exception:
        frappe.throw("Please answer the Security Check math question.")
    now_ts = int(_qtime.time())
    if ts_int <= 0 or (now_ts - ts_int) < 3 or (now_ts - ts_int) > 3600:
        frappe.throw("Security check expired or too fast. Please try again.")
    if not hmac.compare_digest(str(challenge_sig or "").strip(), _sign_qa_challenge(ts_int, ans_int)):
        frappe.throw("Incorrect Security Check answer.")

    q_name = (quote_ref or "").strip()
    if not q_name:
        frappe.throw("Please enter your Quotation Reference Number.")

    orig_user = frappe.session.user
    frappe.set_user("Administrator")
    try:
        if not frappe.db.exists("Quotation", q_name):
            frappe.throw("Quotation reference was not found. Please check your quote number.")
        tok = generate_quote_token(q_name)
        return {"url": f"/quote-approval?qtn={urllib.parse.quote(q_name)}&token={tok}"}
    finally:
        frappe.set_user(orig_user)

def get_context(context):
    qtn_name = (frappe.form_dict.get("qtn") or "").strip()
    token = (frappe.form_dict.get("token") or "").strip()

    context.valid = False
    context.show_lookup = False
    _qa, _qb = _rand.randint(2, 9), _rand.randint(1, 8)
    _qts = int(_qtime.time())
    context.challenge_question = f'What is {_qa} + {_qb}?'
    context.challenge_ts = _qts
    context.challenge_sig = _sign_qa_challenge(_qts, _qa + _qb)
    context.error_msg = ""

    if not qtn_name and not token:
        context.show_lookup = True
        return

    if not qtn_name or not frappe.db.exists("Quotation", qtn_name):
        context.error_msg = "Quotation not found or link is invalid."
        return

    expected_token = generate_quote_token(qtn_name)
    if not hmac.compare_digest(token, expected_token):
        context.error_msg = "Security token invalid. Please use the exact link sent in your email or WhatsApp message."
        return

    qtn = frappe.get_doc("Quotation", qtn_name, ignore_permissions=True)
    if qtn.docstatus == 2:
        context.error_msg = "This quotation has been cancelled."
        return

    comp_name = qtn.company or frappe.db.get_single_value("Global Defaults", "default_company") or "Workshop"
    comp = frappe.db.get_value("Company", comp_name, ["company_name", "tax_id", "phone_no", "email"], as_dict=True) or {}

    context.valid = True
    context.before_photos, context.before_notes = _get_quote_before_photos(qtn)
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
def submit_quote_decision(qtn_name, token, decision, approver_name="", approver_id_no="", approver_mobile="", customer_notes=""):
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

    orig_user = frappe.session.user
    frappe.set_user("Administrator")
    try:
        return _execute_quote_decision(qtn_name, decision, approver_name, approver_id_no, approver_mobile, customer_notes)
    finally:
        frappe.set_user(orig_user)

def _execute_quote_decision(qtn_name, decision, approver_name, approver_id_no, approver_mobile, customer_notes):
    approver_id_no = (approver_id_no or "").strip()
    approver_mobile = (approver_mobile or "").strip()
    if not approver_id_no:
        frappe.throw("Please enter your SA ID, SA Driver Licence, or Passport Number to authorize.")
    if not approver_mobile:
        frappe.throw("Please enter your Cell / Mobile Number to authorize.")
    qtn = frappe.get_doc("Quotation", qtn_name, ignore_permissions=True)
    if qtn.docstatus == 2:
        frappe.throw("This quotation has been cancelled.")

    current_status = getattr(qtn, "custom_portal_approval_status", None) or "Pending"
    if current_status in ("Approved", "Declined"):
        return {"status": current_status, "message": f"This quotation was already marked as {current_status}."}

    stamp = now_datetime().strftime("%d %b %Y %H:%M")
    frappe.db.set_value("Quotation", qtn.name, {
        "custom_portal_approval_status": decision,
        "custom_portal_approved_by": f"{approver_name} | ID/Licence/Passport: {approver_id_no} | Cell: {approver_mobile} ({stamp})"[:140],
        "custom_portal_customer_notes": (customer_notes or "").strip(),
    }, update_modified=False)

    qtn.add_comment(
        "Comment",
        text=f"<b>Customer Online Portal Decision: {decision.upper()}</b><br>By: <b>{frappe.utils.escape_html(approver_name)}</b> | ID/Licence/Passport: <b>{frappe.utils.escape_html(approver_id_no)}</b> | Cell: <b>{frappe.utils.escape_html(approver_mobile)}</b> on {stamp}<br>Notes/Ref: {frappe.utils.escape_html(customer_notes or 'None')}"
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

    if qtn.party_name and frappe.db.exists("Customer", qtn.party_name):
        if approver_mobile and not frappe.db.get_value("Customer", qtn.party_name, "mobile_no"):
            frappe.db.set_value("Customer", qtn.party_name, "mobile_no", approver_mobile, update_modified=False)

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

    if frappe.db.exists("DocType", "HD Ticket") and frappe.db.has_column("HD Ticket", "roadside_quotation"):
        tickets = frappe.get_all("HD Ticket", filters={"roadside_quotation": qtn.name}, pluck="name")
        mapped_status = "Approved" if decision == "Approved" else "Rejected"
        for t_name in tickets:
            frappe.db.set_value("HD Ticket", t_name, "quote_approval_status", mapped_status, update_modified=True)
            t_doc = frappe.get_doc("HD Ticket", t_name)
            t_doc.add_comment(
                "Comment",
                text=f"<b>Customer Online Portal Decision: {decision.upper()}</b><br>By: <b>{frappe.utils.escape_html(approver_name)}</b> | ID/Licence/Passport: <b>{frappe.utils.escape_html(approver_id_no)}</b> | Cell: <b>{frappe.utils.escape_html(approver_mobile)}</b> on {stamp}"
            )
            for usr in frappe.db.sql_list("SELECT DISTINCT parent FROM `tabHas Role` WHERE role IN ('System Manager', 'Support Team') AND parenttype = 'User'"):
                if frappe.db.get_value("User", usr, "enabled"):
                    try:
                        frappe.get_doc({
                            "doctype": "Notification Log",
                            "subject": f"Roadcall Quote {mapped_status}: {t_name} ({qtn.name})",
                            "for_user": usr,
                            "type": "Alert",
                            "document_type": "HD Ticket",
                            "document_name": t_name,
                            "email_content": f"<b>{approver_name}</b> has <b>{decision}</b> pre-dispatch estimate <b>{qtn.name}</b> for ticket <b>{t_name}</b>."
                        }).insert(ignore_permissions=True)
                    except Exception:
                        pass

    frappe.db.commit()
    return {"status": decision, "message": f"Thank you, {approver_name}. Your response ({decision}) has been recorded."}
