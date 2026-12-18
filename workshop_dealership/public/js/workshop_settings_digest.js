function populate_company_series_defaults(row, abbr) {
    if (!abbr) return;
    const defaults = {
        job_card_naming_series: `JC-${abbr}-.YY.-.#####`,
        quotation_naming_series: `QTN-${abbr}-.YY.-.#####`,
        sales_order_naming_series: `SO-${abbr}-.YY.-.#####`,
        invoice_naming_series: `INV-${abbr}-.YY.-.#####`,
        material_request_naming_series: `MR-${abbr}-.YY.-.#####`,
        purchase_order_naming_series: `PO-${abbr}-.YY.-.#####`,
        purchase_invoice_naming_series: `PINV-${abbr}-.YY.-.#####`,
        stock_entry_naming_series: `STE-${abbr}-.YY.-.#####`,
        payment_entry_naming_series: `PAY-${abbr}-.YY.-.#####`,
        inspection_in_naming_series: `INS-IN-${abbr}-.YY.-.#####`,
        inspection_out_naming_series: `INS-OUT-${abbr}-.YY.-.#####`
    };
    Object.entries(defaults).forEach(([fn, val]) => {
        if (!row[fn]) row[fn] = val;
    });
}

frappe.ui.form.on("Workshop Settings", {
    setup(frm) {
        ["default_parts_warehouse", "workshop_wip_account", "workshop_cogs_account"].forEach((fn) => {
            frm.set_query(fn, "company_overrides", (doc, cdt, cdn) => {
                const row = locals[cdt][cdn];
                return { filters: { company: row.company, is_group: 0 } };
            });
        });
    },
    refresh(frm) {
        frm.add_custom_button(__("Send Management Digest Now"), () => {
            frappe.call({
                method: "workshop_dealership.digest.send_scheduled_workshop_digest",
                args: { force_manual: 1 },
                freeze: true,
                freeze_message: __("Compiling & Sending Workshop KPI Digest..."),
                callback(r) {
                    const res = r.message || {};
                    if (res.emails_sent && res.emails_sent.length) {
                        frappe.show_alert({ message: __("Digest emailed to: {0}", [res.emails_sent.join(", ")]), indicator: "green" });
                    }
                    if (res.wa_links && res.wa_links.length) {
                        window.open(res.wa_links[0], "_blank");
                    } else if (!res.emails_sent || !res.emails_sent.length) {
                        frappe.msgprint({
                            title: __("Workshop KPI Digest Preview"),
                            message: `<pre style="white-space:pre-wrap;font-size:12.5px;">${frappe.utils.escape_html(res.wa_text || "")}</pre>`
                        });
                    }
                }
            });
        });
    },
    naming_series_mode(frm) {
        if (frm.doc.naming_series_mode === "Custom Series per Company Override") {
            frappe.db.get_list("Company", { fields: ["name", "abbr"] }).then((companies) => {
                if (!frm.doc.company_overrides || !frm.doc.company_overrides.length) {
                    (companies || []).forEach((c) => {
                        let row = frm.add_child("company_overrides");
                        row.company = c.name;
                        populate_company_series_defaults(row, c.abbr);
                    });
                } else {
                    const abbrMap = Object.fromEntries((companies || []).map((c) => [c.name, c.abbr]));
                    frm.doc.company_overrides.forEach((row) => populate_company_series_defaults(row, abbrMap[row.company]));
                }
                frm.refresh_field("company_overrides");
            });
        }
    }
});

frappe.ui.form.on("Workshop Company Config", {
    company(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (!row.company) return;
        frappe.db.get_value("Company", row.company, "abbr").then((r) => {
            if (r && r.message && r.message.abbr) {
                populate_company_series_defaults(row, r.message.abbr);
                frm.refresh_field("company_overrides");
            }
        });
    }
});

frappe.ui.form.on("Workshop Job Card", {
    refresh(frm) {
        if (!frm.is_new() && frm.doc.customer) {
            frm.add_custom_button(__("Notify Customer (WhatsApp)"), () => {
                frappe.call({
                    method: "workshop_dealership.customer_alerts.send_manual_job_card_whatsapp",
                    args: { job_card_name: frm.doc.name },
                    callback(r) {
                        const res = r.message || {};
                        if (res.email) {
                            frappe.show_alert({ message: __("Email update sent to {0}", [res.email]), indicator: "green" });
                        }
                        if (res.wa_url) {
                            window.open(res.wa_url, "_blank");
                        } else {
                            frappe.msgprint({
                                title: __("Customer Status Message"),
                                message: `<pre style="white-space:pre-wrap;font-size:12.5px;">${frappe.utils.escape_html(res.wa_text || "")}</pre>`
                            });
                        }
                    }
                });
            }, __("Actions"));
        }
    }
});

