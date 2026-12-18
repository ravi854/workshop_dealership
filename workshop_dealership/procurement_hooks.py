import frappe
from frappe.utils import flt, today, cint

def sync_po_job_card(doc, method=None):
    """Copies Workshop Job Card reference from linked Material Request onto Purchase Order & PO Items."""
    job_cards = set()
    for item in doc.items:
        if item.material_request:
            jc = frappe.db.get_value("Material Request", item.material_request, "custom_job_card")
            if jc:
                item.custom_job_card = jc
                job_cards.add(jc)

    if len(job_cards) == 1:
        doc.custom_job_card = next(iter(job_cards))
    elif len(job_cards) > 1 and not doc.custom_job_card:
        doc.custom_job_card = sorted(job_cards)[0]

def auto_allocate_received_parts(doc, method=None):
    """Allocates received PO items to waiting Job Card Parts or Buyouts; true excess stays in Store stock."""
    if doc.doctype == "Purchase Invoice" and not doc.update_stock:
        return

    allocations = {}

    for row in doc.items:
        if doc.doctype == "Purchase Invoice" and getattr(row, "purchase_receipt", None):
            continue

        jc_name = None
        po_item_ref = getattr(row, "purchase_order_item", None) or getattr(row, "po_detail", None)

        if row.purchase_order:
            jc_name = (
                (po_item_ref and frappe.db.get_value("Purchase Order Item", po_item_ref, "custom_job_card"))
                or frappe.db.get_value("Purchase Order", row.purchase_order, "custom_job_card")
            )
        if not jc_name and getattr(row, "material_request", None):
            jc_name = frappe.db.get_value("Material Request", row.material_request, "custom_job_card")

        if not jc_name or not frappe.db.exists("Workshop Job Card", jc_name):
            continue

        key = (jc_name, row.item_code, row.warehouse, row.purchase_order or "")
        allocations[key] = allocations.get(key, 0.0) + flt(row.qty)

    if not allocations:
        return

    by_job_card = {}
    for (jc_name, item_code, warehouse, po_name), qty in allocations.items():
        by_job_card.setdefault(jc_name, []).append((item_code, warehouse, po_name, qty))

    for jc_name, items_list in by_job_card.items():
        jc = frappe.get_doc("Workshop Job Card", jc_name)
        if jc.docstatus != 0 or jc.status == "Invoiced":
            continue

        parts_to_issue = []
        buyouts_to_issue = []
        surplus_notes = []

        for item_code, warehouse, po_name, received_qty in items_list:
            remaining = flt(received_qty)

            # 1. Check if this PO belongs to a Buyout row on the Job Card
            if po_name:
                for b in jc.buyouts:
                    if remaining <= 0:
                        break
                    if getattr(b, "purchase_order_ref", None) == po_name and (getattr(b, "item_code", None) == item_code or item_code == "SUBLET-BUYOUT"):
                        if frappe.db.get_value("Item", item_code, "is_stock_item"):
                            buyouts_to_issue.append((item_code, warehouse, min(remaining, 1.0), b))
                        remaining -= min(remaining, 1.0)

            # 2. Allocate to any unissued rows in jc.parts
            for p in list(jc.parts):
                if remaining <= 0:
                    break
                if p.item_code == item_code and not p.is_issued and not p.is_returned:
                    p.warehouse = warehouse
                    if flt(p.qty) <= remaining:
                        parts_to_issue.append(p)
                        remaining -= flt(p.qty)
                    else:
                        unreceived_qty = flt(p.qty) - remaining
                        p.qty = remaining
                        parts_to_issue.append(p)
                        jc.append("parts", {
                            "item_code": p.item_code,
                            "item_name": p.item_name,
                            "warehouse": warehouse,
                            "qty": unreceived_qty,
                            "cost_rate": p.cost_rate,
                            "sell_rate": p.sell_rate,
                            "payer": p.payer,
                            "material_request_ref": p.material_request_ref,
                            "is_issued": 0,
                            "is_returned": 0
                        })
                        remaining = 0

            # 3. Check if part was already pre-issued from shelf stock before PO arrived (replenishment, not surplus)
            if remaining > 0:
                pre_issued_qty = sum(
                    flt(p.qty) for p in jc.parts
                    if p.item_code == item_code and p.is_issued and not p.is_returned and "->" not in (p.stock_entry_ref or "")
                )
                if pre_issued_qty > 0:
                    replenished = min(remaining, pre_issued_qty)
                    remaining -= replenished

            if remaining > 0:
                surplus_notes.append(f"{remaining} x <b>{item_code}</b> left in <b>{warehouse}</b> as free stock")

        if not parts_to_issue and not buyouts_to_issue and not surplus_notes:
            continue

        se_name = None
        if parts_to_issue or buyouts_to_issue:
            se = frappe.new_doc("Stock Entry")
            se.stock_entry_type = "Material Issue"
            se.posting_date = today()
            se.remarks = f"Auto-allocated from {doc.doctype} {doc.name} to Job Card {jc.name} ({jc.vehicle})"

            for p in parts_to_issue:
                se.append("items", {"item_code": p.item_code, "s_warehouse": p.warehouse, "qty": p.qty})
            for item_code, warehouse, qty, _ in buyouts_to_issue:
                se.append("items", {"item_code": item_code, "s_warehouse": warehouse, "qty": qty})

            se.insert(ignore_permissions=True)
            se.submit()
            se_name = se.name

            for p in parts_to_issue:
                p.is_issued = 1
                p.stock_entry_ref = f"{doc.name} -> {se.name}"

        still_waiting = any(not p.is_issued and not p.is_returned for p in jc.parts)
        if not still_waiting and jc.status == "Waiting Parts":
            jc.status = "In Progress"

        jc.flags.ignore_permissions = True
        jc.flags.skip_mr_sync = True
        jc.save()

        surplus_html = f"<br>Surplus: {', '.join(surplus_notes)}." if surplus_notes else ""
        msg = (
            f"{doc.doctype} <b>{doc.name}</b> processed for Job Card <b>{jc.name}</b> ({jc.vehicle})"
            f"{f' via <b>{se_name}</b>' if se_name else ''}.{surplus_html}"
        )

        frappe.get_doc({
            "doctype": "Notification Log",
            "subject": f"Parts Received: {jc.vehicle} ({jc.name})",
            "email_content": msg,
            "for_user": jc.owner,
            "type": "Alert",
            "document_type": "Workshop Job Card",
            "document_name": jc.name
        }).insert(ignore_permissions=True)

        frappe.msgprint(msg, title="Workshop Stock Allocated", indicator="green")

