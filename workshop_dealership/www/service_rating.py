import hashlib
import hmac
import random
import time
import urllib.parse
import frappe
from frappe.utils import cint, now_datetime

no_cache = 1

def generate_csi_token(jc_name):
    secret = str(frappe.local.conf.get("encryption_key") or "a1its-csi-rating-secret").encode("utf-8")
    return hmac.new(secret, (jc_name or "").encode("utf-8"), hashlib.sha256).hexdigest()[:24]

def _sign_csi_challenge(ts, ans):
    secret = str(frappe.local.conf.get("encryption_key") or "a1its-csi-rating-secret").encode("utf-8")
    return hmac.new(secret, f"csi::{int(ts)}::{int(ans)}".encode("utf-8"), hashlib.sha256).hexdigest()[:24]

@frappe.whitelist(allow_guest=True)
def get_csi_challenge():
    a = random.randint(2, 9)
    b = random.randint(1, 8)
    ts = int(time.time())
    return {"question": f"What is {a} + {b}?", "ts": ts, "sig": _sign_csi_challenge(ts, a + b)}

@frappe.whitelist()
def get_csi_rating_link(jc_name):
    if not jc_name or not frappe.db.exists("Workshop Job Card", jc_name):
        frappe.throw("Workshop Job Card not found.")

    jc = frappe.get_doc("Workshop Job Card", jc_name)
    token = generate_csi_token(jc_name)
    base = frappe.utils.get_url().rstrip("/")
    rating_url = base + "/service-rating?jc=" + urllib.parse.quote(jc_name) + "&token=" + token

    mobile = (getattr(jc, "contact_mobile", None) or getattr(jc, "customer_mobile", None) or "").strip()
    if not mobile and getattr(jc, "customer", None) and frappe.db.exists("Customer", jc.customer):
        mobile = (frappe.db.get_value("Customer", jc.customer, "mobile_no") or "").strip()

    digits = "".join(ch for ch in mobile if ch.isdigit())
    if digits.startswith("0") and len(digits) == 10:
        digits = "27" + digits[1:]

    veh_label = getattr(jc, "vehicle_unit", None) or jc_name
    wa_msg = (
        f"Thank you for servicing your vehicle ({veh_label}) with us! "
        f"Please take 10 seconds to rate your service experience (Job {jc_name}):\n{rating_url}"
    )
    wa_url = ("https://wa.me" + "/" + digits + "?text=" + urllib.parse.quote(wa_msg)) if digits else ("https://wa.me" + "/?text=" + urllib.parse.quote(wa_msg))

    return {"rating_url": rating_url, "wa_url": wa_url}

@frappe.whitelist(allow_guest=True)
def lookup_csi_job_card(jc_ref, vehicle_reg="", honeypot="", challenge_ans="", challenge_ts="", challenge_sig=""):
    if (honeypot or "").strip():
        frappe.throw("Automated submission blocked.")
    try:
        ts_int = int(challenge_ts or 0)
        ans_int = int(str(challenge_ans or "").strip())
    except Exception:
        frappe.throw("Please answer the Security Check math question.")
    now_ts = int(time.time())
    if ts_int <= 0 or (now_ts - ts_int) < 3 or (now_ts - ts_int) > 3600:
        frappe.throw("Security check expired or too fast. Please try again.")
    if not hmac.compare_digest(str(challenge_sig or "").strip(), _sign_csi_challenge(ts_int, ans_int)):
        frappe.throw("Incorrect Security Check answer.")

    jc_name = (jc_ref or "").strip()
    v_reg = (vehicle_reg or "").strip().upper()
    if not jc_name or not v_reg:
        frappe.throw("Please enter both your Job Card Reference and Vehicle Registration Number.")

    orig_user = frappe.session.user
    frappe.set_user("Administrator")
    try:
        if not frappe.db.exists("Workshop Job Card", jc_name):
            frappe.throw("Job Card and Vehicle Registration did not match any service record.")

        jc = frappe.get_doc("Workshop Job Card", jc_name)
        veh_id = getattr(jc, "vehicle_unit", None) or ""
        reg_db = (frappe.db.get_value("Vehicle Unit", veh_id, "registration_number") if (veh_id and frappe.db.exists("Vehicle Unit", veh_id)) else veh_id) or ""
        reg_clean = reg_db.strip().upper()
        if not reg_clean or (v_reg not in reg_clean and reg_clean not in v_reg):
            frappe.throw("Job Card and Vehicle Registration did not match any service record.")

        tok = generate_csi_token(jc_name)
        return {"url": f"/service-rating?jc={urllib.parse.quote(jc_name)}&token={tok}"}
    finally:
        frappe.set_user(orig_user)

