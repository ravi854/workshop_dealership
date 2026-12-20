frappe.ui.form.on("Workshop Job Card", {
    vehicle(frm) {
        render_vehicle_history_banner(frm);
    },
});

function handle_barcode_scan(frm, code) {

        frappe.call({
            method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.scan_part_barcode",
            args: { barcode_value: code },
            callback(r) {
                let d = r.message;
                if (!d) return;
                if (d.error) {
                    frappe.utils.play_sound("error");
                    frappe.show_alert({ message: __(d.error), indicator: "red" }, 6);
                    return;
                }

                // Check if an unissued row for this item already exists -> increment Qty +1
                let target_code = (d.item_code || "").trim().toLowerCase();
                let existing_row = (frm.doc.parts || []).find(
                    (row) => (row.item_code || "").trim().toLowerCase() === target_code && !cint(row.is_issued) && !cint(row.is_returned)
                );

                if (existing_row) {
                    existing_row.qty = flt(existing_row.qty) + 1;
                    existing_row.amount = flt(existing_row.qty) * flt(existing_row.sell_rate);
                    refresh_field("parts");
                update_profitability_numbers(frm);
                    frappe.utils.play_sound("submit");
                    frappe.show_alert({
                        message: __("Incremented {0} -> Qty {1}", [d.item_name, existing_row.qty]),
                        indicator: "green"
                    }, 4);
                } else {
                    let new_row = frm.add_child("parts");
                    new_row.item_code = d.item_code;
                    new_row.item_name = d.item_name;
                    new_row.bin_location = d.bin_location || "";
                row.bin_location = d.bin_location || "";
                    new_row.warehouse = d.default_warehouse;
                    new_row.qty = 1;
                    new_row.cost_rate = d.valuation_rate || 0;
                    new_row.sell_rate = d.standard_rate || d.valuation_rate || 0;
                    new_row.amount = new_row.sell_rate;
                    new_row.payer = frm.doc.job_type === "Dealership Vehicle Recon" ? "Internal Recon" : "Customer";
                    refresh_field("parts");
                update_profitability_numbers(frm);
                    frappe.utils.play_sound("submit");
                    let already_issued = (frm.doc.parts || []).some(
                        (row) => (row.item_code || "").trim().toLowerCase() === target_code && cint(row.is_issued) && !cint(row.is_returned)
                    );
                    let add_msg = already_issued
                        ? __("{0} already issued on earlier line — added new unissued row (Qty 1)", [d.item_name])
                        : __("Added {0} (R {1})", [d.item_name, format_number(new_row.sell_rate, null, 2)]);
                    frappe.show_alert({ message: add_msg, indicator: already_issued ? "blue" : "green" }, 5);
                }

                if (d.is_stock_item && d.available_qty < 1) {
                    frappe.show_alert({
                        message: __("Out of Stock in {0} — Material Request will generate on Save.", [d.default_warehouse]),
                        indicator: "orange"
                    }, 7);
                }
            }
        });
}

