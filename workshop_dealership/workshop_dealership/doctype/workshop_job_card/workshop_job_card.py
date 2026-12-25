import frappe
from frappe.model.document import Document
from frappe.utils import flt, today, cint

class WorkshopJobCard(Document):
    def before_insert(self):
        if hasattr(self, "job_number"):
            if not self.job_number or frappe.db.exists("Workshop Job Card", {"job_number": self.job_number}):
                self.job_number = self.name

    def validate(self):
        for p in getattr(self, "parts", []) or []:
            if not p.item_code:
                continue
            item_meta = frappe.db.get_value("Item", p.item_code, ["has_serial_no", "warranty_period"], as_dict=True) or {}
            p.has_serial_no = cint(item_meta.get("has_serial_no"))
            if not cint(getattr(p, "warranty_months", 0)) and cint(item_meta.get("warranty_period")) > 0:
                p.warranty_months = max(1, round(cint(item_meta.get("warranty_period")) / 30))
            if p.has_serial_no and not getattr(p, "is_returned", 0) and not (getattr(p, "serial_or_dot_no", None) or "").strip():
                frappe.throw(f"Row #{p.idx}: Item <b>{p.item_code}</b> is a Serialized Item in Item Master. Please select a <b>Serial No</b>.")

        for t in list(getattr(self, "time_logs", []) or []):
            if not t.technician_user and not t.start_time and not t.end_time:
                self.time_logs.remove(t)
        self.calculate_totals()
        self.cleanup_removed_buyouts()
        self.sync_material_requests()
        if self.status == "Waiting Parts" and not any(not p.is_issued and not p.is_returned for p in self.parts):
            self.status = "In Progress" if any(not p.is_returned for p in self.parts) else "Check-In"
        self.validate_status_transitions()

    def validate_status_transitions(self):
        if self.docstatus != 0 or self.is_new():
            return
        old_status = frappe.db.get_value("Workshop Job Card", self.name, "status")
        unissued = [f"{p.item_code} ({flt(p.qty)})" for p in self.parts if not p.is_issued and not p.is_returned]
        if old_status == "Waiting Parts" and self.status not in ("Waiting Parts", "Check-In") and unissued:
            frappe.throw(
                f"Cannot change status to <b>{self.status}</b> while parts are still unissued: "
                f"<b>{', '.join(unissued)}</b>. Please issue all parts first."
            )

    def before_submit(self):
        unissued = [f"{p.item_code} ({p.qty})" for p in self.parts if not p.is_issued and not p.is_returned]
        if unissued:
            frappe.throw(
                f"Cannot submit Job Card while parts are still unissued or awaiting stock: <b>{', '.join(unissued)}</b>. "
                f"Please issue all parts or use <b>Close & Settle</b> first."
            )

        unposted_buyouts = [b.description for b in self.buyouts if not getattr(b, "purchase_order_ref", None) and not b.purchase_invoice_ref]
        if unposted_buyouts:
            frappe.throw(
                f"Cannot submit Job Card with unposted buyouts: <b>{', '.join(unposted_buyouts)}</b>. "
                f"Please run <b>Actions > Post Supplier Buyouts</b> first."
            )

        if self.status != "Invoiced":
            self.status = "Invoiced"

    def on_cancel(self):
        linked_mrs = frappe.db.get_all("Material Request", filters={"custom_job_card": self.name}, fields=["name", "docstatus", "per_ordered"])
        for mr_info in linked_mrs:
            if mr_info.docstatus == 1 and flt(mr_info.per_ordered) == 0:
                mr = frappe.get_doc("Material Request", mr_info.name)
                mr.flags.ignore_permissions = True
                mr.cancel()
            else:
                frappe.db.set_value("Material Request", mr_info.name, "custom_job_card", None)

        for p in self.parts:
            if p.material_request_ref:
                frappe.db.set_value("Job Card Part", p.name, "material_request_ref", None)
        self.db_set("status", "Check-In")

    def cleanup_removed_buyouts(self):
        if self.docstatus != 0 or self.is_new():
            return
        if not frappe.db.get_single_value("Workshop Settings", "auto_cancel_buyout_pi"):
            return

        old_doc = self.get_doc_before_save()
        if not old_doc:
            return

        current_row_names = {b.name for b in self.buyouts}
        for old_b in old_doc.buyouts:
            if old_b.name not in current_row_names:
                for dt, ref in [("Purchase Invoice", old_b.purchase_invoice_ref), ("Purchase Order", getattr(old_b, "purchase_order_ref", None))]:
                    if ref and frappe.db.exists(dt, ref):
                        doc = frappe.get_doc(dt, ref)
                        if doc.docstatus == 1:
                            doc.flags.ignore_permissions = True
                            doc.cancel()
                            frappe.msgprint(
                                msg=f"Auto-cancelled Buyout {dt} <b>{doc.name}</b> because the buyout row was removed.",
                                title=f"Buyout {dt} Cancelled",
                                indicator="orange"
                            )

    def after_insert(self):
        for p in self.parts:
            if p.is_issued or p.is_returned:
                continue
            if p.material_request_ref:
                frappe.db.set_value("Material Request", p.material_request_ref, "custom_job_card", self.name)

    def calculate_totals(self):
        total = 0
        for p in self.parts:
            if not flt(p.cost_rate) and p.item_code:
                wh = p.warehouse or "Stores - A"
                p.cost_rate = (
                    flt(frappe.db.get_value("Bin", {"item_code": p.item_code, "warehouse": wh}, "valuation_rate"))
                    or flt(frappe.db.get_value("Item", p.item_code, "valuation_rate"))
                    or flt(frappe.db.get_value("Item", p.item_code, "last_purchase_rate"))
                )
            p.amount = 0 if p.is_returned else flt(p.qty) * flt(p.sell_rate)
            total += p.amount
        for l in self.labour:
            l.amount = flt(l.hours) * flt(l.hourly_rate)
            total += l.amount
        for b in self.buyouts:
            b.sell_price = flt(b.cost_price) * (1 + flt(b.markup_percent) / 100.0)
            total += b.sell_price
        total += total * (flt(self.sundries_percent) / 100.0)
        self.grand_total = total

    def _notify_buyer(self, recipient_user, subject, message, ref_doctype, ref_name):
        if ref_doctype and ref_name and frappe.db.exists(ref_doctype, ref_name):
            doc = frappe.get_doc(ref_doctype, ref_name)
            doc.add_comment("Comment", text=message)
        if recipient_user and frappe.db.exists("User", recipient_user):
            frappe.get_doc({
                "doctype": "Notification Log",
                "subject": subject,
                "email_content": message,
                "for_user": recipient_user,
                "type": "Alert",
                "document_type": ref_doctype,
                "document_name": ref_name
            }).insert(ignore_permissions=True)

    def is_job_authorized(self):
        """Returns True if gate is disabled in Workshop Settings, or if Advance Paid / Internal Approval is ticked."""
        if self.job_type in ("Dealership Vehicle Recon", "Warranty"):
            return True
        require_gate = frappe.db.get_single_value("Workshop Settings", "require_approval_or_deposit_before_parts")
        if not require_gate:
            return True
        return bool(getattr(self, "is_advance_paid", 0) or getattr(self, "internal_approval_received", 0))

    def sync_material_requests(self):
        if getattr(self, "internal_approval_received", 0) and not getattr(self, "approved_by_user", None):
            self.approved_by_user = frappe.session.user
        if not self.is_job_authorized():
            if self.status == "Check-In" and self.parts:
                self.status = "Waiting Quote Approval"
            return
        if self.docstatus != 0 or getattr(self.flags, "skip_mr_sync", False):
            return
        if not any(not p.is_issued and not p.is_returned for p in self.parts):
            return
        demand = {}
        linked_mrs = set()
        for p in self.parts:
            if p.material_request_ref:
                mr_status = frappe.db.get_value("Material Request", p.material_request_ref, "docstatus")
                if mr_status != 1:
                    p.material_request_ref = None
                    continue
                linked_mrs.add(p.material_request_ref)
            if p.is_issued or p.is_returned or not p.item_code or not p.warehouse:
                continue
            if not frappe.db.get_value("Item", p.item_code, "is_stock_item"):
                continue
            key = (p.item_code, p.warehouse)
            demand.setdefault(key, {"qty": 0.0, "rows": []})
            demand[key]["qty"] += flt(p.qty)
            demand[key]["rows"].append(p)

        if not self.is_new():
            old_doc = self.get_doc_before_save()
            if old_doc:
                for old_p in old_doc.parts:
                    if old_p.material_request_ref:
                        linked_mrs.add(old_p.material_request_ref)

        if self.name:
            job_mrs = frappe.db.get_all("Material Request", filters={"custom_job_card": self.name, "docstatus": 1}, pluck="name")
            linked_mrs.update(job_mrs)
            # Also find any MR referenced in Purchase Orders for this Job Card
            po_mrs = frappe.db.sql("""
                SELECT DISTINCT poi.material_request
                FROM `tabPurchase Order Item` poi
                INNER JOIN `tabMaterial Request` mr ON poi.material_request = mr.name
                WHERE mr.custom_job_card = %s AND mr.docstatus = 1
            """, (self.name,), as_list=True)
            linked_mrs.update(r[0] for r in po_mrs if r[0])

        desired_shortfall = {}
        for (item_code, warehouse), data in demand.items():
            avail = flt(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty"))
            shortfall_qty = flt(data["qty"]) - max(avail, 0)
            if shortfall_qty > 0:
                desired_shortfall[(item_code, warehouse)] = shortfall_qty

        draft_po_items, submitted_ordered, unlinked_mrs, existing_unlinked_totals = {}, {}, [], {}
        for mr_name in linked_mrs:
            if not frappe.db.exists("Material Request", mr_name):
                continue
            mr = frappe.get_doc("Material Request", mr_name)
            if mr.docstatus != 1:
                continue
            po_rows = frappe.db.sql("""
                SELECT poi.parent AS po_name, poi.name AS po_item_name, poi.item_code, poi.warehouse,
                       IF(po.status = 'Closed', poi.received_qty, poi.qty) AS qty,
                       po.docstatus, po.owner
                FROM `tabPurchase Order Item` poi INNER JOIN `tabPurchase Order` po ON poi.parent = po.name
                WHERE poi.material_request = %s AND po.docstatus < 2
            """, (mr_name,), as_dict=True)
            if not po_rows:
                unlinked_mrs.append(mr)
                for item in mr.items:
                    key = (item.item_code, item.warehouse)
                    existing_unlinked_totals[key] = existing_unlinked_totals.get(key, 0.0) + flt(item.qty)
            else:
                for pr in po_rows:
                    key = (pr.item_code, pr.warehouse)
                    if pr.docstatus == 0:
                        po_doc = frappe.get_doc("Purchase Order", pr.po_name)
                        po_row = next((r for r in po_doc.items if r.name == pr.po_item_name), None)
                        if po_row:
                            draft_po_items.setdefault(key, []).append((po_doc, po_row, mr_name))
                    elif pr.docstatus == 1 and flt(pr.qty) > 0:
                        submitted_ordered.setdefault(key, {"qty": 0.0, "po_list": [], "po_name": pr.po_name, "buyer": pr.owner, "mr_name": mr_name})
                        submitted_ordered[key]["qty"] += flt(pr.qty)
                        submitted_ordered[key]["po_list"].append(f"{pr.po_name} ({flt(pr.qty)})")
                        submitted_ordered[key]["po_name"] = ", ".join(submitted_ordered[key]["po_list"])

        locked_po_qty = {}
        for key, sub_info in submitted_ordered.items():
            locked_po_qty[key] = locked_po_qty.get(key, 0.0) + flt(sub_info["qty"])

        for key, entries in draft_po_items.items():
            item_code, warehouse = key
            target_qty = desired_shortfall.get(key, 0.0)
            already_sub = flt(submitted_ordered.get(key, {}).get("qty", 0.0))
            draft_total = sum(flt(r.qty) for _, r, _ in entries)
            if target_qty < (already_sub + draft_total):
                allowed_draft = max(target_qty - already_sub, 0.0)
                po_doc, po_row, mr_name = entries[0]
                old_qty = flt(po_row.qty)
                if allowed_draft <= 0:
                    msg = f"<b>Job Card {self.name or '(New)'} ({self.vehicle}):</b> Extra qty for <b>{item_code}</b> no longer needed. Remove from Draft PO <b>{po_doc.name}</b>."
                    self._notify_buyer(po_doc.owner, f"Remove {item_code} from Draft PO {po_doc.name}", msg, "Purchase Order", po_doc.name)
                    frappe.msgprint(f"Notified buyer ({po_doc.owner}) to remove <b>{item_code}</b> from Draft PO <b>{po_doc.name}</b>.", indicator="orange")
                else:
                    po_row.qty = allowed_draft
                    po_doc.flags.ignore_permissions = True
                    po_doc.save()
                    msg = f"<b>Qty Reduced on Job Card {self.name or '(New)'} ({self.vehicle}):</b> Draft PO <b>{po_doc.name}</b> for <b>{item_code}</b> reduced from <b>{old_qty}</b> to <b>{allowed_draft}</b>."
                    self._notify_buyer(po_doc.owner, f"Draft PO {po_doc.name} Qty Reduced: {item_code}", msg, "Purchase Order", po_doc.name)
                    frappe.msgprint(f"Draft PO <b>{po_doc.name}</b> reduced ({old_qty} -> {allowed_draft}) and buyer notified.", indicator="blue")
                draft_total = allowed_draft
            locked_po_qty[key] = already_sub + draft_total

        for key, sub_info in submitted_ordered.items():
            target_qty = desired_shortfall.get(key, 0.0)
            if target_qty < flt(sub_info["qty"]):
                frappe.throw(f"Submitted PO <b>{sub_info['po_name']}</b> already ordered <b>{sub_info['qty']}</b> x <b>{key[0]}</b>. Contact buyer <b>{sub_info['buyer']}</b> first.")

        new_mr_lines = {}
        for key, target_qty in desired_shortfall.items():
            extra_needed = target_qty - flt(locked_po_qty.get(key, 0.0))
            if extra_needed > 0:
                new_mr_lines[key] = extra_needed

        if existing_unlinked_totals == new_mr_lines and len(unlinked_mrs) <= 1:
            for key in demand:
                if key not in new_mr_lines:
                    ref = (draft_po_items[key][0][2] if key in draft_po_items else submitted_ordered.get(key, {}).get("mr_name"))
                    if ref:
                        for row in demand[key]["rows"]:
                            row.material_request_ref = ref
            return

        for mr in unlinked_mrs:
            mr.flags.ignore_permissions = True
            mr.cancel()

        if not new_mr_lines:
            return

        mr = frappe.new_doc("Material Request")
        if getattr(self, "company", None):
            mr.company = self.company
        mr.material_request_type = "Purchase"
        mr.schedule_date = today()
        mr.set_warehouse = next(iter(new_mr_lines.keys()))[1]
        mr.custom_job_card = None if self.is_new() else self.name
        for (item_code, warehouse), qty_needed in new_mr_lines.items():
            mr.append("items", {"item_code": item_code, "warehouse": warehouse, "qty": qty_needed, "schedule_date": today()})
        mr.insert(ignore_permissions=True)
        mr.submit()

        for key in new_mr_lines:
            for row in demand[key]["rows"]:
                row.material_request_ref = mr.name
        if self.status in ("Check-In", "In Progress"):
            self.status = "Waiting Parts"

        for (item_code, warehouse), extra_qty in new_mr_lines.items():
            mr_item = next((i for i in mr.items if i.item_code == item_code and i.warehouse == warehouse), None)
            if (item_code, warehouse) in draft_po_items and mr_item:
                po_doc, orig_row, _ = draft_po_items[(item_code, warehouse)][0]
                po_doc.append("items", {"item_code": item_code, "item_name": orig_row.item_name, "description": orig_row.description, "uom": orig_row.uom, "stock_uom": orig_row.stock_uom, "conversion_factor": orig_row.conversion_factor or 1, "warehouse": warehouse, "qty": extra_qty, "rate": orig_row.rate, "schedule_date": today(), "material_request": mr.name, "material_request_item": mr_item.name})
                po_doc.flags.ignore_permissions = True
                po_doc.save()
                msg = f"<b>Additional Qty Added on Job Card {self.name or '(New)'} ({self.vehicle}):</b> Added <b>+{extra_qty}</b> x <b>{item_code}</b> (via {mr.name}) to Draft PO <b>{po_doc.name}</b>."
                self._notify_buyer(po_doc.owner, f"Draft PO {po_doc.name} Updated: +{extra_qty} {item_code}", msg, "Purchase Order", po_doc.name)
                frappe.msgprint(f"Created MR <b>{mr.name}</b> (+{extra_qty}) and added line to Draft PO <b>{po_doc.name}</b>. Buyer notified.", indicator="blue")
            elif (item_code, warehouse) in submitted_ordered:
                info = submitted_ordered[(item_code, warehouse)]
                repeat_msg = f"<div style=\"background-color:#dc2626;color:#ffffff;padding:10px 14px;border-radius:6px;font-weight:500;\"><b>REPEAT ORDER ALERT — Job Card {self.name or '(New)'} ({self.vehicle}):</b> PO <b>{info.get('orig_po') or info.get('po_name', '')}</b> already submitted for <b>{item_code}</b>. Repeat Order MR <b>{mr.name}</b> raised for <b>+{extra_qty}</b>.</div>"
                self._notify_buyer(info["buyer"], f"Repeat Order Alert: {item_code} (+{extra_qty}) for {self.vehicle}", repeat_msg, "Material Request", mr.name)
                frappe.msgprint(f"PO <b>{info['po_name']}</b> already raised. Created Repeat Order MR <b>{mr.name}</b> for <b>+{extra_qty}</b> and notified buyer <b>{info['buyer']}</b>.", title="Repeat Order Created", indicator="orange")
            else:
                frappe.msgprint(f"Material Request <b>{mr.name}</b> created for <b>{extra_qty}</b> x <b>{item_code}</b>.", indicator="orange")

    @frappe.whitelist()
    def issue_parts(self):
        pending = [p for p in self.parts if not p.is_issued and not p.is_returned]
        if not pending:
            frappe.throw("No pending parts to issue.")
        se = frappe.new_doc("Stock Entry")
        if getattr(self, "company", None):
            se.company = self.company
        se.stock_entry_type = "Material Issue"
        se.posting_date = today()
        if frappe.db.has_column("Stock Entry", "custom_job_card"):
            se.custom_job_card = self.name
        se.remarks = f"Job Card {self.name} | Vehicle {self.vehicle}"
        for p in pending:
            row = {"item_code": p.item_code, "s_warehouse": p.warehouse, "qty": p.qty}
            if frappe.db.has_column("Stock Entry Detail", "custom_job_card"):
                row["custom_job_card"] = self.name
            se.append("items", row)
        se.insert()
        se.submit()
        for p in pending:
            p.is_issued = 1
            p.stock_entry_ref = se.name
        self.flags.skip_mr_sync = True
        self.flags.skip_status_lock = True
        frappe.flags.skip_jc_status_lock = True
        try:
            self.save()
        finally:
            frappe.flags.skip_jc_status_lock = False
        return se.name

    def _get_or_create_buyout_item(self, b):
        if getattr(b, "item_code", None) and frappe.db.exists("Item", b.item_code):
            return b.item_code

        clean_name = (b.description or "").strip()[:140]
        if not clean_name:
            return "SUBLET-BUYOUT"

        existing_code = frappe.db.get_value("Item", {"item_name": clean_name}, "name") or (
            clean_name if frappe.db.exists("Item", clean_name) else None
        )
        if existing_code:
            b.item_code = existing_code
            return existing_code

        item_group = (
            frappe.db.get_value("Item Group", {"name": ["like", "%Part%"], "is_group": 0}, "name")
            or frappe.db.get_value("Item Group", {"is_group": 0}, "name")
            or "Products"
        )
        new_item = frappe.get_doc({
            "doctype": "Item",
            "item_code": clean_name,
            "item_name": clean_name,
            "description": clean_name,
            "item_group": item_group,
            "stock_uom": "Nos",
            "is_stock_item": 1,
            "valuation_rate": flt(b.cost_price),
            "standard_rate": flt(b.sell_price),
            "item_defaults": [{"default_warehouse": "Stores - A"}]
        })
        new_item.insert(ignore_permissions=True)
        b.item_code = new_item.name
        return new_item.name

    @frappe.whitelist()
    def post_buyouts(self):
        if self.docstatus != 0:
            frappe.throw("Cannot post buyouts on a submitted Job Card.")
        pending = [b for b in self.buyouts if not getattr(b, "purchase_order_ref", None) and not b.purchase_invoice_ref]
        if not pending:
            frappe.throw("All buyouts already have Purchase Orders posted.")

        flow_mode = frappe.db.get_single_value("Workshop Settings", "buyout_document_type") or "Purchase Order"
        posted_refs = []
        default_tax = frappe.db.get_value("Purchase Taxes and Charges Template", {"is_default": 1}, "name")

        for b in pending:
            real_item = self._get_or_create_buyout_item(b)

            # 1. ALWAYS create & submit a Purchase Order first for every buyout
            po = frappe.new_doc("Purchase Order")
            po.supplier = b.supplier
            po.transaction_date = today()
            po.schedule_date = today()
            po.custom_job_card = self.name
            po.append("items", {
                "item_code": real_item,
                "description": f"[{self.vehicle}] {b.description}",
                "schedule_date": today(),
                "warehouse": "Stores - A",
                "qty": 1,
                "rate": flt(b.cost_price),
                "custom_job_card": self.name
            })
            if default_tax:
                po.taxes_and_charges = default_tax
            po.set_missing_values()
            po.insert()
            po.submit()

            b.purchase_order_ref = po.name
            posted_refs.append(po.name)

            # 2. If configured & Supplier Inv # is provided, also create Purchase Invoice linked directly to that PO
            if flow_mode == "Purchase Order + Linked Purchase Invoice" and b.supplier_invoice_no:
                po_item = po.items[0]
                pi = frappe.new_doc("Purchase Invoice")
                pi.supplier = b.supplier
                pi.bill_no = b.supplier_invoice_no
                pi.bill_date = today()
                pi.posting_date = today()
                pi.remarks = f"Workshop Buyout | Job Card: {self.name} | Vehicle: {self.vehicle}"
                pi.append("items", {
                    "item_code": real_item,
                    "description": f"[{self.vehicle}] {b.description}",
                    "qty": 1,
                    "rate": flt(b.cost_price),
                    "purchase_order": po.name,
                    "po_detail": po_item.name
                })
                if default_tax:
                    pi.taxes_and_charges = default_tax
                pi.set_missing_values()
                pi.insert()
                pi.submit()
                b.purchase_invoice_ref = pi.name
                posted_refs.append(f"{pi.name} (linked to {po.name})")

        self.save()
        return ", ".join(posted_refs)

    @frappe.whitelist()
    def reverse_buyout_line(self, row_name):
        row = next((b for b in self.buyouts if b.name == row_name), None)
        if not row:
            frappe.throw("Buyout line not found.")

        po_ref = getattr(row, "purchase_order_ref", None)
        pi_ref = row.purchase_invoice_ref

        if not pi_ref and po_ref:
            pi_ref = frappe.db.get_value("Purchase Invoice Item", {"purchase_order": po_ref, "docstatus": 1}, "parent")
        pr_ref = frappe.db.get_value("Purchase Receipt Item", {"purchase_order": po_ref, "docstatus": 1}, "parent") if po_ref else None

        if pi_ref and frappe.db.exists("Purchase Invoice", pi_ref):
            orig_pi = frappe.get_doc("Purchase Invoice", pi_ref)
            dn = frappe.new_doc("Purchase Invoice")
            dn.is_return = 1
            dn.return_against = orig_pi.name
            dn.supplier = orig_pi.supplier
            dn.bill_no = f"RET-{row.supplier_invoice_no or orig_pi.name}"
            dn.bill_date = today()
            dn.posting_date = today()
            for item in orig_pi.items:
                dn.append("items", {
                    "item_code": item.item_code,
                    "description": f"RETURN: [{self.vehicle}] {row.description}",
                    "qty": -1 * abs(flt(item.qty)),
                    "rate": flt(item.rate),
                    "warehouse": item.warehouse
                })
            dn.update_stock = orig_pi.update_stock
            dn.set_missing_values()
            dn.insert(ignore_permissions=True)
            dn.submit()
            ref_created = f"Debit Note {dn.name}"
        elif pr_ref and frappe.db.exists("Purchase Receipt", pr_ref):
            orig_pr = frappe.get_doc("Purchase Receipt", pr_ref)
            pr_ret = frappe.new_doc("Purchase Receipt")
            pr_ret.is_return = 1
            pr_ret.return_against = orig_pr.name
            pr_ret.supplier = orig_pr.supplier
            pr_ret.posting_date = today()
            for item in orig_pr.items:
                pr_ret.append("items", {
                    "item_code": item.item_code,
                    "description": f"RETURN: [{self.vehicle}] {row.description}",
                    "qty": -1 * abs(flt(item.qty)),
                    "rate": flt(item.rate),
                    "warehouse": item.warehouse
                })
            pr_ret.set_missing_values()
            pr_ret.insert(ignore_permissions=True)
            pr_ret.submit()
            ref_created = f"Purchase Return {pr_ret.name}"
        elif po_ref and frappe.db.exists("Purchase Order", po_ref):
            po = frappe.get_doc("Purchase Order", po_ref)
            if po.docstatus == 1:
                po.flags.ignore_permissions = True
                po.cancel()
            ref_created = f"Cancelled PO {po.name}"
        else:
            frappe.throw("No submitted PO, Receipt, or Invoice found to return.")

        self.remove(row)
        self.save()
        return ref_created

    @frappe.whitelist()
    def return_part_line(self, row_name):
        row = next((p for p in self.parts if p.name == row_name), None)
        if not row or not row.is_issued or row.is_returned:
            frappe.throw("Part cannot be returned.")
        se = frappe.new_doc("Stock Entry")
        if getattr(self, "company", None):
            se.company = self.company
        se.stock_entry_type = "Material Receipt"
        se.posting_date = today()
        se.remarks = f"Returned from Job Card {self.name}"
        ret_item = {"item_code": row.item_code, "t_warehouse": row.warehouse, "qty": flt(row.qty), "basic_rate": flt(row.cost_rate)}
        if getattr(row, "serial_or_dot_no", None):
            ret_item["serial_no"] = row.serial_or_dot_no.strip()
            ret_item["use_serial_batch_fields"] = 1
        se.append("items", ret_item)
        se.insert()
        se.submit()
        row.is_returned = 1
        row.stock_entry_ref = f"{row.stock_entry_ref} -> RET: {se.name}"
        if getattr(row, "serial_or_dot_no", None) and self.vehicle and frappe.db.exists("Vehicle Unit", self.vehicle):
            frappe.db.delete("Vehicle Component Warranty", {"parent": self.vehicle, "serial_or_dot_no": row.serial_or_dot_no.strip(), "job_card_ref": self.name})
        self.flags.skip_mr_sync = True
        self.flags.skip_status_lock = True
        self.save()
        return se.name

    @frappe.whitelist()
    def transfer_part_to_job(self, row_name, target_job_card, transfer_qty=None):
        if self.docstatus != 0 or target_job_card == self.name:
            frappe.throw("Invalid transfer.")
        row = next((p for p in self.parts if p.name == row_name), None)
        if not row or not row.is_issued or row.is_returned:
            frappe.throw("Only active issued parts can be transferred.")
        qty_move = flt(transfer_qty) if transfer_qty else flt(row.qty)
        if qty_move <= 0 or qty_move > flt(row.qty):
            frappe.throw(f"Quantity must be between 0 and {row.qty}.")
        target_jc = frappe.get_doc("Workshop Job Card", target_job_card)
        if target_jc.docstatus != 0 or target_jc.status == "Invoiced":
            frappe.throw("Target Job Card is already closed.")
        if qty_move == flt(row.qty):
            row.is_returned = 1
            row.stock_entry_ref = f"{row.stock_entry_ref} -> XFER TO {target_job_card}"
        else:
            row.qty = flt(row.qty) - qty_move
            self.append("parts", {"item_code": row.item_code, "item_name": row.item_name, "warehouse": row.warehouse, "qty": qty_move, "cost_rate": row.cost_rate, "sell_rate": row.sell_rate, "payer": row.payer, "is_issued": 1, "is_returned": 1, "stock_entry_ref": f"{row.stock_entry_ref} -> PARTIAL XFER TO {target_job_card}"})
        target_payer = "Internal Recon" if target_jc.job_type == "Dealership Vehicle Recon" else "Customer"
        target_jc.append("parts", {"item_code": row.item_code, "item_name": row.item_name, "warehouse": row.warehouse, "qty": qty_move, "cost_rate": row.cost_rate, "sell_rate": row.sell_rate, "payer": target_payer, "serial_or_dot_no": getattr(row, "serial_or_dot_no", None), "warranty_months": getattr(row, "warranty_months", 0), "is_issued": 1, "is_returned": 0, "stock_entry_ref": f"XFER FROM {self.name}"})
        if getattr(row, "serial_or_dot_no", None) and self.vehicle and frappe.db.exists("Vehicle Unit", self.vehicle):
            frappe.db.delete("Vehicle Component Warranty", {"parent": self.vehicle, "serial_or_dot_no": row.serial_or_dot_no.strip(), "job_card_ref": self.name})
        self.flags.skip_mr_sync = True
        self.flags.skip_status_lock = True
        target_jc.flags.skip_mr_sync = True
        target_jc.flags.skip_status_lock = True
        self.save()
        target_jc.save()
        return target_jc.name

    def _get_billable_items_for_payer(self, payer_type, invoice_mode="Detailed", custom_description=None):
        raw_items = []
        parts_total = 0.0
        labour_total = 0.0

        for p in self.parts:
            if not p.is_returned and p.payer == payer_type:
                amt = flt(p.qty) * flt(p.sell_rate)
                parts_total += amt
                raw_items.append({
                    "category": "Parts",
                    "item_code": p.item_code,
                    "item_name": p.item_name,
                    "description": p.item_name,
                    "qty": flt(p.qty),
                    "rate": flt(p.sell_rate)
                })

        for l in self.labour:
            if l.payer == payer_type:
                amt = flt(l.hours) * flt(l.hourly_rate)
                labour_total += amt
                raw_items.append({
                    "category": "Labour",
                    "item_code": l.service_item or "LABOUR-STD",
                    "item_name": l.description,
                    "description": l.description,
                    "qty": flt(l.hours),
                    "rate": flt(l.hourly_rate)
                })

        for b in self.buyouts:
            if b.payer == payer_type:
                amt = flt(b.sell_price)
                parts_total += amt
                real_item = self._get_or_create_buyout_item(b)
                raw_items.append({
                    "category": "Parts",
                    "item_code": real_item,
                    "item_name": b.description,
                    "description": b.description,
                    "qty": 1,
                    "rate": amt
                })

        subtotal = parts_total + labour_total
        sundries_amt = (subtotal * (flt(self.sundries_percent) / 100.0)) if (raw_items and flt(self.sundries_percent) > 0) else 0.0
        if sundries_amt > 0:
            labour_total += sundries_amt
            raw_items.append({
                "category": "Labour",
                "item_code": "SUNDRIES-LEVY",
                "item_name": f"Workshop Consumables & Sundries ({flt(self.sundries_percent)}%)",
                "description": f"Workshop Consumables & Sundries ({flt(self.sundries_percent)}%)",
                "qty": 1,
                "rate": sundries_amt
            })

        if not raw_items:
            return []

        # MODE 1: Detailed (every line item as-is)
        if invoice_mode == "Detailed":
            return [dict({k: v for k, v in r.items() if k != "category"}, custom_section=r["category"]) for r in raw_items]

        # MODE 2: Consolidated (Grouped by Parts section then Labour section)
        if invoice_mode == "Consolidated":
            grouped = {}
            for r in raw_items:
                key = (r["category"], r["item_code"], flt(r["rate"]))
                if key not in grouped:
                    grouped[key] = {
                        "custom_section": r["category"],
                        "item_code": r["item_code"],
                        "item_name": r["item_name"],
                        "description": r["description"],
                        "qty": 0.0,
                        "rate": flt(r["rate"])
                    }
                grouped[key]["qty"] += flt(r["qty"])
            parts_rows = [v for (cat, _, _), v in grouped.items() if cat == "Parts"]
            labour_rows = [v for (cat, _, _), v in grouped.items() if cat == "Labour"]
            return parts_rows + labour_rows

        # MODE 3: Single Line Summary (1 line with custom description)
        desc = (custom_description or "").strip() or f"Service & Repairs — Vehicle {self.vehicle} (Job Card {self.name})"
        return [{
            "item_code": "LABOUR-STD",
            "item_name": desc[:140],
            "description": desc,
            "qty": 1,
            "rate": parts_total + labour_total
        }]

    @frappe.whitelist()
    def create_quotation(self, payer_type="Customer"):
        if self.quotation_ref and frappe.db.exists("Quotation", self.quotation_ref):
            if frappe.db.get_value("Quotation", self.quotation_ref, "docstatus") < 2:
                frappe.throw(f"Quotation <b>{self.quotation_ref}</b> has already been created for this Job Card.")
        bill_to = self.insurance_company if payer_type == "Insurance" else self.customer
        if not bill_to:
            frappe.throw(f"Please select a {payer_type} on the Job Card first.")
        items = self._get_billable_items_for_payer(payer_type, invoice_mode="Detailed")
        if not items:
            frappe.throw(f"No billable lines found for payer '{payer_type}'.")
        qtn = frappe.new_doc("Quotation")
        qtn.quotation_to = "Customer"
        qtn.party_name = bill_to
        qtn.transaction_date = today()
        qtn.custom_job_card = self.name
        qtn.custom_vehicle = self.vehicle
        for row in items:
            qtn.append("items", row)
        default_tax = frappe.db.get_value("Sales Taxes and Charges Template", {"is_default": 1}, "name")
        if default_tax:
            qtn.taxes_and_charges = default_tax
        qtn.set_missing_values()
        qtn.insert()
        qtn.submit()
        self.quotation_ref = qtn.name
        self.save()
        return qtn.name

    @frappe.whitelist()
    def create_sales_order(self, payer_type="Customer", customer_po_no=None):
        bill_to = self.insurance_company if payer_type == "Insurance" else self.customer
        if self.sales_order_ref and frappe.db.exists("Sales Order", self.sales_order_ref):
            if frappe.db.get_value("Sales Order", self.sales_order_ref, "docstatus") < 2:
                frappe.throw(f"Sales Order <b>{self.sales_order_ref}</b> has already been created for this Job Card.")
        existing_so = frappe.db.get_value("Sales Order", {"custom_job_card": self.name, "customer": bill_to, "docstatus": ["<", 2]}, "name")
        if existing_so:
            self.db_set("sales_order_ref", existing_so)
            frappe.throw(f"Sales Order <b>{existing_so}</b> has already been created for this Job Card.")
        if not bill_to:
            frappe.throw(f"Please select a {payer_type} on the Job Card first.")
        items = self._get_billable_items_for_payer(payer_type, invoice_mode="Detailed")
        if not items:
            frappe.throw(f"No billable lines found for payer '{payer_type}'.")
        so = frappe.new_doc("Sales Order")
        if getattr(self, "company", None):
            so.company = self.company
        so.customer = bill_to
        so.transaction_date = today()
        so.delivery_date = today()
        so.custom_job_card = self.name
        so.custom_vehicle = self.vehicle
        if customer_po_no:
            so.po_no = customer_po_no
            so.po_date = today()
        for row in items:
            row_copy = dict(row)
            row_copy["delivery_date"] = today()
            if self.quotation_ref:
                row_copy["prevdoc_docname"] = self.quotation_ref
            so.append("items", row_copy)
        default_tax = frappe.db.get_value("Sales Taxes and Charges Template", {"is_default": 1}, "name")
        if default_tax:
            so.taxes_and_charges = default_tax
        so.set_missing_values()
        so.insert()
        so.submit()
        self.sales_order_ref = so.name
        if self.status == "Check-In":
            self.status = "In Progress"
        self.save()
        return so.name

    @frappe.whitelist()
    def create_proforma_invoice(self, payer_type="Customer"):
        if not self.sales_order_ref and hasattr(self, "create_sales_order"):
            self.create_sales_order(payer_type=payer_type)
            self.reload()
        bill_to = self.insurance_company if payer_type == "Insurance" else self.customer
        existing_ref = self.customer_invoice_ref if payer_type == "Customer" else self.insurer_invoice_ref
        if existing_ref and frappe.db.exists("Sales Invoice", existing_ref):
            if frappe.db.get_value("Sales Invoice", existing_ref, "docstatus") < 2:
                frappe.throw(f"Proforma / Tax Invoice <b>{existing_ref}</b> has already been created for {payer_type}.")
        existing_si = frappe.db.get_value("Sales Invoice", {"custom_job_card": self.name, "customer": bill_to, "docstatus": ["<", 2]}, "name")
        if existing_si:
            field_to_set = "customer_invoice_ref" if payer_type == "Customer" else "insurer_invoice_ref"
            self.db_set(field_to_set, existing_si)
            frappe.throw(f"Proforma / Tax Invoice <b>{existing_si}</b> has already been created for {payer_type}.")
        if not bill_to:
            frappe.throw(f"Please select a {payer_type} on the Job Card first.")
        items = self._get_billable_items_for_payer(payer_type, invoice_mode="Detailed")
        if not items:
            frappe.throw(f"No billable lines found for payer '{payer_type}'.")
        frappe.flags.current_job_card = self.name
        si = frappe.new_doc("Sales Invoice")
        if getattr(self, "company", None):
            si.company = self.company
        if frappe.db.has_column("Sales Invoice", "custom_job_card"):
            si.custom_job_card = self.name
        si.customer = bill_to
        si.posting_date = today()
        si.custom_job_card = self.name
        si.custom_vehicle = self.vehicle
        si.remarks = f"PROFORMA INVOICE | Job Card: {self.name} | Reg: {self.vehicle} | Payer: {payer_type}"
        for row in items:
            row_copy = dict(row)
            if self.sales_order_ref:
                row_copy["sales_order"] = self.sales_order_ref
            si.append("items", row_copy)
        default_tax = frappe.db.get_value("Sales Taxes and Charges Template", {"is_default": 1}, "name")
        if default_tax:
            si.taxes_and_charges = default_tax
        si.set_missing_values()
        si.insert()
        if payer_type == "Customer":
            self.customer_invoice_ref = si.name
        elif payer_type == "Insurance":
            self.insurer_invoice_ref = si.name
        self.save()
        return si.name

    @frappe.whitelist()
    def close_and_settle(self, invoice_mode="Detailed", custom_description=None):
        if not self.is_new():
            self.reload()
        if any(not p.is_issued and not p.is_returned for p in self.parts):
            self.issue_parts()

        if any(not getattr(b, "purchase_order_ref", None) and not b.purchase_invoice_ref for b in self.buyouts):
            self.post_buyouts()

        if self.job_type == "Dealership Vehicle Recon":
            veh = frappe.get_doc("Vehicle Unit", self.vehicle)
            if not veh.item_code or not veh.serial_no:
                frappe.throw("Vehicle must be linked to a Stock Item and Serial No.")
            recon_cost = (
                sum(flt(p.qty) * flt(p.cost_rate) for p in self.parts if not p.is_returned)
                + sum(flt(l.amount) for l in self.labour)
                + sum(flt(b.cost_price) for b in self.buyouts)
            )
            frappe.db.set_value("Vehicle Unit", self.vehicle, "ownership_type", "Dealership Stock")
            self.status = "Invoiced"
            self.save()
            self.submit()
            frappe.msgprint(f"Recon completed. Total R {recon_cost:,.2f} recorded against {self.vehicle}.")
            return f"Recon Settled (R {recon_cost:,.2f})"

        if not self.customer and not self.insurance_company:
            frappe.throw("Please select a Customer or Insurance Company on the Job Card before settling.")
        if not self.sales_order_ref and hasattr(self, "create_sales_order"):
            default_payer = "Customer" if self.customer else "Insurance"
            self.create_sales_order(payer_type=default_payer)
            self.reload()

        payers = {}
        if self.customer:
            payers["Customer"] = self.customer
        if self.insurance_company:
            payers["Insurance"] = self.insurance_company

        created = []
        default_tax = frappe.db.get_value("Sales Taxes and Charges Template", {"is_default": 1}, "name")
        frappe.flags.in_job_card_settle = True
        frappe.flags.current_job_card = self.name

        for payer_type, bill_to in payers.items():
            existing_ref = self.customer_invoice_ref if payer_type == "Customer" else self.insurer_invoice_ref
            if existing_ref and frappe.db.exists("Sales Invoice", existing_ref):
                existing_si = frappe.get_doc("Sales Invoice", existing_ref)
                if existing_si.docstatus == 0:
                    existing_si.remarks = f"Job Card: {self.name} | Reg: {self.vehicle} | Payer: {payer_type} | Format: {invoice_mode}"
                    existing_si.save()
                    existing_si.submit()
                    created.append(existing_si.name)
                    continue
                elif existing_si.docstatus == 1:
                    created.append(existing_si.name)
                    continue

            items = self._get_billable_items_for_payer(payer_type, invoice_mode=invoice_mode, custom_description=custom_description)
            if not items:
                continue

            frappe.flags.current_job_card = self.name
        si = frappe.new_doc("Sales Invoice")
        if getattr(self, "company", None):
            si.company = self.company
        if frappe.db.has_column("Sales Invoice", "custom_job_card"):
            si.custom_job_card = self.name
            si.customer = bill_to
            si.posting_date = today()
            si.custom_job_card = self.name
            si.custom_vehicle = self.vehicle
            si.remarks = f"Job Card: {self.name} | Reg: {self.vehicle} | Payer: {payer_type} | Format: {invoice_mode}"
            for row in items:
                row_copy = dict(row)
                if self.sales_order_ref and invoice_mode == "Detailed":
                    row_copy["sales_order"] = self.sales_order_ref
                si.append("items", row_copy)

            if default_tax:
                si.taxes_and_charges = default_tax
            si.set_missing_values()
            si.insert()
            si.submit()
            created.append(si.name)

            if payer_type == "Customer":
                self.customer_invoice_ref = si.name
            elif payer_type == "Insurance":
                self.insurer_invoice_ref = si.name

        if not created:
            frappe.throw("No billable items found matching the selected Customer/Insurance payer.")

        if self.odometer_out:
            frappe.db.set_value("Vehicle Unit", self.vehicle, "current_odometer", self.odometer_out)

        frappe.flags.in_job_card_settle = False
        self.flags.ignore_version = True
        self.flags.skip_mr_sync = True
        self.flags.skip_status_lock = True
        frappe.db.set_value("Workshop Job Card", self.name, "modified", self.modified, update_modified=False)
        self.status = "Invoiced"
        self.save()
        self.submit()
        frappe.msgprint(f"Tax Invoice(s) ({invoice_mode}) created and submitted: <b>{', '.join(created)}</b>", title="Job Card Settled", indicator="green")
        return ", ".join(created)

@frappe.whitelist()
def get_part_defaults(item_code, company=None):
    item = frappe.db.get_value("Item", item_code, ["item_name", "standard_rate", "valuation_rate", "is_stock_item", "custom_bin_location"], as_dict=True)
    if not item:
        return {}
    filters = {"parent": item_code}
    if company:
        filters["company"] = company
    default_wh = frappe.db.get_value("Item Default", filters, "default_warehouse") or "Stores - A"
    bin_vals = frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": default_wh}, ["actual_qty", "valuation_rate"], as_dict=True) if item.is_stock_item and default_wh else {}
    avail = flt((bin_vals or {}).get("actual_qty"))
    real_cost = flt((bin_vals or {}).get("valuation_rate")) or flt(item.valuation_rate) or flt(frappe.db.get_value("Item", item_code, "last_purchase_rate"))
    return {"item_name": item.item_name, "standard_rate": flt(item.standard_rate), "valuation_rate": real_cost, "is_stock_item": item.is_stock_item, "default_warehouse": default_wh, "available_qty": avail, "bin_location": item.custom_bin_location or ""}

    @frappe.whitelist()
    def return_buyout_to_store(self, row_name, warehouse="Stores - A"):
        """Books an unwanted buyout item back into Stores - A as shelf stock and removes it from the Job Card."""
        if self.docstatus != 0:
            frappe.throw("Cannot modify buyouts on a submitted or cancelled Job Card.")

        row = next((b for b in self.buyouts if b.name == row_name), None)
        if not row:
            frappe.throw("Buyout row not found.")

        real_item = self._get_or_create_buyout_item(row)
        if not frappe.db.get_value("Item", real_item, "is_stock_item"):
            frappe.throw(f"Item <b>{real_item}</b> is a non-stock service item and cannot be returned to store stock.")

        se = frappe.new_doc("Stock Entry")
        if getattr(self, "company", None):
            se.company = self.company
        se.stock_entry_type = "Material Receipt"
        se.posting_date = today()
        se.remarks = f"Unwanted Buyout Returned to Store from Job Card {self.name} ({self.vehicle})"
        se.append("items", {
            "item_code": real_item,
            "t_warehouse": warehouse,
            "qty": 1,
            "basic_rate": flt(row.cost_price)
        })
        se.insert(ignore_permissions=True)
        se.submit()

        self.remove(row)
        self.save()
        return se.name

    @frappe.whitelist()
    def transfer_buyout_to_job(self, row_name, target_job_card):
        """Moves a buyout line (and its PO/Invoice audit refs) from this Job Card to another open Job Card."""
        if self.docstatus != 0:
            frappe.throw("Cannot transfer buyouts from a submitted or cancelled Job Card.")
        if target_job_card == self.name:
            frappe.throw("Target Job Card cannot be the same as the current Job Card.")

        row = next((b for b in self.buyouts if b.name == row_name), None)
        if not row:
            frappe.throw("Buyout row not found.")

        target_jc = frappe.get_doc("Workshop Job Card", target_job_card)
        if target_jc.docstatus != 0 or target_jc.status == "Invoiced":
            frappe.throw(f"Target Job Card {target_job_card} is already closed or invoiced.")

        target_payer = "Internal Recon" if target_jc.job_type == "Dealership Vehicle Recon" else "Customer"
        target_jc.append("buyouts", {
            "item_code": getattr(row, "item_code", None),
            "supplier": row.supplier,
            "supplier_invoice_no": row.supplier_invoice_no,
            "description": f"[XFER from {self.name}] {row.description}",
            "cost_price": row.cost_price,
            "markup_percent": row.markup_percent,
            "sell_price": row.sell_price,
            "payer": target_payer,
            "purchase_order_ref": getattr(row, "purchase_order_ref", None),
            "purchase_invoice_ref": row.purchase_invoice_ref
        })

        # Update PO Job Card link if a PO was attached
        po_ref = getattr(row, "purchase_order_ref", None)
        if po_ref and frappe.db.exists("Purchase Order", po_ref):
            frappe.db.set_value("Purchase Order", po_ref, "custom_job_card", target_job_card)

        self.remove(row)
        self.save()
        target_jc.save()
        return target_jc.name

@frappe.whitelist()
def scan_part_barcode(barcode_value, company=None):
    clean_code = (barcode_value or "").strip()
    if clean_code and frappe.db.exists("Serial No", clean_code):
        sn = frappe.db.get_value("Serial No", clean_code, ["name", "item_code", "warehouse", "status"], as_dict=True)
        if sn and sn.item_code:
            item_doc = frappe.get_doc("Item", sn.item_code)
            wh = sn.warehouse or frappe.db.get_single_value("Workshop Settings", "default_parts_warehouse") or "Stores - A"
            avail = flt(frappe.db.get_value("Bin", {"item_code": sn.item_code, "warehouse": wh}, "actual_qty"))
            std_rate = flt(frappe.db.get_value("Item Price", {"item_code": sn.item_code, "selling": 1}, "price_list_rate")) or flt(item_doc.standard_rate)
            return {
                "item_code": item_doc.name,
                "item_name": item_doc.item_name,
                "serial_no": sn.name,
                "has_serial_no": 1,
                "warranty_months": max(1, round(cint(item_doc.warranty_period) / 30)) if cint(item_doc.warranty_period) > 0 else 12,
                "bin_location": getattr(item_doc, "custom_bin_location", "") or "",
                "default_warehouse": wh,
                "valuation_rate": flt(item_doc.valuation_rate),
                "standard_rate": std_rate,
                "is_stock_item": cint(item_doc.is_stock_item),
                "available_qty": avail,
            }
    """Resolves a scanned barcode (via Item Barcode table or direct Item Code) and returns part defaults."""
    code = (barcode_value or "").strip()
    if not code:
        return {}

    item_code = frappe.db.get_value("Item Barcode", {"barcode": code}, "parent")
    if not item_code and frappe.db.exists("Item", code):
        item_code = code

    if not item_code:
        return {"error": f"No item found matching barcode or code '{code}'."}

    res = get_part_defaults(item_code, company=company)
    res["item_code"] = item_code
    return res

@frappe.whitelist()
def get_vehicle_service_history(vehicle, current_job_card=None):
    """Fetches past Job Cards, last odometer, and recent parts/labour history for a Vehicle Unit."""
    if not vehicle or not frappe.db.exists("Vehicle Unit", vehicle):
        return {}

    veh = frappe.db.get_value(
        "Vehicle Unit",
        vehicle,
        ["registration_number", "make", "model", "year", "current_odometer", "natis_status", "ownership_type"],
        as_dict=True
    )

    filters = {"vehicle": vehicle, "docstatus": ["<", 2]}
    if current_job_card:
        filters["name"] = ["!=", current_job_card]

    past_jobs = frappe.db.get_all(
        "Workshop Job Card",
        filters=filters,
        fields=["name", "creation", "job_type", "status", "odometer_in", "odometer_out", "grand_total", "docstatus"],
        order_by="creation desc",
        limit=10
    )

    # Fetch summary of key parts/work done across those past jobs
    for job in past_jobs:
        parts = frappe.db.get_all(
            "Job Card Part",
            filters={"parent": job.name, "is_returned": 0},
            fields=["item_name", "qty"]
        )
        labour = frappe.db.get_all(
            "Job Card Labour",
            filters={"parent": job.name},
            fields=["description"]
        )
        job["summary"] = ", ".join(
            [f"{int(p.qty) if p.qty.is_integer() else p.qty}x {p.item_name}" for p in parts[:3]]
            + [l.description for l in labour[:2]]
        ) or "General Inspection / No lines recorded"

    return {
        "vehicle": veh,
        "total_visits": len(past_jobs),
        "total_spend": sum(flt(j.grand_total) for j in past_jobs),
        "past_jobs": past_jobs
    }

@frappe.whitelist()
def make_job_card_from_quotation(quotation_name, vehicle=None):
    """Converts an approved Quotation into a pre-populated Workshop Job Card."""
    qtn = frappe.get_doc("Quotation", quotation_name)
    if not vehicle:
        vehicle = getattr(qtn, "custom_vehicle_unit", None) or getattr(qtn, "custom_vehicle", None)
    if not vehicle:
        vin = (getattr(qtn, "custom_vin_number", None) or "").strip().upper()
        reg = (getattr(qtn, "custom_registration_number", None) or "").strip().upper()
        if vin:
            vehicle = (vin if frappe.db.exists("Vehicle Unit", vin) else None) or frappe.db.get_value("Vehicle Unit", {"vin_number": vin}, "name")
        if not vehicle and reg:
            vehicle = frappe.db.get_value("Vehicle Unit", {"registration_number": reg}, "name")
        if not vehicle and (vin or reg):
            vdoc = frappe.new_doc("Vehicle Unit")
            vdoc.vin_number = vin or reg
            if reg:
                vdoc.registration_number = reg
            parts = (getattr(qtn, "custom_vehicle_model", None) or "").strip().split(" ", 1)
            vdoc.make = parts[0] if parts and parts[0] else "Unknown"
            vdoc.model = parts[1] if len(parts) > 1 else (parts[0] if parts and parts[0] else "Unknown")
            vdoc.insert(ignore_permissions=True)
            vehicle = vdoc.name
    if qtn.docstatus != 1:
        frappe.throw("Please submit the Quotation before converting it to a Workshop Job Card.")

    veh_id = vehicle or getattr(qtn, "custom_vehicle", None)
    if not veh_id:
        frappe.throw("Please select a Vehicle Unit before creating the Job Card.")

    jc = frappe.new_doc("Workshop Job Card")
    jc.job_type = "Customer Service / Repair"
    jc.status = "Check-In"
    jc.vehicle = veh_id
    jc.customer = qtn.party_name if qtn.quotation_to == "Customer" else None
    if getattr(qtn, "company", None) and frappe.db.has_column("Workshop Job Card", "company"):
        jc.company = qtn.company
    jc.quotation_ref = qtn.name
    if getattr(qtn, "custom_incoming_inspection", None):
        jc.incoming_inspection_ref = qtn.custom_incoming_inspection
    if getattr(qtn, "custom_odometer_in", None) and not jc.odometer_in:
        jc.odometer_in = qtn.custom_odometer_in
    if frappe.db.has_column("Workshop Job Card", "customer_complaint"):
        notes = []
        if getattr(qtn, "custom_inspection_details", None):
            notes.append("Inspection Details: " + frappe.utils.strip_html(qtn.custom_inspection_details).strip())
        if getattr(qtn, "custom_work_to_be_done", None):
            notes.append("Work To Be Done: " + frappe.utils.strip_html(qtn.custom_work_to_be_done).strip())
        if notes:
            jc.customer_complaint = "\n\n".join(notes)

    for item in qtn.items:
        # Skip sundries levy row since Workshop Job Card calculates sundries_percent automatically
        if item.item_code == "SUNDRIES-LEVY":
            continue

        is_stock = frappe.db.get_value("Item", item.item_code, "is_stock_item")
        if is_stock:
            defaults = get_part_defaults(item.item_code)
            jc.append("parts", {
                "item_code": item.item_code,
                "item_name": item.item_name,
                "warehouse": defaults.get("default_warehouse") or "Stores - A",
                "qty": flt(item.qty),
                "cost_rate": flt(defaults.get("valuation_rate")),
                "sell_rate": flt(item.rate),
                "payer": "Customer"
            })
        else:
            jc.append("labour", {
                "service_item": item.item_code,
                "description": item.description or item.item_name,
                "hours": flt(item.qty),
                "hourly_rate": flt(item.rate),
                "payer": "Customer"
            })

    jc.insert()
    frappe.db.set_value("Quotation", qtn.name, "custom_job_card", jc.name)
    return jc.name

@frappe.whitelist()
def can_view_job_margin():
    """Returns True only if the active user has permlevel 1 read access on Workshop Job Card."""
    if frappe.session.user == "Administrator":
        return True
    allowed_roles = {"System Manager", "Workshop Manager", "Accounts Manager"}
    user_roles = set(frappe.get_roles(frappe.session.user))
    return bool(allowed_roles.intersection(user_roles))

@frappe.whitelist()
def get_digital_pick_list(job_card_name):
    """Returns grouped unissued parts with Bin locations, barcodes, live stock, and available Serial Nos for serialized items."""
    jc = frappe.get_doc("Workshop Job Card", job_card_name)
    grouped = {}
    order = []

    for p in jc.parts:
        if p.is_issued or p.is_returned or not p.item_code:
            continue
        wh = p.warehouse or "Stores - A"
        key = (p.item_code, wh)
        if key not in grouped:
            item_meta = frappe.db.get_value("Item", p.item_code, ["custom_bin_location", "has_serial_no"], as_dict=True) or {}
            bin_loc = p.bin_location or item_meta.get("custom_bin_location") or "Unassigned"
            has_serial = cint(item_meta.get("has_serial_no"))
            avail = flt(frappe.db.get_value("Bin", {"item_code": p.item_code, "warehouse": wh}, "actual_qty"))
            barcodes = frappe.db.get_all("Item Barcode", filters={"parent": p.item_code}, pluck="barcode")
            avail_serials = []
            if has_serial:
                avail_serials = frappe.get_all(
                    "Serial No",
                    filters={"item_code": p.item_code, "warehouse": wh, "status": "Active"},
                    pluck="name",
                    order_by="name asc"
                )
            grouped[key] = {
                "item_code": p.item_code,
                "item_name": p.item_name,
                "warehouse": wh,
                "bin_location": bin_loc,
                "qty_needed": 0.0,
                "available_qty": avail,
                "has_serial_no": has_serial,
                "available_serials": avail_serials,
                "preselected_serials": [],
                "barcodes": barcodes,
                "row_names": []
            }
            order.append(key)
        grouped[key]["qty_needed"] += flt(p.qty)
        grouped[key]["row_names"].append(p.name)
        if getattr(p, "serial_or_dot_no", None):
            grouped[key]["preselected_serials"].append(p.serial_or_dot_no.strip())

    return [grouped[k] for k in order]

@frappe.whitelist()
def issue_picked_items(job_card_name, selected_row_names, serial_map=None):
    """Issues picked part rows and assigns chosen Serial Nos for serialized items."""
    if isinstance(selected_row_names, str):
        selected_row_names = frappe.parse_json(selected_row_names)
    if isinstance(serial_map, str):
        serial_map = frappe.parse_json(serial_map)
    serial_map = serial_map or {}

    jc = frappe.get_doc("Workshop Job Card", job_card_name)
    if jc.docstatus != 0:
        frappe.throw("Cannot issue parts on a submitted or cancelled Job Card.")

    target_set = set(selected_row_names or [])
    to_issue = [p for p in jc.parts if p.name in target_set and not p.is_issued and not p.is_returned]
    if not to_issue:
        frappe.throw("No valid unissued rows selected to issue.")

    # Assign selected serials onto each Job Card Part row before creating Stock Entry
    for p in to_issue:
        has_serial = cint(frappe.db.get_value("Item", p.item_code, "has_serial_no"))
        if has_serial:
            chosen = (serial_map.get(p.name) or getattr(p, "serial_or_dot_no", None) or "").strip()
            if not chosen:
                frappe.throw(f"Please select a <b>Serial No</b> for serialized item <b>{p.item_code} ({p.item_name})</b> before issuing.")
            p.serial_or_dot_no = chosen

    se = frappe.new_doc("Stock Entry")
    se.stock_entry_type = "Material Issue"
    if getattr(jc, "company", None):
        se.company = jc.company
    if frappe.db.has_column("Stock Entry", "custom_job_card"):
        se.custom_job_card = jc.name
    se.posting_date = today()
    se.remarks = f"Picked & Issued for Job Card {jc.name} | Vehicle {jc.vehicle}"

    for p in to_issue:
        sn_val = (getattr(p, "serial_or_dot_no", None) or "").strip()
        row = {
            "item_code": p.item_code,
            "s_warehouse": p.warehouse or "Stores - A",
            "qty": p.qty,
        }
        if sn_val:
            row["serial_no"] = sn_val
            row["use_serial_batch_fields"] = 1
        if frappe.db.has_column("Stock Entry Detail", "custom_job_card"):
            row["custom_job_card"] = jc.name
        se.append("items", row)

    se.insert()
    se.submit()

    for p in to_issue:
        p.is_issued = 1
        p.stock_entry_ref = se.name

    if jc.status in ("Check-In", "Waiting Parts"):
        jc.status = "In Progress"

    jc.flags.skip_mr_sync = True
    jc.flags.skip_status_lock = True
    frappe.flags.skip_jc_status_lock = True
    try:
        jc.save()
    finally:
        frappe.flags.skip_jc_status_lock = False

    return se.name

@frappe.whitelist()
def apply_service_package(job_card_name, package_name, payer="Customer"):
    """Loads bundled parts & labour once per package, merging quantities into existing unissued rows."""
    jc = frappe.get_doc("Workshop Job Card", job_card_name)
    if jc.docstatus != 0:
        frappe.throw("Cannot load a Service Package onto a submitted or cancelled Job Card.")

    pkg = frappe.get_doc("Workshop Service Package", package_name)
    marker = f"[SERVICE_PKG:{package_name}]"

    # Check if the package parts & labour are currently active on the Job Card (allows reload if rows were deleted)
    active_part_codes = {(r.item_code or "").strip().lower() for r in jc.parts if not r.is_returned}
    active_lab_descs = {(r.description or "").strip().lower() for r in jc.labour}

    pkg_parts = {(r.item_code or "").strip().lower() for r in pkg.parts if r.item_code}
    pkg_labs = {(r.description or "").strip().lower() for r in pkg.labour if r.description}

    parts_present = (not pkg_parts) or pkg_parts.issubset(active_part_codes)
    labs_present = (not pkg_labs) or pkg_labs.issubset(active_lab_descs)

    if (pkg_parts or pkg_labs) and parts_present and labs_present:
        frappe.throw(f"Service Package <b>{package_name}</b> is already active on this Job Card.")
    default_payer = "Internal Recon" if jc.job_type == "Dealership Vehicle Recon" else (payer or "Customer")

    parts_merged, parts_added = 0, 0
    for p in pkg.parts:
        defaults = get_part_defaults(p.item_code)
        sell_rate = flt(p.sell_rate) if flt(p.sell_rate) > 0 else (flt(defaults.get("standard_rate")) or flt(defaults.get("valuation_rate")))
        wh = defaults.get("default_warehouse") or "Stores - A"

        existing_part = next(
            (
                row for row in jc.parts
                if (row.item_code or "").strip().lower() == (p.item_code or "").strip().lower()
                and not row.is_issued
                and not row.is_returned
                and row.payer == default_payer
            ),
            None
        )
        if existing_part:
            existing_part.qty = flt(existing_part.qty) + flt(p.qty)
            parts_merged += 1
        else:
            jc.append("parts", {
                "item_code": p.item_code,
                "item_name": defaults.get("item_name") or p.item_name,
                "bin_location": defaults.get("bin_location") or "",
                "warehouse": wh,
                "qty": flt(p.qty),
                "cost_rate": flt(defaults.get("valuation_rate")),
                "sell_rate": sell_rate,
                "payer": default_payer
            })
            parts_added += 1

    labour_merged, labour_added = 0, 0
    for l in pkg.labour:
        srv_item = l.service_item or "LABOUR-STD"
        desc_clean = (l.description or "").strip()
        existing_lab = next(
            (
                row for row in jc.labour
                if (row.service_item or "LABOUR-STD") == srv_item
                and (row.description or "").strip().lower() == desc_clean.lower()
                and row.payer == default_payer
            ),
            None
        )
        if existing_lab:
            existing_lab.hours = flt(existing_lab.hours) + flt(l.hours)
            labour_merged += 1
        else:
            jc.append("labour", {
                "service_item": srv_item,
                "description": desc_clean,
                "hours": flt(l.hours),
                "hourly_rate": flt(l.hourly_rate),
                "payer": default_payer
            })
            labour_added += 1

    jc.save()
    jc.add_comment("Comment", text=f"Loaded Service Package <b>{package_name}</b> {marker}")
    return {
        "parts_added": parts_added + parts_merged,
        "labour_added": labour_added + labour_merged,
        "grand_total": flt(jc.grand_total)
    }

@frappe.whitelist()
def start_job_timer(job_card_name):
    """Starts or resumes a timer only after all parts are issued and only if not already Completed/Locked."""
    jc = frappe.get_doc("Workshop Job Card", job_card_name)
    if jc.docstatus != 0:
        frappe.throw("Cannot clock time onto a closed Job Card.")

    if hasattr(jc, "is_job_authorized") and not jc.is_job_authorized():
        frappe.throw("Cannot start timer: Workshop Settings requires <b>Advance / Deposit Paid</b> or <b>Internal / Account Approval Received</b> first.")

    # 1. Block starting timer if any parts are still unissued
    unissued = [f"{p.item_code} ({flt(p.qty)})" for p in jc.parts if not p.is_issued and not p.is_returned]
    if unissued:
        frappe.throw(
            f"Cannot start timer while parts are still unissued: <b>{', '.join(unissued)}</b>. "
            f"Please issue all parts to the job first."
        )

    # 2. Block if job time was already Stopped & Completed (unless approved/reopened)
    if any(t.log_status == "Completed" for t in jc.time_logs):
        frappe.throw("Job time has already been completed and logged. Workshop Manager approval is required to re-open the timer.")

    # 3. Prevent duplicate running timer
    running = next((t for t in jc.time_logs if t.log_status == "Running"), None)
    if running:
        return {"status": "already_running", "start_time": str(running.start_time)}

    now_dt = frappe.utils.now_datetime()
    is_resume = any(t.log_status == "Paused" for t in jc.time_logs)
    jc.append("time_logs", {
        "technician_user": frappe.session.user,
        "start_time": now_dt,
        "log_status": "Running",
        "notes": "Resumed work" if is_resume else "Started job"
    })

    if jc.status in ("Check-In", "Waiting Parts"):
        jc.status = "In Progress"

    jc.flags.skip_mr_sync = True
    jc.save()
    return {"status": "resumed" if is_resume else "started", "start_time": str(now_dt)}

@frappe.whitelist()
def stop_job_timer(job_card_name, action="Completed", notes=None, set_waiting_parts=0):
    """Allows Pause anytime while Running, and allows Stop & Complete only when Job Status is Quality Control or Ready."""
    jc = frappe.get_doc("Workshop Job Card", job_card_name)
    if jc.docstatus != 0:
        frappe.throw("Cannot modify time logs on a closed Job Card.")

    if action == "Completed" and jc.status == "In Progress":
        jc.status = "Quality Control"

    now_dt = frappe.utils.now_datetime()
    for t in list(jc.time_logs):
        if not t.technician_user and not t.start_time and not t.end_time:
            jc.time_logs.remove(t)
        else:
            if not t.technician_user:
                t.technician_user = frappe.session.user
            if not t.start_time:
                t.start_time = now_dt
    target_row = next((t for t in jc.time_logs if t.log_status == "Running"), None)

    if action == "Paused":
        if not target_row:
            frappe.throw("No running timer found to pause.")
        start_dt = frappe.utils.get_datetime(target_row.start_time)
        target_row.end_time = now_dt
        target_row.duration_hours = round(max((now_dt - start_dt).total_seconds(), 0) / 3600.0, 2)
        target_row.log_status = "Paused"
        if notes:
            target_row.notes = notes
    else:
        # Stop & Complete (either directly from Running or from a Paused state once QC/Ready)
        if target_row:
            start_dt = frappe.utils.get_datetime(target_row.start_time)
            target_row.end_time = now_dt
            target_row.duration_hours = round(max((now_dt - start_dt).total_seconds(), 0) / 3600.0, 2)
            target_row.log_status = "Completed"
            if notes:
                target_row.notes = notes
        else:
            paused_rows = [t for t in jc.time_logs if t.log_status == "Paused"]
            if not paused_rows:
                frappe.throw("No active or paused timer session found to complete.")
            for pr in paused_rows:
                pr.log_status = "Completed"
            if notes:
                paused_rows[-1].notes = f"{paused_rows[-1].notes or ''} | {notes}".strip(" | ")

    jc.total_clocked_hours = round(sum(flt(t.duration_hours) for t in jc.time_logs), 2)

    if action == "Paused" and int(set_waiting_parts or 0) == 1:
        jc.status = "Waiting Parts"

    jc.flags.skip_mr_sync = True
    jc.flags.skip_mr_sync = True
    jc.flags.skip_status_lock = True
    frappe.flags.skip_jc_status_lock = True
    try:
        jc.save()
    finally:
        frappe.flags.skip_jc_status_lock = False
    return {
        "status": "Paused" if action == "Paused" else "Completed",
        "session_hours": target_row.duration_hours if target_row else 0,
        "total_clocked_hours": jc.total_clocked_hours
    }

@frappe.whitelist()
def approve_reopen_timer(job_card_name, reason=None):
    """Manager-only approval to unlock a Completed timer for additional rework/diagnostics."""
    if frappe.session.user != "Administrator":
        allowed = {"System Manager", "Workshop Manager"}
        if not allowed.intersection(set(frappe.get_roles(frappe.session.user))):
            frappe.throw("Only a Workshop Manager or System Manager can approve re-opening a completed timer.")

    jc = frappe.get_doc("Workshop Job Card", job_card_name)
    for t in jc.time_logs:
        if t.log_status == "Completed":
            t.log_status = "Paused"

    jc.flags.skip_mr_sync = True
    jc.save()
    jc.add_comment("Comment", text=f"<b>Timer Re-Open Approved</b> by {frappe.session.user}" + (f": {reason}" if reason else ""))
    return {"status": "reopened"}