def validate_workshop_sales_invoice(doc, method=None):
    """Prevents duplicate Sales Invoices for the same Job Card + Customer, and links SO rows to prevent double-billing."""
    jc_name = getattr(doc, "custom_job_card", None) or getattr(frappe.flags, "current_job_card", None)
    if not jc_name and doc.items:
        so_names = list({i.sales_order for i in doc.items if getattr(i, "sales_order", None)})
        if so_names:
            jc_name = frappe.db.get_value("Sales Order", so_names[0], "custom_job_card")
            if jc_name:
                doc.custom_job_card = jc_name

    if not jc_name or not frappe.db.exists("Workshop Job Card", jc_name):
        return

    # Prevent double stock deduction: Job Card parts are always issued via Stock Entry (Material Issue)
    if getattr(doc, "update_stock", 0):
        doc.update_stock = 0

    # 1. Block duplicate active Sales Invoices for the same Job Card + Customer
    dup = frappe.db.get_value(
        "Sales Invoice",
        {
            "custom_job_card": jc_name,
            "customer": doc.customer,
            "docstatus": ["<", 2],
            "name": ["!=", doc.name or ""]
        },
        "name"
    )
    if dup:
        frappe.throw(
            f"Sales Invoice / Proforma <b>{dup}</b> already exists for Job Card <b>{jc_name}</b> and customer <b>{doc.customer}</b>. "
            f"Please use or amend <b>{dup}</b> instead of creating a duplicate invoice."
        )

    # 2. Link items back to the Job Card's Sales Order rows (so Sales Order marks 100% Billed and blocks second invoicing)
    so_name = frappe.db.get_value("Sales Order", {"custom_job_card": jc_name, "customer": doc.customer, "docstatus": 1}, "name")
    if so_name:
        so_items = frappe.db.get_all(
            "Sales Order Item",
            filters={"parent": so_name},
            fields=["name", "item_code", "qty", "billed_amt", "amount"],
            order_by="idx asc"
        )
        used_so_rows = set()
        for inv_item in doc.items:
            if not getattr(inv_item, "sales_order", None):
                inv_item.sales_order = so_name
            if not getattr(inv_item, "so_detail", None):
                match = next(
                    (r for r in so_items if r.name not in used_so_rows and r.item_code == inv_item.item_code),
                    None
                )
                if match:
                    inv_item.so_detail = match.name
                    used_so_rows.add(match.name)

    # 3. On Submit: Require Job Card to be settled via 'Close & Settle' (or already submitted)
    if method == "before_submit" and not getattr(frappe.flags, "in_job_card_settle", False):
        jc_docstatus = frappe.db.get_value("Workshop Job Card", jc_name, "docstatus")
        if jc_docstatus == 0:
            frappe.throw(
                f"Cannot submit Proforma / Tax Invoice <b>{doc.name}</b> while Job Card <b>{jc_name}</b> is still open. "
                f"Please open <b>{jc_name}</b> and click <b>Close & Settle</b> to issue parts, finalize the invoice, and close the Job Card."
            )

def sync_invoice_to_job_card(doc, method=None):
    """Writes the Sales Invoice reference back onto Workshop Job Card even when created from a Sales Order."""
    jc_name = getattr(doc, "custom_job_card", None)
    if not jc_name or not frappe.db.exists("Workshop Job Card", jc_name):
        return

    jc_vals = frappe.db.get_value(
        "Workshop Job Card",
        jc_name,
        ["customer", "insurance_company", "customer_invoice_ref", "insurer_invoice_ref"],
        as_dict=True
    )
    if not jc_vals:
        return

    if jc_vals.insurance_company and doc.customer == jc_vals.insurance_company:
        if jc_vals.insurer_invoice_ref != doc.name:
            frappe.db.set_value("Workshop Job Card", jc_name, "insurer_invoice_ref", doc.name)
    elif jc_vals.customer_invoice_ref != doc.name:
        frappe.db.set_value("Workshop Job Card", jc_name, "customer_invoice_ref", doc.name)

def unlink_invoice_from_job_card(doc, method=None):
    """Clears the reference on Workshop Job Card if the linked Sales Invoice is cancelled or deleted."""
    jc_name = getattr(doc, "custom_job_card", None)
    if not jc_name or not frappe.db.exists("Workshop Job Card", jc_name):
        return

    jc_vals = frappe.db.get_value(
        "Workshop Job Card",
        jc_name,
        ["customer_invoice_ref", "insurer_invoice_ref"],
        as_dict=True
    )
    if not jc_vals:
        return

    if jc_vals.customer_invoice_ref == doc.name:
        frappe.db.set_value("Workshop Job Card", jc_name, "customer_invoice_ref", None)
    if jc_vals.insurer_invoice_ref == doc.name:
        frappe.db.set_value("Workshop Job Card", jc_name, "insurer_invoice_ref", None)

