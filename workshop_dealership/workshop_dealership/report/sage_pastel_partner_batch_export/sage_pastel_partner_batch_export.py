import re
import frappe
from frappe.utils import flt, formatdate, getdate


def _make_pastel_code(party_name, prefix="C"):
    clean = re.sub(r"[^A-Z0-9]", "", (party_name or "").upper())
    return (prefix + clean[:5]).ljust(6, "0")[:6]


def execute(filters=None):
    filters = filters or {}
    tx_type = filters.get("transaction_type") or "Customer Transactions (Sales Invoices)"
    from_date = filters.get("from_date")
    to_date = filters.get("to_date")
    pastel_period = str(filters.get("pastel_period") or "1").strip()

    ws = frappe.get_single("Workshop Settings")
    default_vat_code = (getattr(ws, "pastel_vat_tax_code", None) or "01").strip()
    walkin_code = (getattr(ws, "pastel_walkin_customer_code", None) or "").strip()

    columns = [
        {"label": "Pastel Status", "fieldname": "pastel_status", "fieldtype": "Data", "width": 145},
        {"label": "Period", "fieldname": "period", "fieldtype": "Data", "width": 65},
        {"label": "Date", "fieldname": "pastel_date", "fieldtype": "Data", "width": 95},
        {"label": "GDC", "fieldname": "gdc", "fieldtype": "Data", "width": 55},
        {"label": "Account Code", "fieldname": "account_code", "fieldtype": "Data", "width": 120},
        {"label": "Reference", "fieldname": "reference", "fieldtype": "Data", "width": 135},
        {"label": "Description", "fieldname": "description", "fieldtype": "Data", "width": 230},
        {"label": "Amount (Incl. VAT)", "fieldname": "amount_incl", "fieldtype": "Currency", "width": 135},
        {"label": "Tax Type", "fieldname": "tax_type", "fieldtype": "Data", "width": 80},
        {"label": "Tax Amount", "fieldname": "tax_amount", "fieldtype": "Currency", "width": 115},
        {"label": "Contra Account", "fieldname": "contra_account", "fieldtype": "Data", "width": 120},
        {"label": "ERPNext Party", "fieldname": "party_id", "fieldtype": "Data", "hidden": 1},
        {"label": "Is New Master", "fieldname": "is_new_master", "fieldtype": "Check", "hidden": 1},
    ]

    conditions = ["docstatus = 1"]
    vals = {}
    if from_date:
        conditions.append("posting_date >= %(from_date)s")
        vals["from_date"] = from_date
    if to_date:
        conditions.append("posting_date <= %(to_date)s")
        vals["to_date"] = to_date

    where_sql = " AND ".join(conditions)
    data = []

    if tx_type.startswith("Customer"):
        contra = (filters.get("contra_account") or getattr(ws, "pastel_sales_contra", None) or "1000000").strip()
        rows = frappe.db.sql(f"""
            SELECT name, posting_date, customer, customer_name, grand_total, total_taxes_and_charges, custom_job_card, custom_vehicle
            FROM `tabSales Invoice`
            WHERE {where_sql}
            ORDER BY posting_date ASC, name ASC
        """, vals, as_dict=True)

        pastel_codes = dict(frappe.db.get_all("Customer", fields=["name", "custom_pastel_account_code"], as_list=True))

        for r in rows:
            mapped = (pastel_codes.get(r.customer) or "").strip()
            if mapped:
                acc, status_lbl, is_new = mapped, "Mapped", 0
            elif walkin_code:
                acc, status_lbl, is_new = walkin_code, f"Walk-In ({walkin_code})", 0
            else:
                acc = _make_pastel_code(r.customer_name or r.customer, prefix="C")
                status_lbl, is_new = "NEW (Export Master)", 1

            desc = " | ".join([p for p in [r.custom_job_card, r.custom_vehicle, r.customer_name] if p])[:40]
            tax_amt = round(flt(r.total_taxes_and_charges), 2)
            data.append({
                "pastel_status": status_lbl,
                "period": pastel_period,
                "pastel_date": formatdate(getdate(r.posting_date), "dd/MM/yyyy"),
                "gdc": "D",
                "account_code": acc,
                "reference": (r.name or "")[:15],
                "description": desc,
                "amount_incl": round(flt(r.grand_total), 2),
                "tax_type": default_vat_code if abs(tax_amt) > 0 else "00",
                "tax_amount": tax_amt,
                "contra_account": contra,
                "party_id": r.customer,
                "is_new_master": is_new,
            })
    else:
        contra = (filters.get("contra_account") or getattr(ws, "pastel_purchases_contra", None) or "2000000").strip()
        rows = frappe.db.sql(f"""
            SELECT name, posting_date, supplier, supplier_name, bill_no, grand_total, total_taxes_and_charges
            FROM `tabPurchase Invoice`
            WHERE {where_sql}
            ORDER BY posting_date ASC, name ASC
        """, vals, as_dict=True)

        pastel_codes = dict(frappe.db.get_all("Supplier", fields=["name", "custom_pastel_account_code"], as_list=True))

        for r in rows:
            mapped = (pastel_codes.get(r.supplier) or "").strip()
            if mapped:
                acc, status_lbl, is_new = mapped, "Mapped", 0
            else:
                acc = _make_pastel_code(r.supplier_name or r.supplier, prefix="S")
                status_lbl, is_new = "NEW (Export Master)", 1

            ref = (r.bill_no or r.name or "")[:15]
            desc = f"{r.name} | {r.supplier_name}"[:40]
            tax_amt = round(flt(r.total_taxes_and_charges), 2)
            data.append({
                "pastel_status": status_lbl,
                "period": pastel_period,
                "pastel_date": formatdate(getdate(r.posting_date), "dd/MM/yyyy"),
                "gdc": "C",
                "account_code": acc,
                "reference": ref,
                "description": desc,
                "amount_incl": round(flt(r.grand_total), 2),
                "tax_type": default_vat_code if abs(tax_amt) > 0 else "00",
                "tax_amount": tax_amt,
                "contra_account": contra,
                "party_id": r.supplier,
                "is_new_master": is_new,
            })

    return columns, data