frappe.ui.form.on("Workshop Job Card", {
    sundries_percent(frm) {
        update_profitability_numbers(frm);
    },
    refresh(frm) {
        frappe.db.get_value("Workshop Settings", "Workshop Settings", [
            "show_jc_profit_banner",
            "show_jc_timer_bar",
            "show_jc_vehicle_card"
        ]).then((r) => {
            const ws = (r && r.message) || {};
            frm._ws_settings = ws;

            if (cint(ws.show_jc_profit_banner) !== 0) {
                render_profitability_banner(frm);
            } else {
                $(frm.wrapper).find(".ws-profit-banner, .jc-profit-banner").remove();
            }

            if (cint(ws.show_jc_timer_bar) !== 0) {
                render_technician_timer_bar(frm);
            } else {
                if (frm._timer_interval) { clearInterval(frm._timer_interval); frm._timer_interval = null; }
                $(frm.wrapper).find(".jc-timer-bar").remove();
            }

            if (cint(ws.show_jc_vehicle_card) !== 0) {
                render_vehicle_history_banner(frm);
            } else {
                $(frm.wrapper).find(".ws-vehicle-card, .jc-vehicle-banner").remove();
                $(frm.wrapper).find("div").filter(function () {
                    return $(this).children().length > 0 && $(this).text().includes("Recorded Odometer:") && $(this).text().includes("Past Visits:");
                }).last().remove();
            }
        });

        let $parts_wrap = frm.fields_dict.parts.$wrapper;
        $parts_wrap.find(".jc-scanner-bar").remove();
        if (frm.doc.docstatus === 0) {
            let $bar = $(`
                <div class="jc-scanner-bar" style="margin-bottom:8px;display:flex;gap:8px;align-items:center;">
                    <input type="text" class="form-control input-sm jc-barcode-input"
                           placeholder="Scan Barcode or Type Item Code & Press Enter..."
                           style="max-width:380px;font-weight:600;border-left:3px solid #2563eb;">
                </div>
            `).prependTo($parts_wrap);

            $bar.find(".jc-barcode-input").on("keydown", function (e) {
                if (e.key === "Enter") {
                    e.preventDefault();
                    let val = $(this).val().trim();
                    $(this).val("");
                    if (val) {
                        handle_barcode_scan(frm, val);
                    }
                }
            });
        }

        if (!frm.is_new() && frm.doc.docstatus === 0) {
            setTimeout(() => {
                frm.page.clear_primary_action();
                $(frm.wrapper).find(".form-message-container .form-message").remove();

                frm.add_custom_button(__("Load Service Package"), () => {
                    let fields = [
                        {
                            label: __("Select Service Package"),
                            fieldname: "package_name",
                            fieldtype: "Link",
                            options: "Workshop Service Package",
                            reqd: 1,
                            get_query() { return { filters: { is_active: 1 } }; }
                        }
                    ];
                    if (frm.doc.insurance_company && frm.doc.customer) {
                        fields.push({ label: __("Bill To Payer"), fieldname: "payer", fieldtype: "Select", options: ["Customer", "Insurance"], default: "Customer", reqd: 1 });
                    }
                    frappe.prompt(fields, (vals) => {
                        frappe.call({
                            method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.apply_service_package",
                            args: { job_card_name: frm.doc.name, package_name: vals.package_name, payer: vals.payer || "Customer" },
                            callback(r) {
                                if (r.message) {
                                    frappe.show_alert({
                                        message: __("Loaded {0} parts & {1} labour items!", [r.message.parts_added, r.message.labour_added]),
                                        indicator: "green"
                                    }, 6);
                                    frm.reload_doc();
                                }
                            }
                        });
                    }, __("Load 1-Click Service Package"), __("Load Package"));
                }, __("Actions"));

                const launch_inspection = (insp_dt) => {
                    frappe.call({
                        method: "workshop_dealership.procurement_hooks.get_or_prepare_inspection",
                        args: { job_card_name: frm.doc.name, inspection_doctype: insp_dt },
                        callback(r) {
                            let res = r.message;
                            if (!res) return;
                            frappe.model.with_doctype(res.doctype, () => {
                                if (res.action === "open") {
                                    frappe.set_route("Form", res.doctype, res.name);
                                } else {
                                    frappe.new_doc(res.doctype, res.defaults);
                                }
                            });
                        }
                    });
                };

                frm.add_custom_button(__("Incoming Inspection (M)"), () => launch_inspection("Inspection_M"), __("Inspections"));
                frm.add_custom_button(__("Outgoing Inspection (Out)"), () => launch_inspection("Inspection_Out"), __("Inspections"));

                frm.add_custom_button(__("Send WhatsApp Update"), () => {
                    frappe.call({
                        method: "workshop_dealership.whatsapp_service.get_whatsapp_message_payload",
                        args: { job_card_name: frm.doc.name },
                        callback(r) {
                            let d = r.message;
                            if (!d) return;
                            let dlg = new frappe.ui.Dialog({
                                title: __("WhatsApp Customer Update — {0}", [d.customer_name]),
                                fields: [
                                    { label: __("Customer Mobile (27 Format)"), fieldname: "phone", fieldtype: "Data", default: d.phone_27, reqd: 1 },
                                    { label: __("Message Preview"), fieldname: "msg", fieldtype: "Small Text", default: d.message, reqd: 1 }
                                ],
                                primary_action_label: __("Open WhatsApp (1-Tap wa.me/)"),
                                primary_action(vals) {
                                    let clean_num = (vals.phone || "").replace(/\D/g, "");
                                    let url = `https://wa.me/${clean_num}?text=${encodeURIComponent(vals.msg)}`;
                                    window.open(url, "_blank");
                                    dlg.hide();
                                },
                                secondary_action_label: __("Send via Meta API"),
                                secondary_action() {
                                    frappe.call({
                                        method: "workshop_dealership.whatsapp_service.send_meta_cloud_message",
                                        args: { job_card_name: frm.doc.name },
                                        callback(res) {
                                            if (res.message && res.message.sent) {
                                                frappe.show_alert({ message: __("Sent via Meta Cloud API!"), indicator: "green" });
                                                dlg.hide();
                                                frm.reload_doc();
                                            } else {
                                                frappe.msgprint(__("Meta API: {0}", [(res.message && res.message.reason) || "Not configured"]));
                                            }
                                        }
                                    });
                                }
                            });
                            dlg.show();
                        }
                    });
                }, __("Actions"));

                frm.add_custom_button(__("Digital Pick List"), () => open_digital_pick_list(frm), __("Actions"));

                frm.add_custom_button(__("Issue Parts"), () => {
                    frm.call("issue_parts").then((r) => {
                        frappe.show_alert({ message: __("Stock Entry {0} submitted", [r.message]), indicator: "green" });
                        frm.reload_doc();
                    });
                }, __("Actions"));

                frm.add_custom_button(__("Post Supplier Buyouts"), () => {
                    frm.call("post_buyouts").then((r) => {
                        frappe.show_alert({ message: __("Posted: {0}", [r.message]), indicator: "green" });
                        frm.reload_doc();
                    });
                }, __("Actions"));

                const run_billing_step = (method_name, label) => {
                    if (frm.doc.insurance_company && frm.doc.customer) {
                        frappe.prompt(
                            [{ label: __("Select Payer"), fieldname: "payer_type", fieldtype: "Select", options: ["Customer", "Insurance"], default: "Customer", reqd: 1 }],
                            (vals) => {
                                frm.call(method_name, { payer_type: vals.payer_type }).then((r) => {
                                    frappe.show_alert({ message: __("{0} {1} created", [label, r.message]), indicator: "green" });
                                    frm.reload_doc();
                                });
                            },
                            __("Create {0}", [label])
                        );
                    } else {
                        let payer = frm.doc.insurance_company ? "Insurance" : "Customer";
                        frm.call(method_name, { payer_type: payer }).then((r) => {
                            frappe.show_alert({ message: __("{0} {1} created", [label, r.message]), indicator: "green" });
                            frm.reload_doc();
                        });
                    }
                };

                if (!frm.doc.quotation_ref) {
                    frm.add_custom_button(__("Create Quotation"), () => run_billing_step("create_quotation", "Quotation"), __("Billing"));
                } else {
                    frm.add_custom_button(__("Open Quotation ({0})", [frm.doc.quotation_ref]), () => frappe.set_route("Form", "Quotation", frm.doc.quotation_ref), __("Billing"));
                }

                if (!frm.doc.sales_order_ref) {
                    frm.add_custom_button(__("Create Sales Order"), () => {
                        let fields = [];
                        if (frm.doc.insurance_company && frm.doc.customer) {
                            fields.push({ label: __("Select Payer"), fieldname: "payer_type", fieldtype: "Select", options: ["Customer", "Insurance"], default: "Customer", reqd: 1 });
                        }
                        fields.push({ label: __("Customer PO / Insurance Auth # (Optional)"), fieldname: "customer_po_no", fieldtype: "Data" });
                        frappe.prompt(fields, (vals) => {
                            let payer = vals.payer_type || (frm.doc.insurance_company ? "Insurance" : "Customer");
                            frm.call("create_sales_order", { payer_type: payer, customer_po_no: vals.customer_po_no }).then((r) => {
                                frappe.show_alert({ message: __("Sales Order {0} created", [r.message]), indicator: "green" });
                                frm.reload_doc();
                            });
                        }, __("Create Sales Order"), __("Create"));
                    }, __("Billing"));
                } else {
                    frm.add_custom_button(__("Open Sales Order ({0})", [frm.doc.sales_order_ref]), () => frappe.set_route("Form", "Sales Order", frm.doc.sales_order_ref), __("Billing"));
                }

                let has_all_proformas = frm.doc.insurance_company && frm.doc.customer
                    ? (frm.doc.customer_invoice_ref && frm.doc.insurer_invoice_ref)
                    : (frm.doc.customer_invoice_ref || frm.doc.insurer_invoice_ref);

                if (!has_all_proformas) {
                    frm.add_custom_button(__("Create Proforma Invoice"), () => run_billing_step("create_proforma_invoice", "Proforma Invoice"), __("Billing"));
                }
                if (frm.doc.customer_invoice_ref) {
                    frm.add_custom_button(__("Open Customer Invoice ({0})", [frm.doc.customer_invoice_ref]), () => frappe.set_route("Form", "Sales Invoice", frm.doc.customer_invoice_ref), __("Billing"));
                }
                if (frm.doc.insurer_invoice_ref) {
                    frm.add_custom_button(__("Open Insurer Invoice ({0})", [frm.doc.insurer_invoice_ref]), () => frappe.set_route("Form", "Sales Invoice", frm.doc.insurer_invoice_ref), __("Billing"));
                }

                frm.add_custom_button(__("Close & Settle"), () => {
                    frappe.prompt(
                        [
                            {
                                label: __("Invoice Format"),
                                fieldname: "invoice_mode",
                                fieldtype: "Select",
                                options: ["Detailed", "Consolidated", "Single Line Summary"],
                                default: "Detailed",
                                reqd: 1,
                                description: "Detailed: Every individual line | Consolidated: Group identical items together | Single Line Summary: 1 combined line with your custom description"
                            },
                            {
                                label: __("Custom Invoice Line Description"),
                                fieldname: "custom_description",
                                fieldtype: "Small Text",
                                default: `Major Service & Repairs — Vehicle ${frm.doc.vehicle} (${frm.doc.name})`,
                                depends_on: "eval:doc.invoice_mode=='Single Line Summary'",
                                mandatory_depends_on: "eval:doc.invoice_mode=='Single Line Summary'"
                            }
                        ],
                        (vals) => {
                            frm.call("close_and_settle", {
                                invoice_mode: vals.invoice_mode,
                                custom_description: vals.custom_description
                            }).then((r) => {
                                if (r.message) {
                                    frappe.show_alert({ message: __("Settled ({0}): {1}", [vals.invoice_mode, r.message]), indicator: "green" }, 7);
                                }
                                frm.reload_doc();
                            });
                        },
                        __("Close & Settle Job Card"),
                        __("Generate Tax Invoice")
                    );
                }).addClass("btn-primary");
            }, 180);
        }
    }
});

