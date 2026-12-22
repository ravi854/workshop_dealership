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
        if (!frm.is_new() && frm.doc.docstatus < 2) {
            frm.add_custom_button(__("Online Approval Link"), () => {
                frappe.call({
                    method: "workshop_dealership.www.quote_approval.get_quote_approval_url",
                    args: { qtn_name: frm.doc.name },
                    callback(r) {
                        if (!r.message) return;
                        const approvalUrl = r.message;
                        const rawMob = (frm.doc.contact_mobile || "").trim();
                        let digits = rawMob.replace(/\D/g, "");
                        if (digits.startsWith("0") && digits.length === 10) digits = "27" + digits.slice(1);
                        const waText = encodeURIComponent(`Please review & approve Quotation ${frm.doc.name} (R ${Number(frm.doc.grand_total || 0).toFixed(2)} Incl. VAT) online:\n${approvalUrl}`);
                        const waHref = digits ? ("https://wa.me" + "/" + digits + "?text=" + waText) : ("https://wa.me" + "/?text=" + waText);

                        let d = new frappe.ui.Dialog({
                            title: __("Customer Online Quote Approval Link"),
                            fields: [
                                {
                                    fieldtype: "HTML",
                                    fieldname: "link_html",
                                    options: `
                                        <p>Share this link with your customer to approve or decline online:</p>
                                        <input type="text" class="form-control" value="${approvalUrl}" readonly onclick="this.select()" style="margin-bottom:12px;">
                                        <div style="display:flex;gap:8px;flex-wrap:wrap;">
                                            <button type="button" class="btn btn-default btn-sm qtn-copy-btn" style="font-weight:700;">Copy Link</button>
                                            <a href="${waHref}" target="_blank" class="btn btn-success btn-sm" style="font-weight:700;">Share on WhatsApp &rarr;</a>
                                        </div>
                                    `
                                }
                            ]
                        });
                        d.show();
                        d.$wrapper.find(".qtn-copy-btn").on("click", () => {
                            frappe.utils.copy_to_clipboard(approvalUrl);
                        });
                    }
                });
            }, __("Actions"));
        }
    }
});

frappe.ui.form.on("Workshop Job Card", {
    refresh(frm) {
        if (frm.is_new()) return;
        if (frm.doc.csi_rating && frm.doc.csi_rating > 0 && !frm._csi_banner_shown) {
            frm._csi_banner_shown = true;
            const stars = "★".repeat(frm.doc.csi_rating) + "☆".repeat(5 - frm.doc.csi_rating);
            frm.dashboard.add_comment(
                `<b>Customer CSI Rating: ${frm.doc.csi_rating}/5 (${stars})</b> — ${frappe.utils.escape_html(frm.doc.csi_timeliness || "")} ${frm.doc.csi_feedback ? ("| &ldquo;" + frappe.utils.escape_html(frm.doc.csi_feedback) + "&rdquo;") : ""}`,
                frm.doc.csi_rating <= 3 ? "red" : "green",
                true
            );
        }
        frm.add_custom_button(__("Send CSI Rating Link (WhatsApp)"), () => {
            frappe.call({
                method: "workshop_dealership.www.service_rating.get_csi_rating_link",
                args: { jc_name: frm.doc.name },
                callback(r) {
                    const res = r.message || {};
                    if (!res.rating_url) return;
                    let d = new frappe.ui.Dialog({
                        title: __("Customer Satisfaction (CSI) Post-Service Rating Link"),
                        fields: [{
                            fieldtype: "HTML",
                            fieldname: "csi_html",
                            options: `
                                <p>Send this 10-second post-service rating link to your customer via WhatsApp:</p>
                                <input type="text" class="form-control" value="${res.rating_url}" readonly onclick="this.select()" style="margin-bottom:12px;">
                                <div style="display:flex;gap:8px;flex-wrap:wrap;">
                                    <a href="${res.rating_url}" target="_blank" class="btn btn-primary btn-sm" style="font-weight:700;">Preview Rating Page &rarr;</a>
                                    <button type="button" class="btn btn-default btn-sm csi-copy" style="font-weight:700;">Copy Link</button>
                                    <a href="${res.wa_url}" target="_blank" class="btn btn-success btn-sm" style="font-weight:700;">Send via WhatsApp &rarr;</a>
                                </div>
                            `
                        }]
                    });
                    d.show();
                    d.$wrapper.find(".csi-copy").on("click", () => frappe.utils.copy_to_clipboard(res.rating_url));
                }
            });
        }, __("Actions"));
    }
});
