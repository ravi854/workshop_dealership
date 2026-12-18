import frappe
from frappe.model.document import Document
from frappe.utils import flt, today

class VehicleDealJacket(Document):
    def validate(self):
        if self.vehicle_unit and frappe.db.exists("Vehicle Unit", self.vehicle_unit):
            veh = frappe.get_doc("Vehicle Unit", self.vehicle_unit)
            make = (getattr(veh, "make", None) or "").strip()
            model = (getattr(veh, "model", None) or "").strip()
            self.vehicle_make_model = f"{make} {model}".strip() or self.vehicle_unit
            self.vin_number = getattr(veh, "vin_number", None) or self.vehicle_unit
            self.registration_number = getattr(veh, "registration_number", None) or ""
            if not self.odometer_km and getattr(veh, "current_odometer", None):
                self.odometer_km = veh.current_odometer

        self.total_deal_price = round(
            flt(self.vehicle_selling_price)
            + flt(self.otr_admin_fee)
            + flt(self.warranty_service_plan)
            + flt(self.accessories_extras),
            2
        )
        self.vat_portion = round(self.total_deal_price * 15.0 / 115.0, 2)

        if self.has_trade_in:
            self.net_tradein_equity = round(flt(self.tradein_allowance) - flt(self.tradein_settlement_amount), 2)
        else:
            self.tradein_allowance = 0.0
            self.tradein_settlement_amount = 0.0
            self.net_tradein_equity = 0.0

        self.balance_financed_or_due = round(
            self.total_deal_price - flt(self.cash_deposit_paid) - flt(self.net_tradein_equity),
            2
        )

    def on_submit(self):
        if self.vehicle_unit and frappe.db.exists("Vehicle Unit", self.vehicle_unit):
            frappe.db.set_value("Vehicle Unit", self.vehicle_unit, "ownership_type", "Sold")
        if self.deal_status != "Delivered & Invoiced":
            self.db_set("deal_status", "Delivered & Invoiced")

    @frappe.whitelist()
    def create_recon_job_card(self):
        if self.recon_job_card and frappe.db.exists("Workshop Job Card", self.recon_job_card):
            return self.recon_job_card

        jc = frappe.new_doc("Workshop Job Card")
        if frappe.db.has_column("Workshop Job Card", "company") and self.company:
            jc.company = self.company
        jc.job_type = "Dealership Vehicle Recon"
        jc.vehicle = self.vehicle_unit
        jc.odometer_in = self.odometer_km or 0
        jc.customer_complaint = f"Dealership Pre-Delivery Recon for {self.name} ({self.customer_name}). {self.special_conditions or ''}".strip()
        jc.insert(ignore_permissions=True)
        self.db_set("recon_job_card", jc.name)
        return jc.name

    @frappe.whitelist()
    def create_vehicle_invoice(self):
        if self.sales_invoice_ref and frappe.db.exists("Sales Invoice", self.sales_invoice_ref):
            if frappe.db.get_value("Sales Invoice", self.sales_invoice_ref, "docstatus") < 2:
                return self.sales_invoice_ref

        if not self.customer:
            frappe.throw("Please select a Purchaser (Customer) first.")

        # Ensure a Vehicle Sale service/stock item exists
        item_code = "VEHICLE-UNIT-SALE"
        if not frappe.db.exists("Item", item_code):
            ig = frappe.db.get_value("Item Group", {"is_group": 0}, "name") or "Products"
            frappe.get_doc({
                "doctype": "Item",
                "item_code": item_code,
                "item_name": "Motor Vehicle Sale",
                "item_group": ig,
                "stock_uom": "Nos",
                "is_stock_item": 0
            }).insert(ignore_permissions=True)

        si = frappe.new_doc("Sales Invoice")
        if self.company:
            si.company = self.company
        si.customer = self.customer
        si.posting_date = today()
        if frappe.db.has_column("Sales Invoice", "custom_vehicle"):
            si.custom_vehicle = self.vehicle_unit
        si.remarks = f"Offer to Purchase: {self.name} | Vehicle: {self.vehicle_make_model} | VIN: {self.vin_number} | Reg: {self.registration_number}"

        # Net Excl. VAT rate so grand_total matches total_deal_price with 15% VAT
        default_tax = frappe.db.get_value("Sales Taxes and Charges Template", {"is_default": 1, "company": self.company}, "name") or frappe.db.get_value("Sales Taxes and Charges Template", {"is_default": 1}, "name")
        excl_total = round(self.total_deal_price / 1.15, 2) if default_tax else self.total_deal_price

        si.append("items", {
            "item_code": item_code,
            "item_name": f"{self.vehicle_make_model} ({self.registration_number or self.vin_number})",
            "description": f"VIN: {self.vin_number} | Engine: {self.engine_number or 'N/A'} | Odometer: {self.odometer_km or 0} km | OTP: {self.name}",
            "qty": 1,
            "rate": excl_total
        })

        if default_tax:
            si.taxes_and_charges = default_tax
            si.set_taxes()

        si.insert(ignore_permissions=True)
        self.db_set("sales_invoice_ref", si.name)
        return si.name