frappe.ui.form.on("Job Card Part", {
    parts_add(frm, cdt, cdn) {
        frappe.model.set_value(cdt, cdn, "warehouse", "Stores - A");
    },
    item_code(frm, cdt, cdn) {
        let row = locals[cdt][cdn];
        if (!row.item_code) return;

        frappe.call({
            method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.get_part_defaults",
            args: { item_code: row.item_code },
            callback(r) {
                let d = r.message;
                if (!d) return;

                row.item_name = d.item_name;
                row.bin_location = d.bin_location || "";
                row.cost_rate = d.valuation_rate || 0;
                if (!row.sell_rate) {
                    row.sell_rate = d.standard_rate || d.valuation_rate || 0;
                }
                frappe.model.set_value(cdt, cdn, "warehouse", d.default_warehouse);
                refresh_field("parts");
                update_profitability_numbers(frm);

                if (d.is_stock_item && d.available_qty < flt(row.qty || 1)) {
                    frappe.show_alert({
                        message: __("Out of Stock ({0} available in {1}). A Material Request will auto-generate on Save.", [d.available_qty, d.default_warehouse]),
                        indicator: "orange"
                    }, 8);
                }
            }
        });
    },
    form_render(frm, cdt, cdn) {
        let row = locals[cdt][cdn];
        let grid_row = frm.fields_dict.parts.grid.grid_rows_by_docname[cdn];
        if (!grid_row || !grid_row.grid_form) return;

        if (grid_row.grid_form.fields_dict.serial_or_dot_no) {
            grid_row.grid_form.set_field_property("serial_or_dot_no", "read_only", cint(row.is_issued) === 1 ? 1 : 0);
        }

        let $target = (grid_row.grid_form.fields_dict.is_returned && grid_row.grid_form.fields_dict.is_returned.$wrapper) || $(grid_row.grid_form.wrapper).find(".form-area");
        $(grid_row.grid_form.wrapper).find(".btn-return-part, .btn-transfer-part").remove();

        if (cint(row.is_issued) === 1 && !cint(row.is_returned) && frm.doc.docstatus === 0) {
            $(`<button type="button" class="btn btn-xs btn-danger btn-return-part" style="margin-top:10px;margin-right:6px;">Return Part to Store</button>`)
                .appendTo($target)
                .on("click", () => {
                    frappe.confirm(__("Return {0} x {1} back into stock?", [row.qty, row.item_code]), () => {
                        frm.call("return_part_line", { row_name: row.name }).then((r) => {
                            frappe.show_alert({ message: __("Returned via {0}", [r.message]), indicator: "orange" });
                            frm.reload_doc();
                        });
                    });
                });

            $(`<button type="button" class="btn btn-xs btn-primary btn-transfer-part" style="margin-top:10px;">Transfer to Another Job</button>`)
                .appendTo($target)
                .on("click", () => {
                    let d = new frappe.ui.Dialog({
                        title: __("Transfer {0} to Another Job Card", [row.item_code]),
                        fields: [
                            {
                                label: __("Target Job Card"),
                                fieldname: "target_job_card",
                                fieldtype: "Link",
                                options: "Workshop Job Card",
                                reqd: 1,
                                get_query() {
                                    return { filters: { docstatus: 0, status: ["!=", "Invoiced"], name: ["!=", frm.doc.name] } };
                                }
                            },
                            { label: __("Quantity to Transfer"), fieldname: "transfer_qty", fieldtype: "Float", default: row.qty, reqd: 1 }
                        ],
                        primary_action_label: __("Transfer Part"),
                        primary_action(values) {
                            frm.call("transfer_part_to_job", {
                                row_name: row.name,
                                target_job_card: values.target_job_card,
                                transfer_qty: values.transfer_qty
                            }).then((r) => {
                                d.hide();
                                frappe.show_alert({ message: __("Transferred to {0}", [r.message]), indicator: "green" });
                                frm.reload_doc();
                            });
                        }
                    });
                    d.show();
                });
        }
    }
});