def enforce_job_card_status_lock(doc, method=None):
    if getattr(doc.flags, "skip_status_lock", False) or getattr(frappe.flags, "skip_jc_status_lock", False):
        return
    if getattr(doc, "status", None) in ("In Progress", "Quality Control", "Ready"):
        unissued = [f"{p.item_code} ({p.qty})" for p in getattr(doc, "parts", []) if not p.is_issued and not p.is_returned]
        if unissued:
            frappe.throw(
                f"Cannot move <b>{doc.name}</b> to <b>{doc.status}</b> while parts are still unissued: "
                f"<b>{', '.join(unissued)}</b>. Please issue all parts first."
            )
    _check_job_card_parts_issued(doc.name, getattr(doc, "status", None))

def block_kanban_waiting_parts_move(doc, method=None):
    """Triggered on_change (including db_set / Kanban drag): rolls back transaction if moved out of Waiting Parts with unissued parts."""
    if getattr(doc, "docstatus", 0) != 0:
        return
    if doc.status not in ("Waiting Parts", "Check-In"):
        unissued = frappe.db.get_all(
            "Job Card Part",
            filters={"parent": doc.name, "is_issued": 0, "is_returned": 0},
            fields=["item_code", "qty"]
        )
        if unissued:
            items_txt = ", ".join(f"{r.item_code} ({flt(r.qty)})" for r in unissued)
            frappe.throw(
                f"Cannot move <b>{doc.name}</b> to <b>{doc.status}</b> while parts are still unissued: "
                f"<b>{items_txt}</b>. Please issue all parts first."
            )

def _check_job_card_parts_issued(jc_name, new_status):
    if getattr(frappe.flags, "skip_jc_status_lock", False):
        return
    if new_status in ("In Progress", "Quality Control", "Ready") and jc_name:
        jc_doc = frappe.get_doc("Workshop Job Card", jc_name)
        if hasattr(jc_doc, "is_job_authorized") and not jc_doc.is_job_authorized():
            frappe.throw(
                f"Cannot move <b>{jc_name}</b> to <b>{new_status}</b>: Workshop Settings requires either "
                f"<b>Advance / Deposit Paid</b> or <b>Internal / Account Approval Received</b> first."
            )
    if new_status == "Ready" and jc_name:
        has_out_insp = frappe.db.get_value("Workshop Job Card", jc_name, "outgoing_inspection_ref") or frappe.db.exists(
            "Inspection_Out", {"job_number": jc_name, "docstatus": ["<", 2]}
        )
        if not has_out_insp:
            frappe.throw(
                f"Cannot mark <b>{jc_name}</b> as <b>Ready</b> until an <b>Outgoing Inspection (Inspection_Out)</b> "
                f"has been completed and linked to this Job Card."
            )
    if not jc_name or new_status in ("Waiting Parts", "Check-In", None):
        return
    unissued = frappe.db.get_all(
        "Job Card Part",
        filters={"parent": jc_name, "is_issued": 0, "is_returned": 0},
        fields=["item_code", "qty"]
    )
    if unissued:
        items_txt = ", ".join(f"{r.item_code} ({flt(r.qty)})" for r in unissued)
        frappe.throw(
            f"Cannot move <b>{jc_name}</b> to <b>{new_status}</b> while parts are still unissued: "
            f"<b>{items_txt}</b>. Please issue all parts first."
        )

@frappe.whitelist()
def guarded_kanban_move(doctype, docname, fieldname, value, **kwargs):
    """Intercepts Frappe v16 Kanban drag-and-drop card moves."""
    from frappe.desk.doctype.kanban_board.kanban_board import update_order_for_single_card
    if doctype == "Workshop Job Card" and fieldname == "status":
        _check_job_card_parts_issued(docname, value)
    return update_order_for_single_card(doctype, docname, fieldname, value, **kwargs)

@frappe.whitelist()
def guarded_set_value(doctype, name, fieldname, value=None):
    """Intercepts frappe.client.set_value calls from Kanban or list edits."""
    from frappe.client import set_value
    if doctype == "Workshop Job Card":
        if isinstance(fieldname, dict) and "status" in fieldname:
            _check_job_card_parts_issued(name, fieldname["status"])
        elif fieldname == "status":
            _check_job_card_parts_issued(name, value)
    return set_value(doctype, name, fieldname, value)

@frappe.whitelist()
def guarded_kanban_bulk_order(doctype, card_order, **kwargs):
    """Intercepts Frappe v16 Kanban drag-and-drop via update_order."""
    from frappe.desk.doctype.kanban_board.kanban_board import update_order
    if doctype == "Workshop Job Card":
        order_dict = frappe.parse_json(card_order) if isinstance(card_order, str) else (card_order or {})
        for target_status, card_names in order_dict.items():
            for jc_name in (card_names or []):
                current_status = frappe.db.get_value("Workshop Job Card", jc_name, "status")
                if current_status != target_status:
                    _check_job_card_parts_issued(jc_name, target_status)
    return update_order(doctype, card_order, **kwargs)

