import hashlib
import hmac
import urllib.parse
import frappe
from frappe.utils import cint, now_datetime

no_cache = 1

def generate_csi_token(jc_name):
    secret = str(frappe.local.conf.get("encryption_key") or "a1its-csi-rating-secret").encode("utf-8")
    return hmac.new(secret, (jc_name or "").encode("utf-8"), hashlib.sha256).hexdigest()[:24]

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

def get_context(context):
    context.no_cache = 1
    jc_name = (frappe.form_dict.get("jc") or "").strip()
    token = (frappe.form_dict.get("token") or "").strip()

    context.valid = False
    context.error_msg = ""

    if not jc_name or not frappe.db.exists("Workshop Job Card", jc_name):
        context.error_msg = "Service rating link is invalid or job card was not found."
        return

    if not hmac.compare_digest(token, generate_csi_token(jc_name)):
        context.error_msg = "Invalid security token. Please use the exact link sent to your phone."
        return

    orig_user = frappe.session.user
    frappe.set_user("Administrator")
    try:
        jc = frappe.get_doc("Workshop Job Card", jc_name)
        comp_name = getattr(jc, "company", None) or frappe.db.get_single_value("Global Defaults", "default_company") or "Service Centre"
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

        # Escalate low CSI scores (<= 3 stars) immediately to Service / System Managers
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