frappe.ui.form.on("Job Card Buyout", {
    cost_price(frm, cdt, cdn) { calculate_buyout_sell(frm, cdt, cdn); },
    markup_percent(frm, cdt, cdn) { calculate_buyout_sell(frm, cdt, cdn); },
    form_render(frm, cdt, cdn) {
        let row = locals[cdt][cdn];
        let grid_row = frm.fields_dict.buyouts.grid.grid_rows_by_docname[cdn];
        if (!grid_row || !grid_row.grid_form) return;

        let anchor_field = grid_row.grid_form.fields_dict.purchase_order_ref || grid_row.grid_form.fields_dict.purchase_invoice_ref;
        if (!anchor_field) return;

        let $target = anchor_field.$wrapper;
        $target.find(".buyout-action-bar").remove();

        if (frm.doc.docstatus === 0 && (row.purchase_order_ref || row.purchase_invoice_ref)) {
            let $bar = $(`<div class="buyout-action-bar" style="margin-top:10px;display:flex;gap:6px;flex-wrap:wrap;"></div>`).appendTo($target);

            $(`<button type="button" class="btn btn-xs btn-warning">Return to Store Stock</button>`)
                .appendTo($bar)
                .on("click", () => {
                    frappe.confirm(__("Return '{0}' into Stores - A stock and remove from this Job Card?", [row.description]), () => {
                        frm.call("return_buyout_to_store", { row_name: row.name }).then((r) => {
                            frappe.show_alert({ message: __("Booked into Store via {0}", [r.message]), indicator: "green" });
                            frm.reload_doc();
                        });
                    });
                });

            $(`<button type="button" class="btn btn-xs btn-primary">Transfer to Another Job</button>`)
                .appendTo($bar)
                .on("click", () => {
                    let d = new frappe.ui.Dialog({
                        title: __("Transfer Buyout to Another Job Card"),
                        fields: [
                            {
                                label: __("Target Job Card"),
                                fieldname: "target_job_card",
                                fieldtype: "Link",
                                options: "Workshop Job Card",
                                reqd: 1,
                                get_query() {
                                    return { filters: { docstatus: 0, status: ["!=", "Invoiced"], name: ["!=", frm.doc.name] } };
                                }
                            }
                        ],
                        primary_action_label: __("Transfer Buyout"),
                        primary_action(values) {
                            frm.call("transfer_buyout_to_job", {
                                row_name: row.name,
                                target_job_card: values.target_job_card
                            }).then((r) => {
                                d.hide();
                                frappe.show_alert({ message: __("Buyout transferred to {0}", [r.message]), indicator: "green" });
                                frm.reload_doc();
                            });
                        }
                    });
                    d.show();
                });

            $(`<button type="button" class="btn btn-xs btn-danger">Return / Credit to Supplier</button>`)
                .appendTo($bar)
                .on("click", () => {
                    frappe.confirm(__("Return/credit '{0}' back to supplier and remove from this Job Card?", [row.description]), () => {
                        frm.call("reverse_buyout_line", { row_name: row.name }).then((r) => {
                            frappe.show_alert({ message: __("{0} processed", [r.message]), indicator: "orange" });
                            frm.reload_doc();
                        });
                    });
                });
        }
    }
});

function calculate_buyout_sell(frm, cdt, cdn) {
    let row = locals[cdt][cdn];
    row.sell_price = flt(row.cost_price) * (1 + flt(row.markup_percent) / 100.0);
    refresh_field("buyouts");
    update_profitability_numbers(frm);
}


function render_vehicle_history_banner(frm) {
    if (frm._ws_settings && cint(frm._ws_settings.show_jc_vehicle_card) === 0) {
        $(frm.wrapper).find(".ws-vehicle-card, .jc-vehicle-banner").remove();
        return;
    }
    if (frm._ws_settings && cint(frm._ws_settings.show_jc_vehicle_card) === 0) {
        $(frm.wrapper).find(".ws-vehicle-card, .jc-vehicle-banner").remove();
        return;
    }
    $(frm.wrapper).find(".vehicle-history-banner").remove();
    if (!frm.doc.vehicle) return;

    frappe.call({
        method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.get_vehicle_service_history",
        args: { vehicle: frm.doc.vehicle, current_job_card: frm.is_new() ? null : frm.doc.name },
        callback(r) {
            let data = r.message;
            if (!data || !data.vehicle) return;

            let v = data.vehicle;
            let last_job = (data.past_jobs && data.past_jobs.length) ? data.past_jobs[0] : null;
            let last_visit_text = last_job
                ? `Last Visit: <b>${frappe.datetime.str_to_user(last_job.creation)}</b> (${last_job.name} @ ${last_job.odometer_out || last_job.odometer_in || "N/A"} km)`
                : "First Workshop Visit";

            let $banner = $(`
                <div class="vehicle-history-banner" style="
                    background: var(--subtle-fg);
                    border: 1px solid var(--border-color);
                    border-left: 4px solid #2563eb;
                    border-radius: 8px;
                    padding: 10px 14px;
                    margin-bottom: 12px;
                    display: flex;
                    justify-content: space-between;
                    align-items: center;
                    flex-wrap: wrap;
                    gap: 10px;
                ">
                    <div>
                        <div style="font-weight:700;font-size:13px;color:var(--heading-color);">
                            ${v.registration_number || frm.doc.vehicle} • ${[v.year, v.make, v.model].filter(Boolean).join(" ")}
                            <span class="badge" style="margin-left:6px;background:#dbeafe;color:#1e40af;">${v.ownership_type}</span>
                        </div>
                        <div style="font-size:12px;color:var(--text-muted);margin-top:3px;">
                            Recorded Odometer: <b>${format_number(v.current_odometer || 0, null, 0)} km</b> &nbsp;|&nbsp;
                            ${last_visit_text} &nbsp;|&nbsp;
                            Past Visits: <b>${data.total_visits}</b> (R ${format_number(data.total_spend || 0, null, 2)})
                        </div>
                    </div>
                    <div>
                        <button type="button" class="btn btn-xs btn-default btn-view-history">
                            View Full Service History (${data.total_visits})
                        </button>
                    </div>
                </div>
            `);

            $banner.find(".btn-view-history").on("click", () => {
                let rows_html = (data.past_jobs || []).map((j) => `
                    <tr>
                        <td><a href="/desk/workshop-job-card/${j.name}" target="_blank"><b>${j.name}</b></a></td>
                        <td>${frappe.datetime.str_to_user(j.creation)}</td>
                        <td>${j.job_type}</td>
                        <td>${j.odometer_out || j.odometer_in || "-"} km</td>
                        <td style="max-width:240px;">${frappe.utils.escape_html(j.summary)}</td>
                        <td style="text-align:right;"><b>R ${format_number(j.grand_total || 0, null, 2)}</b></td>
                    </tr>
                `).join("") || `<tr><td colspan="6" class="text-center text-muted">No previous job cards found for this vehicle.</td></tr>`;

                let d = new frappe.ui.Dialog({
                    title: __("Service History: {0} ({1})", [v.registration_number || frm.doc.vehicle, [v.make, v.model].filter(Boolean).join(" ")]),
                    size: "large",
                    fields: [{
                        fieldtype: "HTML",
                        fieldname: "history_html",
                        options: `
                            <table class="table table-bordered table-condensed" style="font-size:12px;">
                                <thead>
                                    <tr>
                                        <th>Job Card</th>
                                        <th>Date</th>
                                        <th>Type</th>
                                        <th>Odometer</th>
                                        <th>Work & Parts Summary</th>
                                        <th style="text-align:right;">Total</th>
                                    </tr>
                                </thead>
                                <tbody>${rows_html}</tbody>
                            </table>
                        `
                    }]
                });
                d.show();
            });

            $(frm.fields_dict.job_type.$wrapper).closest(".form-section").before($banner);
        }
    });
}


