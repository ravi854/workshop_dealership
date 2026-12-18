const LOCKED_INSPECTION_FIELDS = [
    "custom_incoming_inspection",
    "custom_vehicle_unit",
    "custom_vin_number",
    "custom_registration_number",
    "custom_vehicle_model",
    "custom_odometer_in",
    "custom_hour_meter",
    "custom_equipment_sno",
    "custom_equipment_model",
    "custom_inspection_details",
    "custom_work_to_be_done"
];

function apply_inspection_field_locks(frm) {
    const has_insp = Boolean(frm.doc.custom_incoming_inspection);
    LOCKED_INSPECTION_FIELDS.forEach((fn) => {
        if (frm.fields_dict[fn]) {
            frm.set_df_property(fn, "read_only", has_insp ? 1 : 0);
        }
    });
    if (has_insp && frm.doc.party_name) {
        frm.set_df_property("party_name", "read_only", 1);
    }
}

frappe.ui.form.on("Inspection_M", {
    refresh(frm) {
        if (!frm.is_new() && frm.doc.docstatus === 1) {
            frm.add_custom_button(__("Quotation"), () => {
                frappe.call({
                    method: "workshop_dealership.procurement_hooks.prepare_quotation_from_inspection",
                    args: { inspection_name: frm.doc.name },
                    callback(r) {
                        if (r.message) {
                            frappe.new_doc("Quotation", r.message);
                        }
                    }
                });
            }, __("Create"));
        }
    }
});

frappe.ui.form.on("Quotation", {
    refresh(frm) {
        apply_inspection_field_locks(frm);
    },
    onload_post_render(frm) {
        apply_inspection_field_locks(frm);
    },
    custom_incoming_inspection(frm) {
        if (!frm.doc.custom_incoming_inspection) {
            apply_inspection_field_locks(frm);
            return;
        }
        frappe.call({
            method: "workshop_dealership.procurement_hooks.prepare_quotation_from_inspection",
            args: { inspection_name: frm.doc.custom_incoming_inspection },
            callback(r) {
                if (r.message) {
                    const d = r.message;
                    if (d.party_name && !frm.doc.party_name) frm.set_value("party_name", d.party_name);
                    frm.set_value("custom_vehicle_unit", d.custom_vehicle_unit);
                    frm.set_value("custom_vin_number", d.custom_vin_number);
                    frm.set_value("custom_registration_number", d.custom_registration_number);
                    frm.set_value("custom_vehicle_model", d.custom_vehicle_model);
                    frm.set_value("custom_odometer_in", d.custom_odometer_in);
                    frm.set_value("custom_hour_meter", d.custom_hour_meter || "");
                    frm.set_value("custom_equipment_sno", d.custom_equipment_sno || "");
                    frm.set_value("custom_equipment_model", d.custom_equipment_model || "");
                    frm.set_value("custom_inspection_details", d.custom_inspection_details);
                    frm.set_value("custom_work_to_be_done", d.custom_work_to_be_done);
                    apply_inspection_field_locks(frm);
                }
            }
        });
    }
});

frappe.ui.form.on("Quotation", {
    refresh(frm) {
        if (!frm.is_new() && frm.doc.docstatus === 1) {
            frm.add_custom_button(__("Send Online Approval Link"), () => {
                frappe.call({
                    method: "workshop_dealership.customer_alerts.get_quotation_whatsapp_approval_link",
                    args: { qtn_name: frm.doc.name },
                    callback(r) {
                        const d = r.message || {};
                        if (d.wa_url) {
                            window.open(d.wa_url, "_blank");
                        }
                        frappe.msgprint({
                            title: __("Customer Online Quote Approval Link"),
                            message: `
                                <p>Share this link with your customer to approve or decline online:</p>
                                <input type="text" class="form-control" value="${d.portal_url}" readonly onclick="this.select()">
                            `
                        });
                    }
                });
            }, __("Actions"));
        }
    }
});
