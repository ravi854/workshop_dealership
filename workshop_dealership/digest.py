import calendar
import urllib.parse
import requests
import frappe
from frappe.utils import cint, flt, getdate, nowdate, formatdate, get_first_day, get_last_day

def _build_digest_payload(target_date=None):
    target_date = getdate(target_date or nowdate())
    last_day_num = calendar.monthrange(target_date.year, target_date.month)[1]
    is_month_end = (target_date.day == last_day_num)

    # 1. Live Floor WIP Snapshot
    open_jobs = frappe.get_all(
        "Workshop Job Card",
        filters={"docstatus": 0, "status": ["!=", "Invoiced"]},
        fields=["name", "vehicle", "customer", "status", "grand_total", "creation"]
    )
    total_wip_count = len(open_jobs)
    total_wip_val = round(sum(flt(j.grand_total) for j in open_jobs), 2)
    cnt_approval = sum(1 for j in open_jobs if j.status == "Waiting Quote Approval")
    cnt_parts = sum(1 for j in open_jobs if j.status == "Waiting Parts")
    cnt_bay = sum(1 for j in open_jobs if j.status in ("Check-In", "In Progress", "Quality Control"))
    cnt_ready = sum(1 for j in open_jobs if j.status == "Ready")

    # 2. Aged WIP Watchlist (5+ days open)
    aged_rows = []
    for j in open_jobs:
        days_open = max((target_date - getdate(j.creation)).days, 0)
        if days_open >= 5:
            aged_rows.append({
                "name": j.name,
                "vehicle": j.vehicle or "No Reg",
                "customer": j.customer or "Walk-In",
                "status": j.status,
                "days": days_open,
                "total": round(flt(j.grand_total), 2)
            })
    aged_rows.sort(key=lambda x: x["days"], reverse=True)

    # 3. Daily Invoiced Revenue (Sales Invoices linked to Workshop Job Cards or all workshop invoices today)
    today_invoices = frappe.db.sql("""
        SELECT COUNT(name) AS cnt, COALESCE(SUM(net_total), 0) AS net_rev, COALESCE(SUM(grand_total), 0) AS gross_rev
        FROM `tabSales Invoice`
        WHERE docstatus = 1 AND posting_date = %s
    """, (target_date,), as_dict=True)[0]

    # 4. Month-to-Date Totals (highlighted on Month-End)
    m_start = get_first_day(target_date)
    mtd_invoices = frappe.db.sql("""
        SELECT COUNT(name) AS cnt, COALESCE(SUM(net_total), 0) AS net_rev, COALESCE(SUM(grand_total), 0) AS gross_rev
        FROM `tabSales Invoice`
        WHERE docstatus = 1 AND posting_date BETWEEN %s AND %s
    """, (m_start, target_date), as_dict=True)[0]

    # 5. Build Plain-Text WhatsApp Message
    title_tag = "MONTH-END & DAILY WORKSHOP DIGEST" if is_month_end else "DAILY WORKSHOP KPI DIGEST"
    date_lbl = formatdate(target_date, "dd MMM yyyy")

    wa_lines = [
        f"*{title_tag} — {date_lbl}*",
        "",
        "*1. LIVE FLOOR WIP*",
        f"• Open Vehicles: *{total_wip_count}* (Est. R {total_wip_val:,.2f})",
        f"• Awaiting Approval/Deposit: *{cnt_approval}*",
        f"• Waiting Parts: *{cnt_parts}*",
        f"• In Bay / QC: *{cnt_bay}*",
        f"• Ready to Invoice: *{cnt_ready}*",
        "",
        "*2. BILLING SUMMARY*",
        f"• Today Invoiced ({today_invoices.cnt} inv): *R {flt(today_invoices.gross_rev):,.2f}* (Excl. VAT: R {flt(today_invoices.net_rev):,.2f})",
        f"• Month-to-Date ({mtd_invoices.cnt} inv): *R {flt(mtd_invoices.gross_rev):,.2f}* (Excl. VAT: R {flt(mtd_invoices.net_rev):,.2f})",
    ]

    if aged_rows:
        wa_lines.append("")
        wa_lines.append(f"*3. AGED WIP WATCHLIST ({len(aged_rows)} vehicles >= 5 days)*")
        for a in aged_rows[:6]:
            wa_lines.append(f"• {a['name']} ({a['vehicle']}) — {a['days']}d [{a['status']}] R {a['total']:,.2f}")

    wa_text = "\n".join(wa_lines)

    # 6. Build Clean HTML Email Body
    aged_html = ""
    if aged_rows:
        rows_tr = "".join(
            f"<tr><td style='padding:6px;border:1px solid #cbd5e1;'>{a['name']}</td>"
            f"<td style='padding:6px;border:1px solid #cbd5e1;'>{a['vehicle']}</td>"
            f"<td style='padding:6px;border:1px solid #cbd5e1;'>{a['customer']}</td>"
            f"<td style='padding:6px;border:1px solid #cbd5e1;'>{a['status']}</td>"
            f"<td style='padding:6px;border:1px solid #cbd5e1;color:#dc2626;font-weight:bold;'>{a['days']} days</td>"
            f"<td style='padding:6px;border:1px solid #cbd5e1;text-align:right;'>R {a['total']:,.2f}</td></tr>"
            for a in aged_rows[:15]
        )
        aged_html = f"""
        <h3 style="color:#0f172a;margin-top:18px;">Aged WIP Watchlist (5+ Days Open)</h3>
        <table style="width:100%;border-collapse:collapse;font-size:13px;">
            <thead>
                <tr style="background:#f1f5f9;">
                    <th style="padding:6px;border:1px solid #cbd5e1;text-align:left;">Job Card</th>
                    <th style="padding:6px;border:1px solid #cbd5e1;text-align:left;">Vehicle</th>
                    <th style="padding:6px;border:1px solid #cbd5e1;text-align:left;">Customer</th>
                    <th style="padding:6px;border:1px solid #cbd5e1;text-align:left;">Status</th>
                    <th style="padding:6px;border:1px solid #cbd5e1;text-align:left;">Age</th>
                    <th style="padding:6px;border:1px solid #cbd5e1;text-align:right;">WIP Value</th>
                </tr>
            </thead>
            <tbody>{rows_tr}</tbody>
        </table>
        """

    html_body = f"""
    <div style="font-family:Arial,sans-serif;max-width:680px;color:#1e293b;">
        <div style="background:#0f172a;color:#ffffff;padding:14px 18px;border-radius:8px 8px 0 0;">
            <h2 style="margin:0;font-size:18px;">{title_tag}</h2>
            <p style="margin:4px 0 0 0;font-size:13px;color:#cbd5e1;">Date: {date_lbl}</p>
        </div>
        <div style="border:1px solid #cbd5e1;border-top:none;padding:16px;border-radius:0 0 8px 8px;">
            <h3 style="margin-top:0;color:#0f172a;">Live Floor WIP Snapshot</h3>
            <table style="width:100%;border-collapse:collapse;font-size:13px;margin-bottom:14px;">
                <tr>
                    <td style="padding:8px;border:1px solid #cbd5e1;background:#f8fafc;"><b>Open Vehicles:</b> {total_wip_count}</td>
                    <td style="padding:8px;border:1px solid #cbd5e1;background:#f8fafc;"><b>Total Floor WIP:</b> R {total_wip_val:,.2f}</td>
                </tr>
                <tr>
                    <td style="padding:8px;border:1px solid #cbd5e1;"><b>Awaiting Approval/Deposit:</b> {cnt_approval}</td>
                    <td style="padding:8px;border:1px solid #cbd5e1;"><b>Waiting Parts:</b> {cnt_parts}</td>
                </tr>
                <tr>
                    <td style="padding:8px;border:1px solid #cbd5e1;"><b>In Bay / Quality Control:</b> {cnt_bay}</td>
                    <td style="padding:8px;border:1px solid #cbd5e1;"><b>Ready to Invoice:</b> {cnt_ready}</td>
                </tr>
            </table>

            <h3 style="color:#0f172a;">Invoiced Revenue Summary</h3>
            <table style="width:100%;border-collapse:collapse;font-size:13px;">
                <tr>
                    <td style="padding:8px;border:1px solid #cbd5e1;background:#f0fdf4;"><b>Today ({today_invoices.cnt} Invoices):</b> R {flt(today_invoices.gross_rev):,.2f} Incl. VAT</td>
                    <td style="padding:8px;border:1px solid #cbd5e1;background:#eff6ff;"><b>Month-to-Date ({mtd_invoices.cnt} Invoices):</b> R {flt(mtd_invoices.gross_rev):,.2f} Incl. VAT</td>
                </tr>
            </table>
            {aged_html}
        </div>
    </div>
    """

    return {
        "subject": f"{title_tag} ({date_lbl}) — {total_wip_count} Open WIP | R {total_wip_val:,.2f}",
        "html": html_body,
        "wa_text": wa_text,
        "is_month_end": is_month_end
    }

