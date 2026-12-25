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
        frappe.call({
            method: "workshop_dealership.ai_inspection.is_ai_vision_enabled",
            callback(r) {
                const enabled = Boolean(r.message);
                const hasMarked = Boolean(frm.doc.ai_annotated_photo_1 || frm.doc.ai_annotated_photo_2);
                frm.toggle_display("sec_ai_damage", enabled || hasMarked);
                if (enabled && !frm.is_new()) {
                    frm.add_custom_button(__("AI Detect & Mark Body Damage"), () => {
                        frappe.call({
                            method: "workshop_dealership.ai_inspection.run_ai_body_inspection",
                            args: { inspection_name: frm.doc.name },
                            freeze: true,
                            freeze_message: __("AI Vision is scanning vehicle photos for scratches, dents, cracks & disjoints..."),
                            callback(res_r) {
                                const res = res_r.message || {};
                                frappe.msgprint({
                                    title: __("AI Vehicle Body Inspection Complete"),
                                    indicator: (res.count || 0) > 0 ? "orange" : "green",
                                    message: `<pre style="white-space:pre-wrap;font-family:inherit;margin:0;">${frappe.utils.escape_html(res.summary || "")}</pre>`
                                });
                                frm.reload_doc();
                            }
                        });
                    }, __("Actions"));
                }
            }
        });
    }
});
