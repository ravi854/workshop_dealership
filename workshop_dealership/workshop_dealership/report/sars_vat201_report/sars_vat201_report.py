import frappe
from frappe.utils import flt

def execute(filters=None):
    filters = filters or {}
    company = filters.get("company")
    from_date = filters.get("from_date")
    to_date = filters.get("to_date")

    columns = [
        {"label": "SARS Box / Ref", "fieldname": "vat_box", "fieldtype": "Data", "width": 135},
        {"label": "Description / Party", "fieldname": "description", "fieldtype": "Data", "width": 310},
        {"label": "Date", "fieldname": "posting_date", "fieldtype": "Date", "width": 100},
        {"label": "VAT Reg No", "fieldname": "tax_id", "fieldtype": "Data", "width": 120},
        {"label": "Excl. Amount (R)", "fieldname": "net_amount", "fieldtype": "Currency", "width": 140},
        {"label": "VAT Amount (R)", "fieldname": "vat_amount", "fieldtype": "Currency", "width": 140},
        {"label": "Incl. Amount (R)", "fieldname": "gross_amount", "fieldtype": "Currency", "width": 145},
    ]

    conds = ["docstatus = 1"]
    vals = {}
    if company:
        conds.append("company = %(company)s")
        vals["company"] = company
    if from_date:
        conds.append("posting_date >= %(from_date)s")
        vals["from_date"] = from_date
    if to_date:
        conds.append("posting_date <= %(to_date)s")
        vals["to_date"] = to_date
    where_sql = " AND ".join(conds)

    # 1. Output Tax (Sales Invoices & Credit Notes)
    sales_rows = frappe.db.sql(f"""
        SELECT name, posting_date, customer, customer_name, tax_id,
               net_total, total_taxes_and_charges, grand_total
        FROM `tabSales Invoice`
        WHERE {where_sql}
        ORDER BY posting_date ASC, name ASC
    """, vals, as_dict=True)

    cust_tax_ids = dict(frappe.db.get_all("Customer", fields=["name", "tax_id"], as_list=True))

    f1_incl = 0.0
    f1_excl = 0.0
    f2_zero_excl = 0.0
    f4_output_vat = 0.0
    sales_audit = []

    for s in sales_rows:
        vat = round(flt(s.total_taxes_and_charges), 2)
        net = round(flt(s.net_total), 2)
        gross = round(flt(s.grand_total), 2)
        tid = (s.tax_id or cust_tax_ids.get(s.customer) or "").strip()

        if abs(vat) > 0:
            f1_incl += gross
            f1_excl += net
            f4_output_vat += vat
            box_lbl = "Field 1 & 4 (Output)"
        else:
            f2_zero_excl += net
            box_lbl = "Field 2 (Zero-Rated)"

        sales_audit.append({
            "vat_box": s.name,
            "description": f"{box_lbl} — {s.customer_name}",
            "posting_date": s.posting_date,
            "tax_id": tid,
            "net_amount": net,
            "vat_amount": vat,
            "gross_amount": gross,
        })

    # 2. Input Tax (Purchase Invoices & Debit Notes)
    purch_rows = frappe.db.sql(f"""
        SELECT pi.name, pi.posting_date, pi.supplier, pi.supplier_name, pi.tax_id,
               pi.net_total, pi.total_taxes_and_charges, pi.grand_total,
               EXISTS(
                   SELECT 1 FROM `tabPurchase Invoice Item` pii
                   WHERE pii.parent = pi.name AND pii.is_fixed_asset = 1
               ) AS has_capital_asset
        FROM `tabPurchase Invoice` pi
        WHERE {where_sql.replace('docstatus =', 'pi.docstatus =').replace('company =', 'pi.company =').replace('posting_date >', 'pi.posting_date >').replace('posting_date <', 'pi.posting_date <')}
        ORDER BY pi.posting_date ASC, pi.name ASC
    """, vals, as_dict=True)

    supp_tax_ids = dict(frappe.db.get_all("Supplier", fields=["name", "tax_id"], as_list=True))

    f14_cap_vat = 0.0
    f14_cap_excl = 0.0
    f15_other_vat = 0.0
    f15_other_excl = 0.0
    purch_audit = []

    for p in purch_rows:
        vat = round(flt(p.total_taxes_and_charges), 2)
        net = round(flt(p.net_total), 2)
        gross = round(flt(p.grand_total), 2)
        tid = (p.tax_id or supp_tax_ids.get(p.supplier) or "").strip()

        if abs(vat) == 0:
            box_lbl = "No Input VAT (0%)"
        elif p.has_capital_asset:
            f14_cap_vat += vat
            f14_cap_excl += net
            box_lbl = "Field 14 (Capital Input)"
        else:
            f15_other_vat += vat
            f15_other_excl += net
            box_lbl = "Field 15 (Other Input)"

        purch_audit.append({
            "vat_box": p.name,
            "description": f"{box_lbl} — {p.supplier_name}",
            "posting_date": p.posting_date,
            "tax_id": tid,
            "net_amount": net,
            "vat_amount": vat,
            "gross_amount": gross,
        })

    f13_total_output = round(f4_output_vat, 2)
    f19_total_input = round(f14_cap_vat + f15_other_vat, 2)
    f20_net_payable = round(f13_total_output - f19_total_input, 2)

    data = [
        {"vat_box": "SECTION A", "description": "SARS VAT201 DECLARATION SUMMARY", "is_header": 1},
        {"vat_box": "Field 1", "description": "Standard-Rated Supplies (Incl. 15% VAT)", "net_amount": round(f1_excl, 2), "vat_amount": round(f4_output_vat, 2), "gross_amount": round(f1_incl, 2)},
        {"vat_box": "Field 2", "description": "Zero-Rated Supplies (0% VAT)", "net_amount": round(f2_zero_excl, 2), "vat_amount": 0.0, "gross_amount": round(f2_zero_excl, 2)},
        {"vat_box": "Field 4", "description": "Output Tax on Standard-Rated Supplies (15%)", "net_amount": round(f1_excl, 2), "vat_amount": round(f4_output_vat, 2), "gross_amount": round(f1_incl, 2)},
        {"vat_box": "Field 13 (A)", "description": "TOTAL OUTPUT TAX", "vat_amount": f13_total_output, "is_bold": 1},
        {"vat_box": "Field 14", "description": "Input Tax — Capital Goods & Fixed Assets", "net_amount": round(f14_cap_excl, 2), "vat_amount": round(f14_cap_vat, 2), "gross_amount": round(f14_cap_excl + f14_cap_vat, 2)},
        {"vat_box": "Field 15", "description": "Input Tax — Other Goods, Parts, Sublets & Services", "net_amount": round(f15_other_excl, 2), "vat_amount": round(f15_other_vat, 2), "gross_amount": round(f15_other_excl + f15_other_vat, 2)},
        {"vat_box": "Field 19 (B)", "description": "TOTAL INPUT TAX", "vat_amount": f19_total_input, "is_bold": 1},
        {
            "vat_box": "Field 20 (A - B)",
            "description": "NET VAT PAYABLE TO SARS" if f20_net_payable >= 0 else "NET VAT REFUNDABLE BY SARS",
            "vat_amount": f20_net_payable,
            "is_final": 1
        },
        {"vat_box": "", "description": ""},
        {"vat_box": "SECTION B1", "description": f"OUTPUT TAX AUDIT SCHEDULE ({len(sales_audit)} Sales Invoices)", "is_header": 1},
        *sales_audit,
        {"vat_box": "", "description": ""},
        {"vat_box": "SECTION B2", "description": f"INPUT TAX AUDIT SCHEDULE ({len(purch_audit)} Purchase Invoices)", "is_header": 1},
        *purch_audit,
    ]

    summary = [
        {"value": f13_total_output, "indicator": "Blue", "label": "Field 13: Total Output VAT (A)", "datatype": "Currency"},
        {"value": f19_total_input, "indicator": "Green", "label": "Field 19: Total Input VAT (B)", "datatype": "Currency"},
        {
            "value": abs(f20_net_payable),
            "indicator": "Red" if f20_net_payable >= 0 else "Green",
            "label": "Field 20: Net VAT Payable to SARS" if f20_net_payable >= 0 else "Field 20: Net VAT Refundable",
            "datatype": "Currency"
        }
    ]

    return columns, data, None, None, summary
