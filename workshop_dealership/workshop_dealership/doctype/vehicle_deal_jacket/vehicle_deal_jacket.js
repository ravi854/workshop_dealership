function recalc_deal_jacket(frm) {
    const total = flt(frm.doc.vehicle_selling_price)
        + flt(frm.doc.otr_admin_fee)
        + flt(frm.doc.warranty_service_plan)
        + flt(frm.doc.accessories_extras);
    frm.set_value("total_deal_price", flt(total, 2));
    frm.set_value("vat_portion", flt(total * 15.0 / 115.0, 2));

    const net_trade = frm.doc.has_trade_in
        ? flt(frm.doc.tradein_allowance) - flt(frm.doc.tradein_settlement_amount)
        : 0;
    frm.set_value("net_tradein_equity", flt(net_trade, 2));

    const balance = total - flt(frm.doc.cash_deposit_paid) - net_trade;
    frm.set_value("balance_financed_or_due", flt(balance, 2));
}

frappe.ui.form.on("Vehicle Deal Jacket", {
    refresh(frm) {
        if (!frm.is_new()) {
            frm.add_custom_button(__("Dealership Recon Job Card"), () => {
                frm.call("create_recon_job_card").then((r) => {
                    if (r.message) frappe.set_route("Form", "Workshop Job Card", r.message);
                });
            }, __("Create"));

            frm.add_custom_button(__("Vehicle Tax Invoice"), () => {
                frm.call("create_vehicle_invoice").then((r) => {
                    if (r.message) frappe.set_route("Form", "Sales Invoice", r.message);
                });
            }, __("Create"));
        }
    },
    vehicle_unit(frm) {
        if (!frm.doc.vehicle_unit) return;
        frappe.db.get_doc("Vehicle Unit", frm.doc.vehicle_unit).then((v) => {
            frm.set_value("vehicle_make_model", `${v.make || ""} ${v.model || ""}`.trim());
            frm.set_value("vin_number", v.vin_number || v.name);
            frm.set_value("registration_number", v.registration_number || "");
            if (v.current_odometer) frm.set_value("odometer_km", v.current_odometer);
        });
    },
    vehicle_selling_price: recalc_deal_jacket,
    otr_admin_fee: recalc_deal_jacket,
    warranty_service_plan: recalc_deal_jacket,
    accessories_extras: recalc_deal_jacket,
    has_trade_in: recalc_deal_jacket,
    tradein_allowance: recalc_deal_jacket,
    tradein_settlement_amount: recalc_deal_jacket,
    cash_deposit_paid: recalc_deal_jacket
});