frappe.ui.form.on("Job Card Part", {
    qty(frm) { update_profitability_numbers(frm); },
    sell_rate(frm) { update_profitability_numbers(frm); },
    cost_rate(frm) { update_profitability_numbers(frm); },
    parts_remove(frm) { update_profitability_numbers(frm); }
});

frappe.ui.form.on("Job Card Labour", {
    hours(frm) { update_profitability_numbers(frm); },
    hourly_rate(frm) { update_profitability_numbers(frm); },
    labour_remove(frm) { update_profitability_numbers(frm); }
});

frappe.ui.form.on("Job Card Buyout", {
    buyouts_remove(frm) { update_profitability_numbers(frm); }
});

function render_profitability_banner(frm) {
    if (frm._ws_settings && cint(frm._ws_settings.show_jc_profit_banner) === 0) {
        $(frm.wrapper).find(".ws-profit-banner, .jc-profit-banner").remove();
        return;
    }
    if (frm._can_view_margin === false) return;

    if (frm._can_view_margin === true) {
        build_margin_card(frm);
        return;
    }

    frappe.call({
        method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.can_view_job_margin",
        callback(r) {
            frm._can_view_margin = Boolean(r.message);
            if (frm._can_view_margin) {
                build_margin_card(frm);
            }
        }
    });
}

function build_margin_card(frm) {
    $(frm.wrapper).find(".jc-margin-banner").remove();
    let $banner = $(`
        <div class="jc-margin-banner" style="
            background: var(--fg-color);
            border: 1px solid var(--border-color);
            border-left: 4px solid #16a34a;
            border-radius: 8px;
            padding: 10px 14px;
            margin-bottom: 12px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 12px;
        ">
            <div style="display:flex;gap:18px;flex-wrap:wrap;align-items:center;">
                <div>
                    <div style="font-size:10px;text-transform:uppercase;color:var(--text-muted);font-weight:700;">Total Cost</div>
                    <div class="m-cost" style="font-size:13px;font-weight:700;">R 0.00</div>
                </div>
                <div>
                    <div style="font-size:10px;text-transform:uppercase;color:var(--text-muted);font-weight:700;">Total Sell (Excl. VAT)</div>
                    <div class="m-sell" style="font-size:13px;font-weight:700;">R 0.00</div>
                </div>
                <div>
                    <div style="font-size:10px;text-transform:uppercase;color:var(--text-muted);font-weight:700;">Parts + Buyouts GP</div>
                    <div class="m-parts-gp" style="font-size:13px;font-weight:700;">R 0.00</div>
                </div>
                <div>
                    <div style="font-size:10px;text-transform:uppercase;color:var(--text-muted);font-weight:700;">Total Labour</div>
                    <div class="m-labour" style="font-size:13px;font-weight:700;">R 0.00 (0.0 hrs)</div>
                </div>
                <div>
                    <div style="font-size:10px;text-transform:uppercase;color:var(--text-muted);font-weight:700;">Net Gross Profit</div>
                    <div class="m-gp" style="font-size:14px;font-weight:800;color:#16a34a;">R 0.00</div>
                </div>
            </div>
            <div style="text-align:right;">
                <span class="m-badge" style="
                    display:inline-block;
                    padding:4px 10px;
                    border-radius:999px;
                    font-size:12px;
                    font-weight:800;
                    background:#dcfce7;
                    color:#166534;
                ">Margin: 0.0%</span>
            </div>
        </div>
    `);

    $(frm.fields_dict.job_type.$wrapper).closest(".form-section").before($banner);
    update_profitability_numbers(frm);
}