def sync_inspection_to_job_card(doc, method=None):
    """2-way sync of VIN, Registration Number, Odometer, and Job Card links between Inspection_M/Out and Vehicle Unit/Job Card."""
    vin = (getattr(doc, "vin_number", None) or "").strip()
    reg = (getattr(doc, "registration_number", None) or "").strip()
    jc_name = (getattr(doc, "job_number", None) or "").strip()

    # 1. Resolve Vehicle Unit by VIN or Registration Number
    veh_name = None
    if vin:
        veh_name = (vin if frappe.db.exists("Vehicle Unit", vin) else None) or frappe.db.get_value("Vehicle Unit", {"vin_number": vin}, "name")
    if not veh_name and reg:
        veh_name = frappe.db.get_value("Vehicle Unit", {"registration_number": reg}, "name")

    # 2. Keep Vehicle Unit Registration & Odometer synced if updated on the Inspection
    if veh_name:
        if reg and not frappe.db.get_value("Vehicle Unit", veh_name, "registration_number"):
            frappe.db.set_value("Vehicle Unit", veh_name, "registration_number", reg)
        if not vin:
            stored_vin = frappe.db.get_value("Vehicle Unit", veh_name, "vin_number") or veh_name
            frappe.db.set_value(doc.doctype, doc.name, "vin_number", stored_vin)

    # 3. Auto-find open Workshop Job Card if job_number was left blank on the Inspection
    if not jc_name and veh_name:
        jc_name = frappe.db.get_value(
            "Workshop Job Card",
            {"vehicle": veh_name, "docstatus": 0, "status": ["!=", "Invoiced"]},
            "name",
            order_by="modified desc"
        )
        if jc_name:
            frappe.db.set_value(doc.doctype, doc.name, "job_number", jc_name)

    if not jc_name or not frappe.db.exists("Workshop Job Card", jc_name):
        return

    # 4. Link Inspection back onto Workshop Job Card and sync Odometer
    if doc.doctype == "Inspection_M":
        frappe.db.set_value("Workshop Job Card", jc_name, "incoming_inspection_ref", doc.name)
        if getattr(doc, "km", None):
            cur_odo = frappe.db.get_value("Workshop Job Card", jc_name, "odometer_in")
            if not cur_odo:
                frappe.db.set_value("Workshop Job Card", jc_name, "odometer_in", doc.km)
    elif doc.doctype == "Inspection_Out":
        frappe.db.set_value("Workshop Job Card", jc_name, "outgoing_inspection_ref", doc.name)
        if getattr(doc, "km__out", None):
            frappe.db.set_value("Workshop Job Card", jc_name, "odometer_out", doc.km__out)
            if veh_name:
                frappe.db.set_value("Vehicle Unit", veh_name, "current_odometer", doc.km__out)

@frappe.whitelist()
def get_or_prepare_inspection(job_card_name, inspection_doctype="Inspection_M"):
    """Returns existing Inspection_M / Inspection_Out name or pre-filled defaults to open a new form."""
    jc = frappe.get_doc("Workshop Job Card", job_card_name)

    existing_field = "incoming_inspection_ref" if inspection_doctype == "Inspection_M" else "outgoing_inspection_ref"
    existing_name = getattr(jc, existing_field, None) or frappe.db.get_value(
        inspection_doctype, {"job_number": jc.name, "docstatus": ["<", 2]}, "name"
    )
    if existing_name and frappe.db.exists(inspection_doctype, existing_name):
        return {"action": "open", "doctype": inspection_doctype, "name": existing_name}

    veh = frappe.db.get_value(
        "Vehicle Unit", jc.vehicle, ["vin_number", "registration_number", "make", "model"], as_dict=True
    ) or {}
    cust_name = frappe.db.get_value("Customer", jc.customer, "customer_name") if jc.customer else ""

    defaults = {
        "job_number": jc.name,
        "vin_number": veh.get("vin_number") or jc.vehicle or "",
        "registration_number": veh.get("registration_number") or "",
        "customer_name": cust_name or "",
        "truck_model": " ".join(filter(None, [veh.get("make"), veh.get("model")])),
        "date": frappe.utils.today(),
    }

    if inspection_doctype == "Inspection_M":
        defaults["km"] = int(jc.odometer_in or 0)
    else:
        defaults["km__out"] = int(jc.odometer_out or jc.odometer_in or 0)
        in_ref = getattr(jc, "incoming_inspection_ref", None) or frappe.db.get_value(
            "Inspection_M", {"job_number": jc.name, "docstatus": ["<", 2]}, "name"
        )
        if in_ref:
            defaults["incoming_inspection_number"] = in_ref

    return {"action": "new", "doctype": inspection_doctype, "defaults": defaults}

@frappe.whitelist()
def workshop_biometric_punch(device_id, biometric_id, job_card_name):
    """Dedicated Workshop Biometric API: validates device_id + workshop biometric_id + Employee user_id and toggles Job Card timer."""
    from workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card import (
        start_job_timer,
        stop_job_timer,
    )

    dev_id = str(device_id or "").strip()
    bio_id = str(biometric_id or "").strip()
    jc_name = str(job_card_name or "").strip()

    if not dev_id or not frappe.db.exists("Workshop Biometric Device", {"device_id": dev_id, "is_active": 1}):
        frappe.throw(f"Unregistered or inactive Workshop Biometric Device: <b>{dev_id}</b>.")

    emp = frappe.db.get_value(
        "Employee",
        {"custom_workshop_biometric_id": bio_id, "status": "Active"},
        ["name", "employee_name", "user_id"],
        as_dict=True
    ) or frappe.db.get_value(
        "Employee",
        {"name": bio_id, "status": "Active"},
        ["name", "employee_name", "user_id"],
        as_dict=True
    )

    if not emp or not emp.user_id:
        frappe.throw(f"No active Employee with an ERPNext User found for Workshop Biometric ID <b>{bio_id}</b>.")

    jc = frappe.get_doc("Workshop Job Card", jc_name)
    running = next((t for t in jc.time_logs if t.log_status == "Running" and t.technician_user == emp.user_id), None)

    orig_user = frappe.session.user
    try:
        frappe.set_user(emp.user_id)
        if running:
            res = stop_job_timer(jc_name, action="Paused", notes=f"Biometric Pause [{dev_id}]")
            return {
                "employee_id": emp.name,
                "employee_name": emp.employee_name,
                "device_id": dev_id,
                "action": "Paused",
                "details": res
            }
        else:
            res = start_job_timer(jc_name)
            jc.reload()
            for t in reversed(jc.time_logs):
                if t.log_status == "Running" and t.technician_user == emp.user_id:
                    frappe.db.set_value("Job Card Time Log", t.name, "notes", f"{t.notes or 'Started'} [{dev_id}]")
                    break
            return {
                "employee_id": emp.name,
                "employee_name": emp.employee_name,
                "device_id": dev_id,
                "action": res.get("status", "Started").title(),
                "details": res
            }
    finally:
        frappe.set_user(orig_user)