frappe.ui.form.on("Vehicle Unit", {
    refresh(frm) {
        if (!frm.is_new() && frm.doc.customer) {
            frm.add_custom_button(__("Send Service Reminder (WhatsApp)"), () => {
                frappe.call({
                    method: "workshop_dealership.service_reminders.send_manual_vehicle_service_reminder",
                    args: { vehicle_name: frm.doc.name },
                    callback(r) {
                        const res = r.message || {};
                        if (res.email) {
                            frappe.show_alert({ message: __("Service reminder emailed to {0}", [res.email]), indicator: "green" });
                        }
                        if (res.wa_url) {
                            window.open(res.wa_url, "_blank");
                        } else {
                            frappe.msgprint({
                                title: __("Service Reminder Message"),
                                message: `<pre style="white-space:pre-wrap;font-size:12.5px;">${frappe.utils.escape_html(res.wa_text || "")}</pre>`
                            });
                        }
                    }
                });
            }, __("Actions"));
        }
    }
});

frappe.ui.form.on("Workshop Job Card", {
    refresh(frm) {
        if (frm.doc.vehicle) {
            frm.add_custom_button(__("Component Warranties"), () => {
                frappe.call({
                    method: "workshop_dealership.component_warranty.get_vehicle_component_warranties",
                    args: { vehicle: frm.doc.vehicle },
                    callback(r) {
                        const rows = r.message || [];
                        if (!rows.length) {
                            frappe.msgprint(__("No Tyre, Battery, or Component serial warranties recorded for {0} yet.", [frm.doc.vehicle]));
                            return;
                        }
                        const trs = rows.map((w) => {
                            const badge = w.warranty_status === "Active"
                                ? `<span style="color:#16a34a;font-weight:700;">Active</span>`
                                : `<span style="color:#dc2626;font-weight:700;">${w.warranty_status}</span>`;
                            return `<tr>
                                <td style="padding:6px;border:1px solid #cbd5e1;">${w.component_type}</td>
                                <td style="padding:6px;border:1px solid #cbd5e1;"><b>${frappe.utils.escape_html(w.brand_model)}</b></td>
                                <td style="padding:6px;border:1px solid #cbd5e1;"><code>${frappe.utils.escape_html(w.serial_or_dot_no)}</code></td>
                                <td style="padding:6px;border:1px solid #cbd5e1;">${w.fitted_date}</td>
                                <td style="padding:6px;border:1px solid #cbd5e1;">${w.warranty_expiry_date || "N/A"}</td>
                                <td style="padding:6px;border:1px solid #cbd5e1;">${badge}</td>
                            </tr>`;
                        }).join("");

                        frappe.msgprint({
                            title: __("Fitted Tyre, Battery & Component Warranties — {0}", [frm.doc.vehicle]),
                            wide: true,
                            message: `<table style="width:100%;border-collapse:collapse;font-size:12.5px;">
                                <thead><tr style="background:#f1f5f9;">
                                    <th style="padding:6px;border:1px solid #cbd5e1;">Component</th>
                                    <th style="padding:6px;border:1px solid #cbd5e1;">Brand / Model</th>
                                    <th style="padding:6px;border:1px solid #cbd5e1;">Serial / DOT</th>
                                    <th style="padding:6px;border:1px solid #cbd5e1;">Fitted</th>
                                    <th style="padding:6px;border:1px solid #cbd5e1;">Expires</th>
                                    <th style="padding:6px;border:1px solid #cbd5e1;">Status</th>
                                </tr></thead>
                                <tbody>${trs}</tbody>
                            </table>`
                        });
                    }
                });
            }, __("Actions"));
        }
    }
});

frappe.ui.form.on("Workshop Job Card", {
    setup(frm) {
        frm.set_query("serial_or_dot_no", "parts", (doc, cdt, cdn) => {
            const row = locals[cdt][cdn];
            const filters = { item_code: row.item_code || "", status: "Active" };
            if (row.warehouse) filters.warehouse = row.warehouse;
            return { filters };
        });
    }
});

frappe.ui.form.on("Job Card Part", {
    item_code(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (!row.item_code) return;
        frappe.db.get_value("Item", row.item_code, ["has_serial_no", "warranty_period"]).then((r) => {
            const d = (r && r.message) || {};
            frappe.model.set_value(cdt, cdn, "has_serial_no", cint(d.has_serial_no));
            if (cint(d.warranty_period) > 0 && !cint(row.warranty_months)) {
                frappe.model.set_value(cdt, cdn, "warranty_months", Math.max(1, Math.round(cint(d.warranty_period) / 30)));
            }
        });
    }
});