function update_profitability_numbers(frm) {
    let $banner = $(frm.wrapper).find(".jc-margin-banner");
    if (!$banner.length) return;

    let parts_cost = 0, parts_sell = 0;
    (frm.doc.parts || []).forEach((p) => {
        if (!cint(p.is_returned)) {
            parts_cost += flt(p.qty) * flt(p.cost_rate);
            parts_sell += flt(p.qty) * flt(p.sell_rate);
        }
    });

    let buyout_cost = 0, buyout_sell = 0;
    (frm.doc.buyouts || []).forEach((b) => {
        buyout_cost += flt(b.cost_price);
        buyout_sell += flt(b.sell_price);
    });

    let labour_sell = 0, labour_hrs = 0;
    (frm.doc.labour || []).forEach((l) => {
        labour_hrs += flt(l.hours);
        labour_sell += flt(l.hours) * flt(l.hourly_rate);
    });

    let sub_sell = parts_sell + buyout_sell + labour_sell;
    let sundries_sell = sub_sell * (flt(frm.doc.sundries_percent) / 100.0);

    let total_cost = parts_cost + buyout_cost;
    let total_sell = sub_sell + sundries_sell;
    let parts_gp = (parts_sell - parts_cost) + (buyout_sell - buyout_cost);
    let net_gp = total_sell - total_cost;
    let margin_pct = total_sell > 0 ? (net_gp / total_sell) * 100.0 : 0.0;

    let accent = "#16a34a", bg = "#dcfce7", fg = "#166534";
    if (margin_pct < 20) {
        accent = "#dc2626"; bg = "#fee2e2"; fg = "#991b1b";
    } else if (margin_pct < 35) {
        accent = "#d97706"; bg = "#fef3c7"; fg = "#92400e";
    }

    $banner.css("border-left-color", accent);
    $banner.find(".m-cost").text("R " + format_number(total_cost, null, 2));
    $banner.find(".m-sell").text("R " + format_number(total_sell, null, 2));
    $banner.find(".m-parts-gp").text("R " + format_number(parts_gp, null, 2));
    $banner.find(".m-labour").text("R " + format_number(labour_sell, null, 2) + " (" + labour_hrs.toFixed(1) + "h billed / " + flt(frm.doc.total_clocked_hours).toFixed(1) + "h clocked)");
    $banner.find(".m-gp").text("R " + format_number(net_gp, null, 2)).css("color", accent);
    $banner.find(".m-badge").text("Margin: " + margin_pct.toFixed(1) + "%").css({ "background": bg, "color": fg });
}


function open_digital_pick_list(frm) {
    frappe.call({
        method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.get_digital_pick_list",
        args: { job_card_name: frm.doc.name },
        callback(r) {
            let items = r.message || [];
            if (!items.length) {
                frappe.msgprint(__("All parts on this Job Card have already been issued."));
                return;
            }

            let d = new frappe.ui.Dialog({
                title: __("Digital Pick List — {0} ({1})", [frm.doc.name, frm.doc.vehicle]),
                size: "large",
                fields: [{ fieldtype: "HTML", fieldname: "pick_ui" }],
                primary_action_label: __("Issue Picked Parts"),
                primary_action() {
                    let selected_rows = [];
                    let serial_map = {};
                    let missing_serial_item = null;

                    d.$wrapper.find(".pick-chk:checked").each(function () {
                        let idx = cint($(this).data("idx"));
                        let it = items[idx];
                        let rows = it.row_names || [];
                        selected_rows.push(...rows);

                        if (cint(it.has_serial_no) === 1) {
                            let chosen_serials = [];
                            d.$wrapper.find(`.dpl-serial-select[data-idx="${idx}"]`).each(function () {
                                let v = ($(this).val() || "").trim();
                                if (v) chosen_serials.push(v);
                            });
                            if (!chosen_serials.length) {
                                missing_serial_item = it.item_code;
                            } else {
                                rows.forEach((rname, r_i) => {
                                    serial_map[rname] = chosen_serials[r_i] || chosen_serials.join(",");
                                });
                            }
                        }
                    });

                    if (!selected_rows.length) {
                        frappe.msgprint(__("Please scan or tick at least one part to issue."));
                        return;
                    }
                    if (missing_serial_item) {
                        frappe.msgprint(__("Please select an available <b>Serial No</b> for serialized item <b>{0}</b>.", [missing_serial_item]));
                        return;
                    }

                    frappe.call({
                        method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.issue_picked_items",
                        args: { job_card_name: frm.doc.name, selected_row_names: selected_rows, serial_map: serial_map },
                        callback(res) {
                            if (res.message) {
                                d.hide();
                                frappe.utils.play_sound("submit");
                                frappe.show_alert({ message: __("Issued Picked Parts via {0}", [res.message]), indicator: "green" }, 6);
                                frm.reload_doc();
                            }
                        }
                    });
                }
            });

            let rows_html = items.map((it, idx) => {
                let in_stock = flt(it.available_qty) >= flt(it.qty_needed);
                let stock_badge = in_stock
                    ? `<span class="badge" style="background:#dcfce7;color:#166534;">In Stock: ${it.available_qty}</span>`
                    : `<span class="badge" style="background:#fee2e2;color:#991b1b;">Short: ${it.available_qty} avail</span>`;

                let serial_html = "";
                if (cint(it.has_serial_no) === 1) {
                    let avail_s = it.available_serials || [];
                    let pre_s = it.preselected_serials || [];
                    let opts = [`<option value="">-- Select Available Serial No --</option>`].concat(
                        avail_s.map((sn) => `<option value="${frappe.utils.escape_html(sn)}" ${pre_s.includes(sn) ? "selected" : ""}>${frappe.utils.escape_html(sn)}</option>`)
                    ).join("");
                    serial_html = `
                        <div style="margin-top:6px;">
                            <select class="form-control input-xs dpl-serial-select" data-idx="${idx}" style="font-weight:700;border-left:3px solid #2563eb;max-width:260px;">
                                ${opts}
                            </select>
                        </div>
                    `;
                }

                return `
                    <tr class="pick-row" data-idx="${idx}" style="cursor:pointer;${in_stock ? "" : "opacity:0.65;"}">
                        <td class="text-center" style="vertical-align:middle;">
                            <input type="checkbox" class="pick-chk" data-idx="${idx}" ${in_stock ? "" : "disabled"} style="width:18px;height:18px;cursor:pointer;">
                        </td>
                        <td style="vertical-align:middle;">
                            <div style="font-weight:700;font-size:13px;">${frappe.utils.escape_html(it.item_code)}</div>
                            <div style="font-size:12px;color:var(--text-muted);">${frappe.utils.escape_html(it.item_name || "")}</div>
                            ${serial_html}
                        </td>
                        <td style="vertical-align:middle;">
                            <span style="font-weight:800;color:#1d4ed8;font-size:13px;">${frappe.utils.escape_html(it.bin_location)}</span>
                            <div style="font-size:11px;color:var(--text-muted);">${frappe.utils.escape_html(it.warehouse)}</div>
                        </td>
                        <td class="text-center" style="vertical-align:middle;">${stock_badge}</td>
                        <td class="text-right" style="vertical-align:middle;font-size:15px;font-weight:800;">${it.qty_needed}</td>
                    </tr>
                `;
            }).join("");

            let html = `
                <div style="margin-bottom:12px;display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
                    <input type="text" class="form-control input-sm dpl-scan"
                           placeholder="Scan Part Barcode, Item Code, or Serial No..."
                           style="max-width:360px;font-weight:600;border-left:3px solid #16a34a;">
                    <div class="dpl-progress" style="font-weight:700;font-size:13px;color:#166534;">
                        0 / ${items.length} Picked
                    </div>
                </div>
                <table class="table table-bordered table-hover" style="margin-bottom:0;">
                    <thead>
                        <tr>
                            <th class="text-center" style="width:7%;">Pick</th>
                            <th style="width:42%;">Part Code, Description &amp; Serial No</th>
                            <th style="width:23%;">Bin / Shelf Location</th>
                            <th class="text-center" style="width:16%;">Shelf Stock</th>
                            <th class="text-right" style="width:12%;">Pick Qty</th>
                        </tr>
                    </thead>
                    <tbody>${rows_html}</tbody>
                </table>
            `;

            d.fields_dict.pick_ui.$wrapper.html(html);

            items.forEach((it, idx) => {
                d.$wrapper.find(`.pick-chk[data-idx="${idx}"]`).data("rows", it.row_names);
            });

            const update_count = () => {
                let total_pickable = d.$wrapper.find(".pick-chk:not(:disabled)").length;
                let picked = d.$wrapper.find(".pick-chk:checked").length;
                d.$wrapper.find(".dpl-progress").text(`${picked} / ${total_pickable} Available Picked`);
                d.$wrapper.find(".pick-row").each(function () {
                    let checked = $(this).find(".pick-chk").is(":checked");
                    $(this).css("background-color", checked ? "#f0fdf4" : "");
                });
            };

            d.$wrapper.on("change", ".pick-chk", update_count);
            d.$wrapper.on("change", ".dpl-serial-select", function () {
                let idx = $(this).data("idx");
                if ($(this).val()) {
                    let $chk = d.$wrapper.find(`.pick-chk[data-idx="${idx}"]`);
                    if (!$chk.prop("disabled")) $chk.prop("checked", true).trigger("change");
                }
            });
            d.$wrapper.on("click", ".pick-row", function (e) {
                if ($(e.target).is("input, select, option")) return;
                let $chk = $(this).find(".pick-chk");
                if (!$chk.prop("disabled")) {
                    $chk.prop("checked", !$chk.prop("checked")).trigger("change");
                }
            });

            d.$wrapper.find(".dpl-scan").on("keydown", function (e) {
                if (e.key === "Enter") {
                    e.preventDefault();
                    let raw = $(this).val().trim();
                    let code = raw.toLowerCase();
                    $(this).val("");
                    if (!code) return;

                    let serial_match_idx = items.findIndex((it) =>
                        (it.available_serials || []).some((sn) => (sn || "").trim().toLowerCase() === code)
                    );
                    let match_idx = serial_match_idx !== -1 ? serial_match_idx : items.findIndex((it) =>
                        (it.item_code || "").trim().toLowerCase() === code ||
                        (it.barcodes || []).some((b) => (b || "").trim().toLowerCase() === code)
                    );

                    if (match_idx === -1) {
                        frappe.utils.play_sound("error");
                        frappe.show_alert({ message: __("Part or Serial {0} is not on this pick list", [raw]), indicator: "red" }, 4);
                        return;
                    }

                    if (serial_match_idx !== -1) {
                        let matched_sn = (items[match_idx].available_serials || []).find((sn) => sn.trim().toLowerCase() === code);
                        d.$wrapper.find(`.dpl-serial-select[data-idx="${match_idx}"]`).val(matched_sn);
                    }

                    let $chk = d.$wrapper.find(`.pick-chk[data-idx="${match_idx}"]`);
                    if ($chk.prop("disabled")) {
                        frappe.utils.play_sound("error");
                        frappe.show_alert({ message: __("{0} has insufficient stock in warehouse", [items[match_idx].item_code]), indicator: "orange" }, 4);
                        return;
                    }
                    $chk.prop("checked", true).trigger("change");
                    frappe.utils.play_sound("submit");
                }
            });

            update_count();
            d.show();
            setTimeout(() => d.$wrapper.find(".dpl-scan").focus(), 200);
        }
    });
}