@frappe.whitelist()
def prepare_quotation_from_inspection(inspection_name):
    """Fetches vehicle, customer, odometer, and work-to-be-done details from a submitted Inspection_M for Quotation."""
    insp = frappe.get_doc("Inspection_M", inspection_name)
    if insp.docstatus != 1:
        frappe.throw("Incoming Inspection (Inspection_M) must be submitted before creating a Quotation.")

    vin = (getattr(insp, "vin_number", None) or "").strip().upper()
    reg = (getattr(insp, "registration_number", None) or "").strip().upper()
    model_txt = (getattr(insp, "truck_model", None) or getattr(insp, "equipment_model", None) or "").strip()
    cust_input = (getattr(insp, "customer_name", None) or "").strip()

    # 1. Resolve Customer ID (match by exact name or customer_name)
    customer_id = None
    if cust_input:
        customer_id = (
            (cust_input if frappe.db.exists("Customer", cust_input) else None)
            or frappe.db.get_value("Customer", {"customer_name": cust_input}, "name")
        )

    # 2. Resolve or auto-create Vehicle Unit by VIN or Registration Number
    veh_id = None
    if vin:
        veh_id = (vin if frappe.db.exists("Vehicle Unit", vin) else None) or frappe.db.get_value("Vehicle Unit", {"vin_number": vin}, "name")
    if not veh_id and reg:
        veh_id = frappe.db.get_value("Vehicle Unit", {"registration_number": reg}, "name")

    if not veh_id and (vin or reg):
        veh_doc = frappe.new_doc("Vehicle Unit")
        veh_doc.vin_number = vin or reg
        if frappe.db.has_column("Vehicle Unit", "vin"):
            veh_doc.vin = vin or reg
        if reg:
            veh_doc.registration_number = reg
        parts = model_txt.split(" ", 1) if model_txt else []
        veh_doc.make = parts[0] if parts else "Unknown"
        veh_doc.model = parts[1] if len(parts) > 1 else (model_txt or "Unknown")
        if customer_id:
            veh_doc.customer = customer_id
        if getattr(insp, "km", None):
            veh_doc.current_odometer = flt(insp.km)
        veh_doc.insert(ignore_permissions=True)
        veh_id = veh_doc.name

    return {
        "quotation_to": "Customer",
        "items": [],
        "party_name": customer_id or "",
        "custom_incoming_inspection": insp.name,
        "custom_vehicle_unit": veh_id or "",
        "custom_vin_number": vin,
        "custom_registration_number": reg,
        "custom_vehicle_model": model_txt,
        "custom_odometer_in": int(getattr(insp, "km", 0) or 0),
        "custom_hour_meter": str(getattr(insp, "hour_meter", None) or getattr(insp, "hours", None) or "").strip(),
        "custom_equipment_sno": (getattr(insp, "equipment_serial_number", None) or getattr(insp, "equipment_sno", None) or "").strip(),
        "custom_equipment_model": (getattr(insp, "equipment_model", None) or "").strip(),
        "custom_inspection_details": (getattr(insp, "inspection_details", None) or "").strip(),
        "custom_work_to_be_done": (getattr(insp, "detail_of_work_to_be_done", None) or "").strip(),
    }

def sync_advance_payment_to_job_card(doc, method=None):
    """Automatically marks Advance Paid on the linked Workshop Job Card when a Payment Entry is submitted against its Sales Order or Proforma Invoice."""
    if getattr(doc, "payment_type", None) != "Receive":
        return

    linked_job_cards = {}
    for ref in getattr(doc, "references", []) or []:
        if ref.reference_doctype == "Sales Order" and ref.reference_name:
            jc_name = (
                frappe.db.get_value("Sales Order", ref.reference_name, "custom_job_card")
                or frappe.db.get_value("Workshop Job Card", {"sales_order_ref": ref.reference_name, "docstatus": 0}, "name")
            )
            if jc_name:
                so_advance = flt(frappe.db.get_value("Sales Order", ref.reference_name, "advance_paid"))
                linked_job_cards[jc_name] = max(so_advance, flt(ref.allocated_amount))
        elif ref.reference_doctype == "Sales Invoice" and ref.reference_name:
            jc_name = (
                frappe.db.get_value("Sales Invoice", ref.reference_name, "custom_job_card")
                or frappe.db.get_value("Workshop Job Card", {"customer_invoice_ref": ref.reference_name, "docstatus": 0}, "name")
            )
            if jc_name:
                linked_job_cards[jc_name] = flt(ref.allocated_amount)

    for jc_name, paid_amt in linked_job_cards.items():
        jc = frappe.get_doc("Workshop Job Card", jc_name)
        if jc.docstatus != 0:
            continue
        jc.is_advance_paid = 1
        jc.advance_amount = max(flt(getattr(jc, "advance_amount", 0)), paid_amt)
        jc.advance_payment_ref = doc.name
        if jc.status == "Waiting Quote Approval":
            has_unissued = any(not p.is_issued and not p.is_returned for p in jc.parts)
            jc.status = "Waiting Parts" if has_unissued else "Check-In"
        jc.save(ignore_permissions=True)
        jc.add_comment(
            "Comment",
            text=f"<b>Advance Payment Received:</b> R {paid_amt:,.2f} via <b>{doc.name}</b> — Job Card unlocked for parts & work."
        )