@frappe.whitelist()
def send_scheduled_workshop_digest(force_manual=0):
    ws = frappe.get_single("Workshop Settings")
    if not cint(force_manual) and not cint(getattr(ws, "enable_daily_mgmt_digest", 0)):
        return {"status": "disabled"}

    payload = _build_digest_payload()

    # 1. Send Management Emails
    raw_emails = (getattr(ws, "digest_recipient_emails", None) or "").strip()
    emails = [e.strip() for e in raw_emails.replace("\n", ",").split(",") if "@" in e]
    if emails:
        frappe.sendmail(
            recipients=emails,
            subject=payload["subject"],
            message=payload["html"],
            now=True
        )

    # 2. Send WhatsApp via Webhook (if configured) & prepare wa.me/ links
    raw_phones = (getattr(ws, "digest_whatsapp_numbers", None) or "").strip()
    phones = ["".join(ch for ch in p if ch.isdigit()) for p in raw_phones.replace("\n", ",").split(",") if any(ch.isdigit() for ch in p)]
    webhook = (getattr(ws, "digest_whatsapp_webhook_url", None) or "").strip()

    wa_links = []
    for ph in phones:
        if webhook:
            try:
                requests.post(webhook, json={"phone": ph, "message": payload["wa_text"]}, timeout=8)
            except Exception:
                frappe.log_error(frappe.get_traceback(), "Workshop WhatsApp Digest Webhook Error")
        wa_links.append(f"https://wa.me/{ph}?text={urllib.parse.quote(payload['wa_text'])}")

    return {
        "status": "sent",
        "emails_sent": emails,
        "wa_links": wa_links,
        "wa_text": payload["wa_text"]
    }