def get_context(context):
    context.no_cache = 1
    jc_name = (frappe.form_dict.get("jc") or "").strip()
    token = (frappe.form_dict.get("token") or "").strip()

    context.valid = False
    context.show_lookup = False
    context.error_msg = ""

    ch = get_csi_challenge()
    context.challenge_question = ch["question"]
    context.challenge_ts = ch["ts"]
    context.challenge_sig = ch["sig"]

    comp_default = frappe.db.get_single_value("Global Defaults", "default_company") or "Service Centre"
    context.company_name = frappe.db.get_value("Company", comp_default, "company_name") or comp_default

    if not jc_name and not token:
        context.show_lookup = True
        return

    if not jc_name or not frappe.db.exists("Workshop Job Card", jc_name):
        context.show_lookup = True
        context.error_msg = "Job Card was not found. Enter your Job Card Reference & Vehicle Reg below."
        return

    if not hmac.compare_digest(token, generate_csi_token(jc_name)):
        context.show_lookup = True
        context.error_msg = "Security token expired or invalid. Verify your Job Card Reference & Vehicle Reg below."
        return

    orig_user = frappe.session.user
    frappe.set_user("Administrator")
    try:
        jc = frappe.get_doc("Workshop Job Card", jc_name)
        comp_name = getattr(jc, "company", None) or comp_default
        comp = frappe.db.get_value("Company", comp_name, ["company_name", "phone_no"], as_dict=True) or {}

        veh_display = getattr(jc, "vehicle_unit", None) or ""
        if veh_display and frappe.db.exists("Vehicle Unit", veh_display):
            v = frappe.db.get_value("Vehicle Unit", veh_display, ["registration_number", "make", "model"], as_dict=True) or {}
            reg = v.get("registration_number") or veh_display
            mm = f"{v.get('make') or ''} {v.get('model') or ''}".strip()
            veh_display = f"{reg} ({mm})" if mm else reg

        context.valid = True
        context.jc_name = jc.name
        context.token = token
        context.company_name = comp.get("company_name") or comp_name
        context.support_phone = comp.get("phone_no") or ""
        context.customer_name = getattr(jc, "customer_name", None) or getattr(jc, "customer", None) or "Valued Customer"
        context.vehicle_display = veh_display or "Vehicle Service"
        context.service_scope = getattr(jc, "customer_complaint", None) or getattr(jc, "job_type", None) or "Workshop Service"
        context.already_rated = cint(getattr(jc, "csi_rating", 0)) > 0
        context.existing_rating = cint(getattr(jc, "csi_rating", 0))
        context.existing_feedback = getattr(jc, "csi_feedback", None) or ""
    finally:
        frappe.set_user(orig_user)

@frappe.whitelist(allow_guest=True)
def submit_csi_rating(jc_name, token, rating, timeliness="On Time & Fixed First Time", feedback=""):
    jc_name = (jc_name or "").strip()
    token = (token or "").strip()
    stars = cint(rating)
    timeliness = (timeliness or "On Time & Fixed First Time").strip()
    feedback = (feedback or "").strip()

    if not jc_name or not frappe.db.exists("Workshop Job Card", jc_name):
        frappe.throw("Invalid Job Card reference.")
    if not hmac.compare_digest(token, generate_csi_token(jc_name)):
        frappe.throw("Invalid security token.")
    if stars < 1 or stars > 5:
        frappe.throw("Please tap a star rating from 1 to 5.")

    orig_user = frappe.session.user
    frappe.set_user("Administrator")
    try:
        jc = frappe.get_doc("Workshop Job Card", jc_name)
        if cint(getattr(jc, "csi_rating", 0)) > 0:
            return {"status": "already_rated", "rating": cint(jc.csi_rating)}

        stamp = now_datetime()
        frappe.db.set_value("Workshop Job Card", jc_name, {
            "csi_rating": stars,
            "csi_timeliness": timeliness,
            "csi_feedback": feedback,
            "csi_rated_on": stamp,
        }, update_modified=True)

        star_str = "★" * stars + "☆" * (5 - stars)
        jc.add_comment(
            "Comment",
            text=f"<b>Customer CSI Post-Service Rating: {stars}/5 ({star_str})</b><br>"
                 f"Timeliness: <b>{frappe.utils.escape_html(timeliness)}</b><br>"
                 f"Comments: {frappe.utils.escape_html(feedback or 'None')}"
        )

        if stars <= 3:
            cust_lbl = getattr(jc, "customer_name", None) or getattr(jc, "customer", None) or "Customer"
            veh_lbl = getattr(jc, "vehicle_unit", None) or jc_name
            alert_html = (
                f"<b>LOW CSI SCORE ALERT ({stars}/5 Stars)</b> on Job Card <b>{jc_name}</b> ({veh_lbl})<br>"
                f"Customer: <b>{frappe.utils.escape_html(cust_lbl)}</b><br>"
                f"Status: <b>{frappe.utils.escape_html(timeliness)}</b><br>"
                f"Feedback: {frappe.utils.escape_html(feedback or 'No comment entered')}"
            )
            for usr in frappe.db.sql_list("SELECT DISTINCT parent FROM `tabHas Role` WHERE role IN ('System Manager', 'Support Team') AND parenttype = 'User'"):
                if frappe.db.get_value("User", usr, "enabled"):
                    try:
                        frappe.get_doc({
                            "doctype": "Notification Log",
                            "subject": f"LOW CSI ALERT ({stars}/5 ★): {veh_lbl} ({jc_name})",
                            "for_user": usr,
                            "type": "Alert",
                            "document_type": "Workshop Job Card",
                            "document_name": jc_name,
                            "email_content": alert_html,
                        }).insert(ignore_permissions=True)
                    except Exception:
                        pass

        frappe.db.commit()
        return {"status": "submitted", "rating": stars}
    finally:
        frappe.set_user(orig_user)