@frappe.whitelist()
def get_floor_wip_summary():
    """Returns live Floor WIP counts and total Rand value for the Workshop Job Card list banner."""
    open_jobs = frappe.get_all(
        "Workshop Job Card",
        filters={"docstatus": 0, "status": ["!=", "Invoiced"]},
        fields=["status", "grand_total"]
    )
    return {
        "total_wip_count": len(open_jobs),
        "total_wip_value": round(sum(flt(j.grand_total) for j in open_jobs), 2),
        "waiting_parts": sum(1 for j in open_jobs if j.status == "Waiting Parts"),
        "waiting_approval": sum(1 for j in open_jobs if j.status == "Waiting Quote Approval"),
        "in_progress": sum(1 for j in open_jobs if j.status in ("Check-In", "In Progress", "Quality Control")),
        "ready": sum(1 for j in open_jobs if j.status == "Ready"),
    }

def route_job_card_stock_to_wip(doc, method=None):
    """Routes Stock Entry (Material Issue / Return) expense_account to Workshop WIP Asset Account when Financial WIP is enabled."""
    if getattr(doc, "stock_entry_type", None) not in ("Material Issue", "Material Receipt"):
        return
    if not getattr(doc, "custom_job_card", None) and not any(getattr(i, "custom_job_card", None) for i in doc.items):
        return

    ws = frappe.get_single("Workshop Settings")
    cfg = get_company_workshop_config(getattr(doc, "company", None))
    wip_acc = cfg.get("workshop_wip_account")
    if not getattr(ws, "enable_financial_wip", 0) or not wip_acc:
        return

    for item in doc.items:
        if getattr(doc, "custom_job_card", None) or getattr(item, "custom_job_card", None):
            item.expense_account = wip_acc

def clear_job_card_wip_on_invoice(doc, method=None):
    """Clears issued parts cost from Workshop WIP Asset Account to Workshop COGS Account when final Sales Invoice is submitted."""
    jc_name = getattr(doc, "custom_job_card", None)
    if not jc_name:
        for item in getattr(doc, "items", []) or []:
            if getattr(item, "sales_order", None):
                jc_name = frappe.db.get_value("Sales Order", item.sales_order, "custom_job_card")
                if jc_name:
                    break
    if not jc_name or not frappe.db.exists("Workshop Job Card", jc_name):
        return

    ws = frappe.get_single("Workshop Settings")
    cfg = get_company_workshop_config(getattr(doc, "company", None))
    wip_acc = cfg.get("workshop_wip_account")
    cogs_acc = cfg.get("workshop_cogs_account")
    if not getattr(ws, "enable_financial_wip", 0) or not wip_acc or not cogs_acc:
        return

    jc = frappe.get_doc("Workshop Job Card", jc_name)
    if getattr(jc, "wip_clearing_je", None) and frappe.db.get_value("Journal Entry", jc.wip_clearing_je, "docstatus") == 1:
        return

    issued_cost = round(sum(
        flt(p.qty) * flt(p.cost_rate)
        for p in jc.parts
        if getattr(p, "is_issued", 0) and not getattr(p, "is_returned", 0)
    ), 2)

    if issued_cost <= 0:
        return

    je = frappe.new_doc("Journal Entry")
    je.voucher_type = "Journal Entry"
    je.company = doc.company
    je.posting_date = doc.posting_date or frappe.utils.today()
    je.user_remark = f"Clear Workshop WIP to COGS for Job Card {jc.name} against Invoice {doc.name}"
    je.append("accounts", {
        "account": cogs_acc,
        "debit_in_account_currency": issued_cost,
        "cost_center": getattr(doc, "cost_center", None)
    })
    je.append("accounts", {
        "account": wip_acc,
        "credit_in_account_currency": issued_cost,
        "cost_center": getattr(doc, "cost_center", None)
    })
    je.insert(ignore_permissions=True)
    je.submit()

    frappe.db.set_value("Workshop Job Card", jc.name, "wip_clearing_je", je.name, update_modified=False)
    jc.add_comment("Comment", text=f"<b>Financial WIP Cleared:</b> R {issued_cost:,.2f} moved from WIP to COGS via <b>{je.name}</b>.")