function render_technician_timer_bar(frm) {
    if (frm._timer_interval) {
        clearInterval(frm._timer_interval);
        frm._timer_interval = null;
    }
    $(frm.wrapper).find(".jc-timer-bar").remove();
    if (frm.is_new() || frm.doc.docstatus !== 0) return;

    let logs = frm.doc.time_logs || [];
    let running_row = logs.find((t) => t.log_status === "Running");
    let is_completed = logs.some((t) => t.log_status === "Completed");
    let is_paused = !running_row && !is_completed && logs.some((t) => t.log_status === "Paused");
    let has_unissued = (frm.doc.parts || []).some((p) => !cint(p.is_issued) && !cint(p.is_returned));
    let can_stop = ["In Progress", "Quality Control", "Ready"].includes(frm.doc.status);
    let total_clocked = flt(frm.doc.total_clocked_hours);

    let border_col = running_row ? "#dc2626" : (is_paused ? "#d97706" : (is_completed ? "#475569" : "#0284c7"));
    let status_sub = running_row
        ? `Running (${running_row.technician_user})`
        : (is_paused ? `Paused — Total Logged: ${total_clocked.toFixed(2)} hrs`
        : (is_completed ? `Completed & Locked (${total_clocked.toFixed(2)} hrs total)`
        : (has_unissued ? "Blocked: Issue all parts first" : "Ready to start")));

    let $bar = $(`
        <div class="jc-timer-bar" style="
            background: var(--fg-color);
            border: 1px solid var(--border-color);
            border-left: 4px solid ${border_col};
            border-radius: 8px;
            padding: 10px 14px;
            margin-bottom: 12px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 10px;
        ">
            <div>
                <div style="font-size:11px;text-transform:uppercase;font-weight:700;color:var(--text-muted);">
                    Technician Live Time Clock
                </div>
                <div style="font-size:15px;font-weight:800;margin-top:2px;">
                    <span class="jc-live-clock" style="font-family:monospace;font-size:17px;color:${running_row ? "#dc2626" : "var(--heading-color)"};">
                        ${running_row ? "00:00:00" : total_clocked.toFixed(2) + " hrs logged"}
                    </span>
                    <span style="font-size:12px;font-weight:600;color:var(--text-muted);margin-left:8px;">
                        ${status_sub}
                    </span>
                </div>
            </div>
            <div class="jc-timer-btns" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;"></div>
        </div>
    `);

    let $btns = $bar.find(".jc-timer-btns");

    const bind_stop_btn = () => {
        let $stop = $(`<button type="button" class="btn btn-sm btn-danger" style="font-weight:700;">⏹ Stop &amp; Log Hours</button>`).appendTo($btns);
        if (!can_stop) {
            $stop.prop("disabled", true).attr("title", "Start timer first before stopping");
        }
        $stop.on("click", () => {
            frappe.prompt(
                [{ label: __("Work Completed Notes (Optional)"), fieldname: "notes", fieldtype: "Data" }],
                (vals) => {
                    frappe.call({
                        method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.stop_job_timer",
                        args: { job_card_name: frm.doc.name, action: "Completed", notes: vals.notes },
                        callback(r) {
                            frappe.show_alert({ message: __("Job Time Completed ({0} hrs total)", [r.message.total_clocked_hours]), indicator: "green" });
                            frm.reload_doc();
                        }
                    });
                },
                __("Complete & Lock Job Time"),
                __("Stop & Lock")
            );
        });
    };

    if (is_completed) {
        $(`<span class="badge" style="background:#e2e8f0;color:#334155;padding:6px 10px;font-size:12px;">🔒 Timer Locked</span>`).appendTo($btns);
        if (frm._can_view_margin) {
            $(`<button type="button" class="btn btn-xs btn-default" style="font-weight:700;">🔓 Approve Re-Open</button>`)
                .appendTo($btns)
                .on("click", () => {
                    frappe.prompt(
                        [{ label: __("Manager Approval Reason"), fieldname: "reason", fieldtype: "Data", reqd: 1 }],
                        (vals) => {
                            frappe.call({
                                method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.approve_reopen_timer",
                                args: { job_card_name: frm.doc.name, reason: vals.reason },
                                callback() {
                                    frappe.show_alert({ message: __("Timer re-opened for technician"), indicator: "green" });
                                    frm.reload_doc();
                                }
                            });
                        },
                        __("Approve Timer Re-Open"),
                        __("Approve")
                    );
                });
        }
    } else if (running_row) {
        const start_ms = moment(running_row.start_time).valueOf();
        const tick = () => {
            let diff = Math.max(0, Math.floor((Date.now() - start_ms) / 1000));
            let h = String(Math.floor(diff / 3600)).padStart(2, "0");
            let m = String(Math.floor((diff % 3600) / 60)).padStart(2, "0");
            let s = String(diff % 60).padStart(2, "0");
            $bar.find(".jc-live-clock").text(`${h}:${m}:${s}`);
        };
        tick();
        frm._timer_interval = setInterval(tick, 1000);

        $(`<button type="button" class="btn btn-sm btn-warning" style="font-weight:700;">⏸ Pause</button>`)
            .appendTo($btns)
            .on("click", () => {
                frappe.prompt(
                    [
                        { label: __("Pause Reason"), fieldname: "notes", fieldtype: "Select", options: ["Waiting Parts", "Awaiting Customer Approval", "Lunch / Break", "End of Shift", "Other"], default: "Lunch / Break", reqd: 1 },
                        { label: __("Set Job Status to Waiting Parts"), fieldname: "set_waiting", fieldtype: "Check", default: 0 }
                    ],
                    (vals) => {
                        frappe.call({
                            method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.stop_job_timer",
                            args: { job_card_name: frm.doc.name, action: "Paused", notes: vals.notes, set_waiting_parts: vals.set_waiting },
                            callback(r) {
                                frappe.show_alert({ message: __("Paused ({0} hrs logged)", [r.message.session_hours]), indicator: "orange" });
                                frm.reload_doc();
                            }
                        });
                    },
                    __("Pause Technician Timer"),
                    __("Pause")
                );
            });

        bind_stop_btn();
    } else if (is_paused) {
        $(`<button type="button" class="btn btn-sm btn-success" style="font-weight:700;">▶ Resume Timer</button>`)
            .appendTo($btns)
            .on("click", () => {
                frappe.call({
                    method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.start_job_timer",
                    args: { job_card_name: frm.doc.name },
                    callback() {
                        frappe.show_alert({ message: __("Timer resumed"), indicator: "green" });
                        frm.reload_doc();
                    }
                });
            });
        bind_stop_btn();
    } else {
        let $start = $(`<button type="button" class="btn btn-sm btn-success" style="font-weight:700;">▶ Start Job Timer</button>`).appendTo($btns);
        if (has_unissued) {
            $start.prop("disabled", true).text("⏳ Issue Parts to Start Timer");
        }
        $start.on("click", () => {
            frappe.call({
                method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.start_job_timer",
                args: { job_card_name: frm.doc.name },
                callback() {
                    frappe.show_alert({ message: __("Job timer started"), indicator: "green" });
                    frm.reload_doc();
                }
            });
        });
    }

    $(frm.fields_dict.job_type.$wrapper).closest(".form-section").before($bar);
}

function apply_jc_header_visibility(frm) {
    frappe.db.get_doc("Workshop Settings").then((ws) => {
        if (cint(ws.show_jc_profit_banner) === 0) {
            $(frm.wrapper).find("div").filter(function () {
                return $(this).children().length > 0 && $(this).text().includes("TOTAL COST") && $(this).text().includes("NET GROSS PROFIT");
            }).last().remove();
        }
        if (cint(ws.show_jc_timer_bar) === 0) {
            if (frm._timer_interval) {
                clearInterval(frm._timer_interval);
                frm._timer_interval = null;
            }
            $(frm.wrapper).find(".jc-timer-bar").remove();
        }
        if (cint(ws.show_jc_vehicle_card) === 0) {
            $(frm.wrapper).find("div").filter(function () {
                return $(this).children().length > 0 && $(this).text().includes("Recorded Odometer:") && $(this).text().includes("Past Visits:");
            }).last().remove();
        }
    });
}
