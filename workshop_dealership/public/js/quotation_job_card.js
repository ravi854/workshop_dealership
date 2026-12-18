frappe.ui.form.on("Quotation", {
    refresh(frm) {
        if (!frm.is_new() && frm.doc.docstatus === 1) {
            frm.add_custom_button(__("Workshop Job Card"), () => {
                const existing_veh = frm.doc.custom_vehicle_unit || frm.doc.custom_vehicle || "";
                const has_vin_or_reg = Boolean(existing_veh || frm.doc.custom_vin_number || frm.doc.custom_registration_number);

                const run_create = (veh) => {
                    frappe.call({
                        method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.make_job_card_from_quotation",
                        args: { quotation_name: frm.doc.name, vehicle: veh || existing_veh || null },
                        callback(r) {
                            if (r.message) {
                                frappe.set_route("Form", "Workshop Job Card", r.message);
                            }
                        }
                    });
                };

                if (has_vin_or_reg) {
                    run_create(existing_veh);
                } else {
                    frappe.prompt(
                        [{ label: __("Vehicle Unit (VIN / Reg)"), fieldname: "vehicle", fieldtype: "Link", options: "Vehicle Unit", reqd: 1 }],
                        (vals) => run_create(vals.vehicle),
                        __("Select Vehicle for Job Card"),
                        __("Create Job Card")
                    );
                }
            }, __("Create"));
        }
    }
});