def ensure_sales_order_for_job_card_invoice(doc, method=None):
    """If a Sales Invoice is created for a Workshop Job Card without a Sales Order, auto-creates & submits a linked Sales Order."""
    if getattr(doc, "is_return", 0):
        return

    jc_name = getattr(doc, "custom_job_card", None)
    if not jc_name and getattr(doc, "remarks", None):
        m = re.search(r"Job Card:\s*(JC-[A-Z0-9-]+)", doc.remarks)
        if m:
            jc_name = m.group(1)
    if not jc_name and doc.name:
        jc_name = (
            frappe.db.get_value("Workshop Job Card", {"customer_invoice_ref": doc.name}, "name")
            or frappe.db.get_value("Workshop Job Card", {"insurer_invoice_ref": doc.name}, "name")
        )

    if not jc_name or not frappe.db.exists("Workshop Job Card", jc_name):
        return

    if not getattr(doc, "custom_job_card", None) and frappe.db.has_column("Sales Invoice", "custom_job_card"):
        doc.custom_job_card = jc_name

    if any(getattr(i, "sales_order", None) for i in getattr(doc, "items", []) or []):
        return

    jc = frappe.get_doc("Workshop Job Card", jc_name)
    existing_so = getattr(jc, "sales_order_ref", None)
    if existing_so and frappe.db.exists("Sales Order", existing_so) and frappe.db.get_value("Sales Order", existing_so, "docstatus") == 1:
        so = frappe.get_doc("Sales Order", existing_so)
    else:
        so = frappe.new_doc("Sales Order")
        so.customer = doc.customer
        so.company = doc.company or frappe.defaults.get_user_default("Company") or frappe.db.get_single_value("Global Defaults", "default_company")
        so.transaction_date = doc.posting_date or frappe.utils.today()
        so.delivery_date = doc.posting_date or frappe.utils.today()
        if frappe.db.has_column("Sales Order", "custom_job_card"):
            so.custom_job_card = jc.name
        if frappe.db.has_column("Sales Order", "custom_vehicle") and getattr(jc, "vehicle", None):
            so.custom_vehicle = jc.vehicle
        if getattr(doc, "taxes_and_charges", None):
            so.taxes_and_charges = doc.taxes_and_charges

        for inv_item in doc.items:
            so.append("items", {
                "item_code": inv_item.item_code,
                "item_name": inv_item.item_name,
                "description": inv_item.description,
                "qty": inv_item.qty,
                "uom": inv_item.uom,
                "rate": inv_item.rate,
                "warehouse": getattr(inv_item, "warehouse", None),
            })

        for tax in getattr(doc, "taxes", []) or []:
            so.append("taxes", {
                "charge_type": tax.charge_type,
                "account_head": tax.account_head,
                "description": tax.description,
                "rate": tax.rate,
                "tax_amount": tax.tax_amount,
            })

        so.set_missing_values()
        so.insert(ignore_permissions=True)
        so.submit()
        frappe.db.set_value("Workshop Job Card", jc.name, "sales_order_ref", so.name, update_modified=False)
        jc.add_comment("Comment", text=f"<b>Sales Order Auto-Created:</b> <b>{so.name}</b> linked to Invoice.")

    for idx, inv_item in enumerate(doc.items):
        if idx < len(so.items):
            inv_item.sales_order = so.name
            inv_item.so_detail = so.items[idx].name

def notify_buyer_on_material_request(doc, method=None):
    """Notifies Purchasing / Buyer via Desk Notification, Email, and WhatsApp Webhook when a Workshop Material Request is submitted."""
    jc_name = getattr(doc, "custom_job_card", None) or getattr(doc, "workshop_job_card", None)
    if not jc_name and getattr(doc, "remarks", None):
        m = re.search(r"(JC-[A-Z0-9-]+)", doc.remarks)
        if m:
            jc_name = m.group(1)

    if not jc_name:
        return

    ws = frappe.get_single("Workshop Settings")
    if not cint(getattr(ws, "notify_buyer_on_mr", 1)):
        return

    jc = frappe.db.get_value("Workshop Job Card", jc_name, ["vehicle", "customer", "job_type"], as_dict=True) or {}
    veh = jc.get("vehicle") or "N/A"
    cust = jc.get("customer") or "N/A"
    mr_url = frappe.utils.get_url(f"/desk/material-request/{doc.name}")

    # 1. Create Desk Bell Notification for all Purchase Users / Purchase Managers + configured email users
    purchase_users = frappe.db.sql_list("""
        SELECT DISTINCT parent FROM `tabHas Role`
        WHERE role IN ('Purchase User', 'Purchase Manager') AND parenttype = 'User'
    """)
    raw_emails = (getattr(ws, "buyer_notification_emails", None) or "").strip()
    configured_emails = [e.strip() for e in raw_emails.replace("\n", ",").split(",") if "@" in e]

    target_users = set(u for u in purchase_users if frappe.db.get_value("User", u, "enabled"))
    for em in configured_emails:
        if frappe.db.exists("User", em):
            target_users.add(em)

    subject = f"New Workshop Material Request: {doc.name} ({jc_name} | {veh})"
    for user_id in target_users:
        try:
            frappe.get_doc({
                "doctype": "Notification Log",
                "subject": subject,
                "for_user": user_id,
                "type": "Alert",
                "document_type": "Material Request",
                "document_name": doc.name,
                "email_content": f"Parts required for Job Card <b>{jc_name}</b> (Vehicle: <b>{veh}</b>, Customer: <b>{cust}</b>)."
            }).insert(ignore_permissions=True)
        except Exception:
            pass

    # 2. Send Email to Buyer Recipients
    all_recipients = sorted(set(configured_emails + [u for u in target_users if "@" in u]))
    rows_html = "".join(
        f"<tr><td style='padding:6px;border:1px solid #cbd5e1;'>{i.item_code}</td>"
        f"<td style='padding:6px;border:1px solid #cbd5e1;'>{i.item_name or i.description or ''}</td>"
        f"<td style='padding:6px;border:1px solid #cbd5e1;text-align:right;'><b>{i.qty}</b></td>"
        f"<td style='padding:6px;border:1px solid #cbd5e1;'>{i.warehouse or ''}</td></tr>"
        for i in doc.items
    )
    email_html = f"""
    <div style="font-family:Arial,sans-serif;max-width:640px;color:#1e293b;">
        <h3 style="margin:0 0 8px 0;color:#0f172a;">New Workshop Parts Order Request: {doc.name}</h3>
        <p style="margin:0 0 12px 0;font-size:13px;">
            <b>Job Card:</b> {jc_name} &bull; <b>Vehicle:</b> {veh} &bull; <b>Customer:</b> {cust}
        </p>
        <table style="width:100%;border-collapse:collapse;font-size:13px;margin-bottom:14px;">
            <thead>
                <tr style="background:#f1f5f9;">
                    <th style="padding:6px;border:1px solid #cbd5e1;text-align:left;">Item Code</th>
                    <th style="padding:6px;border:1px solid #cbd5e1;text-align:left;">Description</th>
                    <th style="padding:6px;border:1px solid #cbd5e1;text-align:right;">Qty</th>
                    <th style="padding:6px;border:1px solid #cbd5e1;text-align:left;">Warehouse</th>
                </tr>
            </thead>
            <tbody>{rows_html}</tbody>
        </table>
        <a href="{mr_url}" style="display:inline-block;background:#2563eb;color:#ffffff;padding:8px 14px;border-radius:6px;text-decoration:none;font-weight:bold;font-size:13px;">
            Open Material Request &amp; Raise Purchase Order
        </a>
    </div>
    """
    if all_recipients:
        try:
            frappe.sendmail(recipients=all_recipients, subject=subject, message=email_html, now=True)
        except Exception:
            frappe.log_error(frappe.get_traceback(), "Buyer Material Request Email Error")

    # 3. Optional WhatsApp Webhook Alert to Buyer
    webhook = (getattr(ws, "digest_whatsapp_webhook_url", None) or "").strip()
    raw_phones = (getattr(ws, "buyer_whatsapp_numbers", None) or "").strip()
    phones = ["".join(ch for ch in p if ch.isdigit()) for p in raw_phones.replace("\n", ",").split(",") if any(ch.isdigit() for ch in p)]
    if webhook and phones:
        import requests
        items_txt = "\n".join(f"• {i.item_code} ({i.item_name}) x {i.qty}" for i in doc.items)
        wa_msg = f"*NEW PARTS ORDER REQUEST*\nMR: *{doc.name}*\nJob Card: *{jc_name}* ({veh})\n\n{items_txt}\n\nOpen: {mr_url}"
        for ph in phones:
            try:
                requests.post(webhook, json={"phone": ph, "message": wa_msg}, timeout=8)
            except Exception:
                pass

