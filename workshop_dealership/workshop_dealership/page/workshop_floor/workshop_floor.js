frappe.pages["workshop-floor"].on_page_load = function (wrapper) {
    let page = frappe.ui.make_app_page({
        parent: wrapper,
        title: __("Workshop Mobile Floor"),
        single_column: true
    });

    page.current_filter = "Active";
    page.active_job = null;
    page.active_subtab = "parts";

    let $root = $(`<div style="padding:10px;max-width:680px;margin:0 auto;"></div>`).appendTo(page.main);

    const status_colors = {
        "Check-In": "#2563eb", "Waiting Quote Approval": "#7c3aed",
        "In Progress": "#16a34a",
        "Waiting Parts": "#d97706",
        "Quality Control": "#7c3aed",
        "Ready": "#0d9488"
    };

    const open_mobile_new_job = () => {
        let d = new frappe.ui.Dialog({
            title: __("New Workshop Job Card"),
            fields: [
                {
                    label: __("Job Type"),
                    fieldname: "job_type",
                    fieldtype: "Select",
                    options: ["Customer Service / Repair", "Insurance / Panel Claim", "Dealership Vehicle Recon", "Warranty"],
                    default: "Customer Service / Repair",
                    reqd: 1
                },
                {
                    label: __("Register New Walk-In Vehicle"),
                    fieldname: "is_new_vehicle",
                    fieldtype: "Check",
                    default: 0
                },
                {
                    label: __("Select Existing Vehicle (Reg / VIN)"),
                    fieldname: "vehicle",
                    fieldtype: "Link",
                    options: "Vehicle Unit",
                    depends_on: "eval:!doc.is_new_vehicle",
                    onchange() {
                        let v = d.get_value("vehicle");
                        if (!v) return;
                        frappe.call({
                            method: "workshop_dealership.workshop_dealership.page.workshop_floor.workshop_floor.mobile_get_vehicle_defaults",
                            args: { vehicle: v },
                            callback(r) {
                                if (r.message) {
                                    if (r.message.customer) d.set_value("customer", r.message.customer);
                                    if (r.message.current_odometer) d.set_value("odometer_in", r.message.current_odometer);
                                }
                            }
                        });
                    }
                },
                {
                    label: __("VIN / Chassis Number"),
                    fieldname: "new_vin",
                    fieldtype: "Data",
                    depends_on: "eval:doc.is_new_vehicle",
                    mandatory_depends_on: "eval:doc.is_new_vehicle"
                },
                {
                    label: __("Registration Number (Optional — Leave Blank if Unregistered)"),
                    fieldname: "new_reg_no",
                    fieldtype: "Data",
                    depends_on: "eval:doc.is_new_vehicle"
                },
                {
                    label: __("Make (e.g. Toyota)"),
                    fieldname: "new_make",
                    fieldtype: "Data",
                    depends_on: "eval:doc.is_new_vehicle"
                },
                {
                    label: __("Model (e.g. Hilux 2.8 GD-6)"),
                    fieldname: "new_model",
                    fieldtype: "Data",
                    depends_on: "eval:doc.is_new_vehicle"
                },
                {
                    label: __("Customer"),
                    fieldname: "customer",
                    fieldtype: "Link",
                    options: "Customer",
                    depends_on: "eval:doc.job_type!='Dealership Vehicle Recon'"
                },
                {
                    label: __("Odometer In (km)"),
                    fieldname: "odometer_in",
                    fieldtype: "Float"
                },
                {
                    label: __("Customer Fault / Service Request"),
                    fieldname: "customer_complaint",
                    fieldtype: "Small Text"
                }
            ],
            primary_action_label: __("Create & Open Job Card"),
            primary_action(vals) {
                frappe.call({
                    method: "workshop_dealership.workshop_dealership.page.workshop_floor.workshop_floor.mobile_create_job_card",
                    args: {
                        job_type: vals.job_type,
                        vehicle: vals.is_new_vehicle ? null : vals.vehicle,
                        new_vin: vals.new_vin,
                        new_reg_no: vals.new_reg_no,
                        new_make: vals.new_make,
                        new_model: vals.new_model,
                        customer: vals.customer,
                        odometer_in: vals.odometer_in,
                        customer_complaint: vals.customer_complaint
                    },
                    callback(r) {
                        if (r.message) {
                            d.hide();
                            frappe.show_alert({ message: __("Created {0}", [r.message.name]), indicator: "green" });
                            page.active_subtab = "parts";
                            render_job_workspace(r.message);
                        }
                    }
                });
            }
        });
        d.show();
    };


    const render_list_view = () => {
        page.active_job = null;
        page.set_title(__("Workshop Mobile Floor"));
        page.set_primary_action(__("+ New Job"), () => open_mobile_new_job());

        $root.html(`
            <div style="display:flex;gap:8px;margin-bottom:10px;flex-wrap:wrap;">
                <input type="text" class="form-control wf-search" value="${frappe.utils.escape_html(page.current_search || "")}"
                       placeholder="Search Reg No, Make/Model, Job Card (JC-...), or Customer..."
                       style="flex:2;min-width:210px;height:40px;font-size:14px;border-radius:9px;">
                <select class="form-control wf-bay-tech" style="flex:1;min-width:155px;height:40px;font-size:13.5px;border-radius:9px;">
                    <option value="">All Bays / Techs</option>
                </select>
                <button type="button" class="btn btn-default wf-clear-search" style="height:40px;font-weight:700;display:${(page.current_search || page.current_bay_tech) ? "inline-block" : "none"};">Clear</button>
            </div>
            <div class="wf-tabs" style="display:flex;gap:6px;overflow-x:auto;padding-bottom:10px;margin-bottom:10px;">
                ${["Active", "Check-In", "Waiting Quote Approval", "In Progress", "Waiting Parts", "Quality Control", "Ready"].map((st) => `
                    <button class="btn btn-sm ${page.current_filter === st ? "btn-primary" : "btn-default"} wf-tab"
                            data-status="${st}" style="height:36px;font-weight:700;white-space:nowrap;">
                        ${st === "Active" ? "All Open" : st} <span class="wf-tab-cnt" data-cnt-for="${st}" style="opacity:0.85;"></span>
                    </button>
                `).join("")}
            </div>
            <div class="wf-list"><div class="text-center text-muted" style="padding:30px;">Loading vehicles...</div></div>
        `);

        const apply_floor_search = () => {
            const q = (page.current_search || "").trim().toLowerCase();
            const bt = (page.current_bay_tech || "").trim();
            $root.find(".wf-clear-search").toggle(Boolean(q || bt));
            let visible = 0;
            $root.find(".wf-job-card").each(function () {
                const hay = ($(this).attr("data-search") || "").toLowerCase();
                const bay = ($(this).attr("data-bay") || "").trim();
                const tech = ($(this).attr("data-tech") || "").trim();
                const match_q = !q || hay.includes(q);
                const match_bt = !bt || (bt.startsWith("bay:") ? bay === bt.slice(4) : tech === bt.slice(5));
                const match = match_q && match_bt;
                $(this).toggle(match);
                if (match) visible++;
            });
            $root.find(".wf-no-match").remove();
            if ((q || bt) && visible === 0 && $root.find(".wf-job-card").length > 0) {
                $root.find(".wf-list").append(`<div class="wf-no-match text-center text-muted" style="padding:30px;">No vehicles matched the current filter.</div>`);
            }
        };

        $root.off("input", ".wf-search").on("input", ".wf-search", function () {
            page.current_search = $(this).val() || "";
            apply_floor_search();
        });

        $root.off("change", ".wf-bay-tech").on("change", ".wf-bay-tech", function () {
            page.current_bay_tech = $(this).val() || "";
            apply_floor_search();
        });

        $root.off("click", ".wf-clear-search").on("click", ".wf-clear-search", function () {
            page.current_search = "";
            page.current_bay_tech = "";
            $root.find(".wf-search").val("");
            $root.find(".wf-bay-tech").val("");
            apply_floor_search();
        });

        $root.off("click", ".wf-assign-bt").on("click", ".wf-assign-bt", function () {
            const jc_name = $(this).attr("data-jc");
            const reg_no = $(this).attr("data-reg") || jc_name;
            const cur_bay = $(this).attr("data-bay") || "";
            const cur_tech = $(this).attr("data-tech") || "";

            frappe.call({
                method: "workshop_dealership.workshop_dealership.page.workshop_floor.workshop_floor.get_bay_tech_meta",
                callback(rm) {
                    const m = rm.message || {};
                    const fields = [];
                    if (m.has_bay) {
                        const bf = {
                            label: __("Service Bay"),
                            fieldname: "bay_number",
                            fieldtype: ["Link", "Select", "Data"].includes(m.bay_fieldtype) ? m.bay_fieldtype : "Data",
                            default: cur_bay,
                        };
                        if (m.bay_options) bf.options = m.bay_options;
                        fields.push(bf);
                    }
                    if (m.tech_fieldname) {
                        const tf = {
                            label: __("Assigned Technician"),
                            fieldname: "technician",
                            fieldtype: ["Link", "Select", "Data"].includes(m.tech_fieldtype) ? m.tech_fieldtype : "Data",
                            default: cur_tech,
                        };
                        if (m.tech_options) tf.options = m.tech_options;
                        fields.push(tf);
                    }
                    if (!fields.length) {
                        frappe.msgprint(__("No Bay or Technician fields found on Workshop Job Card."));
                        return;
                    }

                    frappe.prompt(
                        fields,
                        (vals) => {
                            frappe.call({
                                method: "workshop_dealership.workshop_dealership.page.workshop_floor.workshop_floor.assign_mobile_bay_tech",
                                args: {
                                    job_card_name: jc_name,
                                    bay_number: vals.bay_number || "",
                                    technician: vals.technician || "",
                                },
                                freeze: true,
                                freeze_message: __("Updating Bay & Technician..."),
                                callback() {
                                    frappe.show_alert({ message: __("Updated Bay / Tech for {0}", [reg_no]), indicator: "green" });
                                    render_list_view();
                                },
                            });
                        },
                        __("Assign Bay & Technician — {0}", [reg_no]),
                        __("Save Assignment")
                    );
                },
            });
        });

        if (page.floor_ticker) {
            clearInterval(page.floor_ticker);
        }
        const update_floor_clocks = () => {
            const now_ms = Date.now();
            $root.find(".wf-live-clock").each(function () {
                const raw = $(this).attr("data-start");
                if (!raw) return;
                const started_ms = frappe.datetime.str_to_obj(raw).getTime();
                const diff_sec = Math.max(0, Math.floor((now_ms - started_ms) / 1000));
                const hrs = String(Math.floor(diff_sec / 3600)).padStart(2, "0");
                const mins = String(Math.floor((diff_sec % 3600) / 60)).padStart(2, "0");
                const secs = String(diff_sec % 60).padStart(2, "0");
                $(this).text(`${hrs}:${mins}:${secs}`);
            });
        };
        page.floor_ticker = setInterval(update_floor_clocks, 1000);

        $root.off("click", ".wf-card-start").on("click", ".wf-card-start", function () {
            const jc_name = $(this).attr("data-jc");
            frappe.call({
                method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.start_job_timer",
                args: { job_card_name: jc_name },
                callback(r) {
                    if (!r.exc) {
                        frappe.utils.play_sound("submit");
                        frappe.show_alert({ message: __("Timer started on {0}!", [jc_name]), indicator: "green" });
                        render_list_view();
                    }
                }
            });
        });

        $root.off("click", ".wf-card-pause").on("click", ".wf-card-pause", function () {
            const jc_name = $(this).attr("data-jc");
            frappe.prompt(
                [{ label: __("Pause Reason"), fieldname: "notes", fieldtype: "Select", options: ["Lunch / Break", "Waiting Parts", "Awaiting Approval", "End of Shift", "Other"], default: "Lunch / Break", reqd: 1 }],
                (vals) => {
                    frappe.call({
                        method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.stop_job_timer",
                        args: { job_card_name: jc_name, action: "Paused", notes: vals.notes },
                        callback(r) {
                            if (!r.exc) {
                                frappe.show_alert({ message: __("Paused ({0} hrs logged)", [r.message.session_hours]), indicator: "orange" });
                                render_list_view();
                            }
                        }
                    });
                },
                __("Pause Timer — {0}", [jc_name]),
                __("Pause")
            );
        });

        $root.off("click", ".wf-card-stop").on("click", ".wf-card-stop", function () {
            const jc_name = $(this).attr("data-jc");
            frappe.prompt(
                [{ label: __("Work Completed Notes (Optional)"), fieldname: "notes", fieldtype: "Data" }],
                (vals) => {
                    frappe.call({
                        method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.stop_job_timer",
                        args: { job_card_name: jc_name, action: "Completed", notes: vals.notes || "" },
                        callback(r) {
                            if (!r.exc) {
                                frappe.show_alert({ message: __("Completed & Locked ({0} hrs total)", [r.message.total_clocked_hours]), indicator: "green" });
                                render_list_view();
                            }
                        }
                    });
                },
                __("Complete Technician Work — {0}", [jc_name]),
                __("Complete")
            );
        });

        $root.off("click", ".wf-tab").on("click", ".wf-tab", function () {
            const next_status = $(this).attr("data-status") || "Active";
            if (page.current_filter === next_status) return;
            page.current_filter = next_status;
            render_list_view();
        });

        frappe.call({
            method: "workshop_dealership.workshop_dealership.page.workshop_floor.workshop_floor.get_mobile_status_counts",
            callback(rc) {
                const counts = rc.message || {};
                $root.find(".wf-tab-cnt").each(function () {
                    const st = $(this).attr("data-cnt-for");
                    $(this).text(`(${counts[st] || 0})`);
                });
            }
        });

        frappe.call({
            method: "workshop_dealership.workshop_dealership.page.workshop_floor.workshop_floor.get_mobile_jobs",
            args: { status_filter: page.current_filter },
            callback(r) {
                let jobs = r.message || [];
                if (!jobs.length) {
                    $root.find(".wf-list").html(`<div class="text-center text-muted" style="padding:40px;">No vehicles in this status.</div>`);
                    return;
                }
                let html = jobs.map((j) => {
                    let color = status_colors[j.status] || "#475569";
                    let pick_badge = j.unissued_count > 0
                        ? `<span class="badge" style="background:#fef3c7;color:#92400e;">${j.unissued_count} To Pick</span>`
                        : `<span class="badge" style="background:#dcfce7;color:#166534;">Parts Ready (${j.total_parts})</span>`;

                    const tech_val = (j.technician || j.assigned_technician || "").trim();
                    const bay_val = (j.bay_number && j.bay_number !== "-") ? String(j.bay_number).trim() : "";
                    const search_blob = frappe.utils.escape_html([j.reg_no, j.car_label, j.name, j.customer_name, j.job_type, bay_val, tech_val].filter(Boolean).join(" "));
                    return `
                        <div class="wf-job-card" data-search="${search_blob}" data-bay="${frappe.utils.escape_html(bay_val)}" data-tech="${frappe.utils.escape_html(tech_val)}" style="background:var(--fg-color);border:1px solid var(--border-color);border-left:5px solid ${color};border-radius:10px;padding:14px;margin-bottom:12px;">
                            <div style="display:flex;justify-content:space-between;align-items:flex-start;">
                                <div>
                                    <div style="font-size:18px;font-weight:800;">${frappe.utils.escape_html(j.reg_no)}</div>
                                    <div style="font-size:13px;color:var(--text-muted);font-weight:600;">${frappe.utils.escape_html(j.car_label || j.job_type)}</div>
                                </div>
                                <span class="badge" style="background:${color};color:#fff;padding:4px 8px;">${j.status}</span>
                            </div>
                            <div style="margin-top:8px;font-size:12px;display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;">
                                <span><b>${frappe.utils.escape_html(j.customer_name || "Internal Stock")}</b></span>
                                <span>${j.name} &nbsp;|&nbsp; ${pick_badge}</span>
                            </div>
                            ${(bay_val || tech_val) ? `
                            <div style="margin-top:6px;display:flex;flex-wrap:wrap;gap:6px;">
                                ${bay_val ? `<span class="badge" style="background:#e0f2fe;color:#075985;border:1px solid #bae6fd;font-weight:700;">Bay: ${frappe.utils.escape_html(bay_val)}</span>` : ""}
                                ${tech_val ? `<span class="badge" style="background:#f3e8ff;color:#6b21a8;border:1px solid #e9d5ff;font-weight:700;">Tech: ${frappe.utils.escape_html(tech_val)}</span>` : ""}
                            </div>` : ""}
                            <div style="margin-top:10px;padding:8px 10px;border-radius:8px;background:${j.active_timer_start ? "#ecfdf5" : (j.timer_status === "Paused" ? "#fffbeb" : "#f8fafc")};border:1px solid ${j.active_timer_start ? "#6ee7b7" : (j.timer_status === "Paused" ? "#fcd34d" : "#e2e8f0")};display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                                <div style="font-size:12px;font-weight:700;color:${j.active_timer_start ? "#065f46" : (j.timer_status === "Paused" ? "#92400e" : "#475569")};">
                                    ${j.active_timer_start
                                        ? `<span>&#9201; LIVE: <b class="wf-live-clock" data-start="${frappe.utils.escape_html(j.active_timer_start)}" style="font-family:monospace;font-size:13.5px;color:#047857;">00:00:00</b></span>`
                                        : (j.timer_status === "Paused"
                                            ? `<span>&#10074;&#10074; PAUSED${j.pause_reason ? ` (${frappe.utils.escape_html(j.pause_reason)})` : ""} &bull; Clocked: <b>${j.total_clocked_hours || 0} hrs</b></span>`
                                            : `<span>&#9201; Clocked: <b>${j.total_clocked_hours || 0} hrs</b></span>`)
                                    }
                                </div>
                                <div style="display:flex;gap:6px;">
                                    ${j.active_timer_start
                                        ? `<button class="btn btn-xs btn-warning wf-card-pause" data-jc="${j.name}" style="height:30px;font-weight:700;padding:0 10px;">&#10074;&#10074; Pause</button>
                                           <button class="btn btn-xs btn-success wf-card-stop" data-jc="${j.name}" style="height:30px;font-weight:700;padding:0 10px;">&#10003; Done</button>`
                                        : `<button class="btn btn-xs btn-success wf-card-start" data-jc="${j.name}" style="height:30px;font-weight:700;padding:0 12px;">&#9654; ${j.timer_status === "Paused" ? "Resume Work" : "Start Work"}</button>`
                                    }
                                </div>
                            </div>
                            <div style="margin-top:10px;display:grid;grid-template-columns:1.35fr 1fr 0.85fr;gap:6px;">
                                <button class="btn btn-sm btn-primary wf-open-mobile" data-jc="${j.name}" style="height:40px;font-weight:700;padding:0 8px;">Manage Parts &amp; Work</button>
                                <button class="btn btn-sm btn-default wf-assign-bt" data-jc="${j.name}" data-reg="${frappe.utils.escape_html(j.reg_no)}" data-bay="${frappe.utils.escape_html(bay_val)}" data-tech="${frappe.utils.escape_html(tech_val)}" style="height:40px;font-weight:700;padding:0 6px;">Bay / Tech</button>
                                <button class="btn btn-sm btn-default wf-status" data-jc="${j.name}" data-cur="${j.status}" style="height:40px;font-weight:700;padding:0 6px;">Status</button>
                            </div>
                        </div>
                    `;
                }).join("");
                $root.find(".wf-list").html(html);

                const bays = [...new Set(jobs.map((j) => (j.bay_number && j.bay_number !== "-") ? String(j.bay_number).trim() : "").filter(Boolean))].sort();
                const techs = [...new Set(jobs.map((j) => (j.technician || j.assigned_technician || "").trim()).filter(Boolean))].sort();
                let opts = `<option value="">All Bays / Techs</option>`;
                if (bays.length) {
                    opts += `<optgroup label="Service Bays">` + bays.map((b) => `<option value="bay:${frappe.utils.escape_html(b)}">Bay: ${frappe.utils.escape_html(b)}</option>`).join("") + `</optgroup>`;
                }
                if (techs.length) {
                    opts += `<optgroup label="Technicians">` + techs.map((t) => `<option value="tech:${frappe.utils.escape_html(t)}">Tech: ${frappe.utils.escape_html(t)}</option>`).join("") + `</optgroup>`;
                }
                const $sel = $root.find(".wf-bay-tech").html(opts);
                if (page.current_bay_tech && $sel.find(`option[value="${CSS.escape(page.current_bay_tech)}"]`).length) {
                    $sel.val(page.current_bay_tech);
                } else {
                    page.current_bay_tech = "";
                }

                apply_floor_search();
                update_floor_clocks();
            }
        });
    };

    const render_job_workspace = (job) => {
        page.active_job = job;
        page.set_title(`${job.reg_no} (${job.name})`);
        page.set_primary_action(__("← Back to Floor"), () => render_list_view());

        let color = status_colors[job.status] || "#475569";

        let parts_cards = (job.parts || []).map((p) => {
            let badge = p.is_issued
                ? `<span class="badge" style="background:#dcfce7;color:#166534;">ISSUED</span>`
                : (p.mr_ref
                    ? `<span class="badge" style="background:#fef3c7;color:#92400e;">ON ORDER (${p.mr_ref})</span>`
                    : `<span class="badge" style="background:#dbeafe;color:#1e40af;">TO ISSUE</span>`);

            let controls = p.is_issued
                ? `<div style="font-size:15px;font-weight:800;">Qty: ${p.qty}</div>`
                : `
                    <div style="display:flex;align-items:center;gap:8px;">
                        <button class="btn btn-sm btn-default m-part-step" data-row="${p.name}" data-delta="-1" style="width:36px;height:36px;font-weight:800;font-size:16px;">-</button>
                        <span style="font-size:16px;font-weight:800;min-width:28px;text-align:center;">${p.qty}</span>
                        <button class="btn btn-sm btn-default m-part-step" data-row="${p.name}" data-delta="1" style="width:36px;height:36px;font-weight:800;font-size:16px;">+</button>
                    </div>
                `;

            return `
                <div style="background:var(--fg-color);border:1px solid var(--border-color);border-radius:8px;padding:12px;margin-bottom:10px;display:flex;justify-content:space-between;align-items:center;gap:10px;">
                    <div style="flex:1;">
                        <div style="font-weight:700;font-size:14px;">${frappe.utils.escape_html(p.item_name || p.item_code)}</div>
                        <div style="font-size:11px;color:#1d4ed8;font-weight:700;margin-top:2px;">Bin: ${frappe.utils.escape_html(p.bin_location)}</div>
                        <div style="margin-top:4px;">${badge}</div>
                    </div>
                    <div>${controls}</div>
                </div>
            `;
        }).join("") || `<div class="text-center text-muted" style="padding:24px;">No parts added yet.</div>`;

        let labour_cards = (job.labour || []).map((l) => `
            <div style="background:var(--fg-color);border:1px solid var(--border-color);border-radius:8px;padding:12px;margin-bottom:10px;display:flex;justify-content:space-between;align-items:center;gap:10px;">
                <div style="flex:1;">
                    <div style="font-weight:700;font-size:14px;">${frappe.utils.escape_html(l.description)}</div>
                    <div style="font-size:12px;color:var(--text-muted);margin-top:2px;">R ${format_number(l.hourly_rate, null, 2)} / hr</div>
                </div>
                <div style="display:flex;align-items:center;gap:8px;">
                    <button class="btn btn-sm btn-default m-lab-step" data-row="${l.name}" data-delta="-0.5" style="width:36px;height:36px;font-weight:800;">-</button>
                    <span style="font-size:15px;font-weight:800;min-width:44px;text-align:center;">${l.hours}h</span>
                    <button class="btn btn-sm btn-default m-lab-step" data-row="${l.name}" data-delta="0.5" style="width:36px;height:36px;font-weight:800;">+</button>
                </div>
            </div>
        `).join("") || `<div class="text-center text-muted" style="padding:24px;">No labour tasks logged yet.</div>`;

        let buyout_cards = (job.buyouts || []).map((b) => `
            <div style="background:var(--fg-color);border:1px solid var(--border-color);border-radius:8px;padding:12px;margin-bottom:10px;">
                <div style="display:flex;justify-content:space-between;align-items:flex-start;">
                    <div style="font-weight:700;font-size:14px;">${frappe.utils.escape_html(b.description)}</div>
                    <div style="font-weight:800;font-size:14px;">R ${format_number(b.sell_price, null, 2)}</div>
                </div>
                <div style="font-size:12px;color:var(--text-muted);margin-top:4px;">
                    Supplier: <b>${frappe.utils.escape_html(b.supplier)}</b>
                    ${b.po_ref ? ` &nbsp;|&nbsp; <span class="badge" style="background:#dcfce7;color:#166534;">PO: ${b.po_ref}</span>` : ` &nbsp;|&nbsp; <span class="badge" style="background:#fef3c7;color:#92400e;">Not Posted</span>`}
                </div>
            </div>
        `).join("") || `<div class="text-center text-muted" style="padding:24px;">No buyouts or sublets added.</div>`;

        let active_body = "";
        if (page.active_subtab === "parts") {
            active_body = `
                <div style="display:flex;gap:8px;margin-bottom:12px;">
                    <input type="text" class="form-control m-scan-input" placeholder="Scan Barcode or Enter Part Code..." style="height:44px;font-size:15px;font-weight:600;border-left:3px solid #2563eb;">
                    <button class="btn btn-primary m-add-part-btn" style="height:44px;font-weight:700;white-space:nowrap;">+ Part</button>
                    <button class="btn btn-default m-add-pkg-btn" style="height:44px;font-weight:700;white-space:nowrap;">+ Pkg</button>
                </div>
                ${parts_cards}
            `;
        } else if (page.active_subtab === "labour") {
            active_body = `
                <button class="btn btn-primary btn-block m-add-lab-btn" style="height:44px;font-weight:700;margin-bottom:12px;">+ Add Labour Task</button>
                ${labour_cards}
            `;
        } else {
            active_body = `
                <button class="btn btn-primary btn-block m-add-buyout-btn" style="height:44px;font-weight:700;margin-bottom:12px;">+ Add Buyout / Sublet</button>
                ${buyout_cards}
            `;
        }

        $root.html(`
            <div style="background:var(--fg-color);border:1px solid var(--border-color);border-left:5px solid ${color};border-radius:10px;padding:12px;margin-bottom:12px;">
                <div style="display:flex;justify-content:space-between;align-items:center;">
                    <div>
                        <div style="font-weight:800;font-size:16px;">${frappe.utils.escape_html(job.reg_no)} • ${frappe.utils.escape_html(job.car_label)}</div>
                        <div style="font-size:12px;color:var(--text-muted);">${frappe.utils.escape_html(job.customer_name)}</div>
                    </div>
                    <button class="btn btn-xs wf-status" data-jc="${job.name}" data-cur="${job.status}" style="background:${color};color:#fff;font-weight:700;padding:6px 10px;">${job.status} ▾</button>
                </div>
                <div style="margin-top:10px;padding-top:8px;border-top:1px dashed var(--border-color);display:flex;gap:8px;">
                    ${job.timer_state === "Completed"
                        ? `<span class="badge" style="background:#e2e8f0;color:#334155;padding:6px 10px;width:100%;text-align:center;">🔒 Time Locked (${flt(job.total_clocked_hours).toFixed(2)}h)</span>`
                        : job.timer_state === "Running"
                        ? `<button class="btn btn-xs btn-warning m-timer-pause" style="flex:1;height:36px;font-weight:700;">⏸ Pause</button> <button class="btn btn-xs btn-danger m-timer-stop" ${["Quality Control", "Ready"].includes(job.status) ? "" : "disabled"} style="flex:1;height:36px;font-weight:700;">⏹ Stop</button>`
                        : job.timer_state === "Paused"
                        ? `<button class="btn btn-xs btn-success m-timer-start" style="flex:1;height:36px;font-weight:700;">▶ Resume</button> <button class="btn btn-xs btn-danger m-timer-stop" ${["Quality Control", "Ready"].includes(job.status) ? "" : "disabled"} style="flex:1;height:36px;font-weight:700;">⏹ Stop</button>`
                        : `<button class="btn btn-xs btn-success m-timer-start" ${job.has_unissued ? "disabled" : ""} style="flex:1;height:36px;font-weight:700;">${job.has_unissued ? "⏳ Issue Parts First" : "▶ Start Timer"}</button>`
                    }
                </div>
            </div>
            <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:6px;margin-bottom:12px;">
                <button class="btn btn-sm ${page.active_subtab === "parts" ? "btn-primary" : "btn-default"} m-subtab" data-tab="parts" style="height:40px;font-weight:700;">Parts (${job.parts.length})</button>
                <button class="btn btn-sm ${page.active_subtab === "labour" ? "btn-primary" : "btn-default"} m-subtab" data-tab="labour" style="height:40px;font-weight:700;">Labour (${job.labour.length})</button>
                <button class="btn btn-sm ${page.active_subtab === "buyouts" ? "btn-primary" : "btn-default"} m-subtab" data-tab="buyouts" style="height:40px;font-weight:700;">Buyouts (${job.buyouts.length})</button>
            </div>
            <div>${active_body}</div>
            <div style="margin-top:16px;padding-top:12px;border-top:1px solid var(--border-color);display:flex;justify-content:space-between;align-items:center;">
                <div style="display:flex;gap:6px;">
                    <a href="/desk/workshop-job-card/${job.name}" class="btn btn-sm btn-default" style="font-weight:700;">Desktop</a>
                    <button class="btn btn-sm btn-success m-wa-btn" style="font-weight:700;">WhatsApp</button>
                </div>
                <div style="font-size:16px;font-weight:800;">Total: R ${format_number(job.grand_total, null, 2)}</div>
            </div>
        `);
    };

    const open_job_details = (jc_name) => {
        frappe.call({
            method: "workshop_dealership.workshop_dealership.page.workshop_floor.workshop_floor.get_mobile_job_details",
            args: { job_card_name: jc_name },
            callback(r) {
                if (r.message) render_job_workspace(r.message);
            }
        });
    };

    $root.on("click", ".wf-tab", function () {
        page.current_filter = $(this).data("status");
    

    $root.on("click", ".m-add-pkg-btn", function () {
        frappe.prompt(
            [{
                label: __("Select Service Package"),
                fieldname: "package_name",
                fieldtype: "Link",
                options: "Workshop Service Package",
                reqd: 1,
                get_query() { return { filters: { is_active: 1 } }; }
            }],
            (vals) => {
                frappe.call({
                    method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.apply_service_package",
                    args: { job_card_name: page.active_job.name, package_name: vals.package_name },
                    callback() {
                        frappe.show_alert({ message: __("Service Package loaded!"), indicator: "green" });
                        open_job_details(page.active_job.name);
                    }
                });
            },
            __("Load Service Package"),
            __("Load")
        );
    });

    $root.on("click", ".m-timer-start", function () {
        if (!page.active_job) return;
        frappe.call({
            method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.start_job_timer",
            args: { job_card_name: page.active_job.name },
            callback(r) {
                if (!r.exc) {
                    frappe.utils.play_sound("submit");
                    frappe.show_alert({ message: __("Timer started!"), indicator: "green" });
                    open_job_details(page.active_job.name);
                }
            }
        });
    });

    $root.on("click", ".m-timer-pause", function () {
        if (!page.active_job) return;
        frappe.prompt(
            [{ label: __("Pause Reason"), fieldname: "notes", fieldtype: "Select", options: ["Lunch / Break", "Waiting Parts", "Awaiting Approval", "End of Shift", "Other"], default: "Lunch / Break", reqd: 1 }],
            (vals) => {
                frappe.call({
                    method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.stop_job_timer",
                    args: { job_card_name: page.active_job.name, action: "Paused", notes: vals.notes },
                    callback(r) {
                        if (!r.exc) {
                            frappe.show_alert({ message: __("Paused ({0} hrs logged)", [r.message.session_hours]), indicator: "orange" });
                            open_job_details(page.active_job.name);
                        }
                    }
                });
            },
            __("Pause Timer"),
            __("Pause")
        );
    });

    $root.on("click", ".m-timer-stop", function () {
        if (!page.active_job) return;
        frappe.prompt(
            [{ label: __("Work Completed Notes (Optional)"), fieldname: "notes", fieldtype: "Data" }],
            (vals) => {
                frappe.call({
                    method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.stop_job_timer",
                    args: { job_card_name: page.active_job.name, action: "Completed", notes: vals.notes },
                    callback(r) {
                        if (!r.exc) {
                            frappe.show_alert({ message: __("Completed & Locked ({0} hrs total)", [r.message.total_clocked_hours]), indicator: "green" });
                            open_job_details(page.active_job.name);
                        }
                    }
                });
            },
            __("Complete & Lock Job Time"),
            __("Stop & Lock")
        );
    });

    $root.on("click", ".m-timer-start", function () {
        if (!page.active_job) return;
        frappe.call({
            method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.start_job_timer",
            args: { job_card_name: page.active_job.name },
            callback(r) {
                if (!r.exc) {
                    frappe.utils.play_sound("submit");
                    frappe.show_alert({ message: __("Timer started!"), indicator: "green" });
                    open_job_details(page.active_job.name);
                }
            }
        });
    });

    $root.on("click", ".m-timer-pause", function () {
        if (!page.active_job) return;
        frappe.prompt(
            [{ label: __("Pause Reason"), fieldname: "notes", fieldtype: "Select", options: ["Lunch / Break", "Waiting Parts", "Awaiting Approval", "End of Shift", "Other"], default: "Lunch / Break", reqd: 1 }],
            (vals) => {
                frappe.call({
                    method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.stop_job_timer",
                    args: { job_card_name: page.active_job.name, action: "Paused", notes: vals.notes },
                    callback(r) {
                        if (!r.exc) {
                            frappe.show_alert({ message: __("Paused ({0} hrs logged)", [r.message.session_hours]), indicator: "orange" });
                            open_job_details(page.active_job.name);
                        }
                    }
                });
            },
            __("Pause Timer"),
            __("Pause")
        );
    });

    $root.on("click", ".m-timer-stop", function () {
        if (!page.active_job) return;
        frappe.prompt(
            [{ label: __("Work Completed Notes (Optional)"), fieldname: "notes", fieldtype: "Data" }],
            (vals) => {
                frappe.call({
                    method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.stop_job_timer",
                    args: { job_card_name: page.active_job.name, action: "Completed", notes: vals.notes },
                    callback(r) {
                        if (!r.exc) {
                            frappe.show_alert({ message: __("Completed & Locked ({0} hrs total)", [r.message.total_clocked_hours]), indicator: "green" });
                            open_job_details(page.active_job.name);
                        }
                    }
                });
            },
            __("Complete & Lock Job Time"),
            __("Stop & Lock")
        );
    });
    });


    $root.on("click", ".m-wa-btn", function () {
        if (!page.active_job) return;
        frappe.call({
            method: "workshop_dealership.whatsapp_service.get_whatsapp_message_payload",
            args: { job_card_name: page.active_job.name },
            callback(r) {
                let d = r.message;
                if (!d) return;
                let dlg = new frappe.ui.Dialog({
                    title: __("WhatsApp — {0}", [d.customer_name]),
                    fields: [
                        { label: __("Customer Mobile (27 Format)"), fieldname: "phone", fieldtype: "Data", default: d.phone_27, reqd: 1 },
                        { label: __("Message"), fieldname: "msg", fieldtype: "Small Text", default: d.message, reqd: 1 }
                    ],
                    primary_action_label: __("Open WhatsApp App"),
                    primary_action(vals) {
                        let clean_num = (vals.phone || "").replace(/\D/g, "");
                        if (!clean_num) {
                            frappe.msgprint(__("Please enter a valid mobile number."));
                            return;
                        }
                        let url = "https://wa.me/" + String.fromCharCode(47) + clean_num + "?text=" + encodeURIComponent(vals.msg);
                        dlg.hide();
                        window.location.href = url;
                    }
                });
                dlg.show();
            }
        });
    });



    $root.on("click", ".wf-open-mobile", function () {
        page.active_subtab = "parts";
        open_job_details($(this).data("jc"));
    });

    $root.on("click", ".m-subtab", function () {
        page.active_subtab = $(this).data("tab");
        render_job_workspace(page.active_job);
    });

    $root.on("keydown", ".m-scan-input", function (e) {
        if (e.key === "Enter") {
            e.preventDefault();
            let code = $(this).val().trim();
            $(this).val("");
            if (!code) return;
            frappe.call({
                method: "workshop_dealership.workshop_dealership.page.workshop_floor.workshop_floor.mobile_add_or_step_part",
                args: { job_card_name: page.active_job.name, item_code_or_barcode: code, delta_qty: 1 },
                callback(r) {
                    frappe.utils.play_sound("submit");
                    render_job_workspace(r.message);
                }
            });
        }
    });

    $root.on("click", ".m-add-part-btn", function () {
        frappe.prompt(
            [
                { label: __("Select Part"), fieldname: "item_code", fieldtype: "Link", options: "Item", reqd: 1 },
                { label: __("Quantity"), fieldname: "qty", fieldtype: "Float", default: 1, reqd: 1 }
            ],
            (vals) => {
                frappe.call({
                    method: "workshop_dealership.workshop_dealership.page.workshop_floor.workshop_floor.mobile_add_or_step_part",
                    args: { job_card_name: page.active_job.name, item_code_or_barcode: vals.item_code, delta_qty: vals.qty },
                    callback(r) { render_job_workspace(r.message); }
                });
            },
            __("Add Part"),
            __("Add")
        );
    });

    $root.on("click", ".m-part-step", function () {
        frappe.call({
            method: "workshop_dealership.workshop_dealership.page.workshop_floor.workshop_floor.mobile_add_or_step_part",
            args: { job_card_name: page.active_job.name, item_code_or_barcode: "", row_name: $(this).data("row"), delta_qty: $(this).data("delta") },
            callback(r) { render_job_workspace(r.message); }
        });
    });

    $root.on("click", ".m-add-lab-btn", function () {
        frappe.prompt(
            [
                { label: __("Work / Labour Description"), fieldname: "description", fieldtype: "Data", reqd: 1 },
                { label: __("Hours"), fieldname: "hours", fieldtype: "Float", default: 1.0, reqd: 1 },
                { label: __("Hourly Rate (R)"), fieldname: "hourly_rate", fieldtype: "Currency", default: 650, reqd: 1 }
            ],
            (vals) => {
                frappe.call({
                    method: "workshop_dealership.workshop_dealership.page.workshop_floor.workshop_floor.mobile_add_labour",
                    args: { job_card_name: page.active_job.name, description: vals.description, hours: vals.hours, hourly_rate: vals.hourly_rate },
                    callback(r) { render_job_workspace(r.message); }
                });
            },
            __("Add Labour Task"),
            __("Add")
        );
    });

    $root.on("click", ".m-lab-step", function () {
        frappe.call({
            method: "workshop_dealership.workshop_dealership.page.workshop_floor.workshop_floor.mobile_step_labour",
            args: { job_card_name: page.active_job.name, row_name: $(this).data("row"), delta_hours: $(this).data("delta") },
            callback(r) { render_job_workspace(r.message); }
        });
    });

    $root.on("click", ".m-add-buyout-btn", function () {
        frappe.prompt(
            [
                { label: __("Supplier"), fieldname: "supplier", fieldtype: "Link", options: "Supplier", reqd: 1 },
                { label: __("Item / Sublet Description"), fieldname: "description", fieldtype: "Data", reqd: 1 },
                { label: __("Cost Price (Excl. VAT)"), fieldname: "cost_price", fieldtype: "Currency", reqd: 1 },
                { label: __("Markup %"), fieldname: "markup_percent", fieldtype: "Percent", default: 25 }
            ],
            (vals) => {
                frappe.call({
                    method: "workshop_dealership.workshop_dealership.page.workshop_floor.workshop_floor.mobile_add_buyout",
                    args: { job_card_name: page.active_job.name, supplier: vals.supplier, description: vals.description, cost_price: vals.cost_price, markup_percent: vals.markup_percent },
                    callback(r) { render_job_workspace(r.message); }
                });
            },
            __("Add Buyout / Sublet"),
            __("Add")
        );
    });

    $root.on("click", ".wf-status", function () {
        let jc_name = $(this).data("jc");
        let cur = $(this).data("cur");
        frappe.prompt(
            [{ label: __("New Workshop Status"), fieldname: "status", fieldtype: "Select", options: ["Check-In", "Waiting Quote Approval", "In Progress", "Waiting Parts", "Quality Control", "Ready"], default: cur, reqd: 1 }],
            (vals) => {
                frappe.call({
                    method: "workshop_dealership.workshop_dealership.page.workshop_floor.workshop_floor.mobile_update_status",
                    args: { job_card_name: jc_name, new_status: vals.status },
                    callback() {
                        frappe.show_alert({ message: __("Status -> {0}", [vals.status]), indicator: "green" });
                        if (page.active_job) open_job_details(jc_name);
                        else render_list_view();
                    }
                });
            },
            __("Update Status"),
            __("Update")
        );
    });

    $root.on("click", ".m-timer-start", function () {
        if (!page.active_job) return;
        frappe.call({
            method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.start_job_timer",
            args: { job_card_name: page.active_job.name },
            callback(r) {
                if (!r.exc) {
                    frappe.utils.play_sound("submit");
                    frappe.show_alert({ message: __("Timer started!"), indicator: "green" });
                    open_job_details(page.active_job.name);
                }
            }
        });
    });

    $root.on("click", ".m-timer-pause", function () {
        if (!page.active_job) return;
        frappe.prompt(
            [{ label: __("Pause Reason"), fieldname: "notes", fieldtype: "Select", options: ["Lunch / Break", "Waiting Parts", "Awaiting Approval", "End of Shift", "Other"], default: "Lunch / Break", reqd: 1 }],
            (vals) => {
                frappe.call({
                    method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.stop_job_timer",
                    args: { job_card_name: page.active_job.name, action: "Paused", notes: vals.notes },
                    callback(r) {
                        if (!r.exc) {
                            frappe.show_alert({ message: __("Paused ({0} hrs logged)", [r.message.session_hours]), indicator: "orange" });
                            open_job_details(page.active_job.name);
                        }
                    }
                });
            },
            __("Pause Timer"),
            __("Pause")
        );
    });

    $root.on("click", ".m-timer-stop", function () {
        if (!page.active_job) return;
        frappe.prompt(
            [{ label: __("Work Completed Notes (Optional)"), fieldname: "notes", fieldtype: "Data" }],
            (vals) => {
                frappe.call({
                    method: "workshop_dealership.workshop_dealership.doctype.workshop_job_card.workshop_job_card.stop_job_timer",
                    args: { job_card_name: page.active_job.name, action: "Completed", notes: vals.notes },
                    callback(r) {
                        if (!r.exc) {
                            frappe.show_alert({ message: __("Completed & Locked ({0} hrs total)", [r.message.total_clocked_hours]), indicator: "green" });
                            open_job_details(page.active_job.name);
                        }
                    }
                });
            },
            __("Complete & Lock Job Time"),
            __("Stop & Lock")
        );
    });

    render_list_view();
};