@frappe.whitelist()
def export_new_pastel_master_accounts(party_type, items_json):
    items = frappe.parse_json(items_json) if isinstance(items_json, str) else items_json
    dt = "Customer" if party_type == "Customer" else "Supplier"
    name_field = "customer_name" if dt == "Customer" else "supplier_name"

    seen = {}
    for row in items or []:
        pid = row.get("party_id")
        code = (row.get("account_code") or "").strip()
        if pid and code and pid not in seen:
            seen[pid] = code

    if not seen:
        frappe.throw(f"No new unmapped {dt}s found in the current batch.")

    lines = []
    for pid, pastel_code in seen.items():
        doc = frappe.get_doc(dt, pid)
        full_name = (getattr(doc, name_field, None) or pid)[:40]
        tax_id = (getattr(doc, "tax_id", None) or "")[:15]
        phone = (getattr(doc, "mobile_no", None) or getattr(doc, "phone", None) or "")[:20]
        email = (getattr(doc, "email_id", None) or "")[:50]

        addr_lines = ["", "", "", ""]
        addr_name = getattr(doc, "customer_primary_address", None) or getattr(doc, "supplier_primary_address", None)
        if addr_name and frappe.db.exists("Address", addr_name):
            addr = frappe.get_doc("Address", addr_name)
            addr_lines = [
                (addr.address_line1 or "")[:30],
                (addr.address_line2 or "")[:30],
                (addr.city or "")[:30],
                (addr.pincode or "")[:10],
            ]

        csv_row = [
            f'"{pastel_code}"',
            f'"{full_name.replace(chr(34), chr(39))}"',
            f'"{addr_lines[0]}"',
            f'"{addr_lines[1]}"',
            f'"{addr_lines[2]}"',
            f'"{addr_lines[3]}"',
            f'"{phone}"',
            f'"{tax_id}"',
            f'"{email}"',
        ]
        lines.append(",".join(csv_row))
        frappe.db.set_value(dt, pid, "custom_pastel_account_code", pastel_code, update_modified=False)

    frappe.db.commit()
    return "\r\n".join(lines)