def get_company_workshop_config(company=None):
    """Returns per-company overrides from Workshop Settings with clean fallback to global defaults."""
    ws = frappe.get_single("Workshop Settings")
    res = {
        "default_parts_warehouse": getattr(ws, "default_parts_warehouse", None),
        "workshop_wip_account": getattr(ws, "workshop_wip_account", None),
        "workshop_cogs_account": getattr(ws, "workshop_cogs_account", None),
        "pastel_sales_contra": getattr(ws, "pastel_sales_contra", None) or "1000000",
        "pastel_purchases_contra": getattr(ws, "pastel_purchases_contra", None) or "2000000",
    }
    if company:
        for row in getattr(ws, "company_overrides", []) or []:
            if row.company == company:
                if getattr(row, "default_parts_warehouse", None):
                    res["default_parts_warehouse"] = row.default_parts_warehouse
                if getattr(row, "workshop_wip_account", None):
                    res["workshop_wip_account"] = row.workshop_wip_account
                if getattr(row, "workshop_cogs_account", None):
                    res["workshop_cogs_account"] = row.workshop_cogs_account
                if getattr(row, "pastel_sales_contra", None):
                    res["pastel_sales_contra"] = row.pastel_sales_contra
                if getattr(row, "pastel_purchases_contra", None):
                    res["pastel_purchases_contra"] = row.pastel_purchases_contra
                break
    return res

def apply_company_naming_series(doc, method=None):
    """Applies Shared, Auto Company Abbreviation ({company_abbr}), or Custom Per-Company Naming Series across all DocTypes."""
    mode = frappe.db.get_single_value("Workshop Settings", "naming_series_mode") or "Shared Global Series"
    if mode == "Shared Global Series":
        return

    company = getattr(doc, "company", None) or frappe.defaults.get_user_default("Company") or frappe.db.get_single_value("Global Defaults", "default_company")
    if not company:
        return

    abbr_series_map = {
        "Workshop Job Card": "JC-.{company_abbr}.-.YY.-.#####",
        "Quotation": "QTN-.{company_abbr}.-.YY.-.#####",
        "Sales Order": "SO-.{company_abbr}.-.YY.-.#####",
        "Sales Invoice": "INV-.{company_abbr}.-.YY.-.#####",
        "Material Request": "MR-.{company_abbr}.-.YY.-.#####",
        "Purchase Order": "PO-.{company_abbr}.-.YY.-.#####",
        "Purchase Invoice": "PINV-.{company_abbr}.-.YY.-.#####",
        "Stock Entry": "STE-.{company_abbr}.-.YY.-.#####",
        "Payment Entry": "PAY-.{company_abbr}.-.YY.-.#####",
        "Inspection_M": "INS-IN-.{company_abbr}.-.YY.-.#####",
        "Inspection_Out": "INS-OUT-.{company_abbr}.-.YY.-.#####",
    }

    custom_field_map = {
        "Workshop Job Card": "job_card_naming_series",
        "Quotation": "quotation_naming_series",
        "Sales Order": "sales_order_naming_series",
        "Sales Invoice": "invoice_naming_series",
        "Material Request": "material_request_naming_series",
        "Purchase Order": "purchase_order_naming_series",
        "Purchase Invoice": "purchase_invoice_naming_series",
        "Stock Entry": "stock_entry_naming_series",
        "Payment Entry": "payment_entry_naming_series",
        "Inspection_M": "inspection_in_naming_series",
        "Inspection_Out": "inspection_out_naming_series",
    }

    chosen_series = abbr_series_map.get(doc.doctype)

    if mode == "Custom Series per Company Override":
        ws = frappe.get_single("Workshop Settings")
        cf_name = custom_field_map.get(doc.doctype)
        for row in getattr(ws, "company_overrides", []) or []:
            if row.company == company and cf_name and getattr(row, cf_name, None):
                chosen_series = row.get(cf_name).strip()
                break

    if chosen_series and frappe.get_meta(doc.doctype).has_field("naming_series"):
        doc.naming_series = chosen_series
