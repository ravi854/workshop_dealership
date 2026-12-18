frappe.pages["biometric-kiosk"].on_page_load = function (wrapper) {
    let page = frappe.ui.make_app_page({
        parent: wrapper,
        title: __("Workshop Biometric Time Clock Kiosk"),
        single_column: true
    });

    let state = {
        device_id: localStorage.getItem("ws_biometric_device_id") || "",
        biometric_id: "",
        employee: null,
        devices: [],
        open_jobs: []
    };

    let $root = $(`<div style="max-width:860px;margin:0 auto;padding:12px;"></div>`).appendTo(page.main);

    page.set_secondary_action(__("Select Terminal Device"), () => {
        let opts = (state.devices || []).map((d) => d.device_id);
        if (!opts.length) {
            frappe.msgprint(__("Please register at least one active Workshop Biometric Device first."));
            return;
        }
        frappe.prompt(
            [{ label: __("Workshop Biometric Terminal"), fieldname: "dev", fieldtype: "Select", options: opts, default: state.device_id || opts[0], reqd: 1 }],
            (vals) => {
                state.device_id = vals.dev;
                localStorage.setItem("ws_biometric_device_id", vals.dev);
                render_kiosk();
            },
            __("Bind Kiosk Terminal"),
            __("Save Terminal")
        );
    });

    const reset_punch = () => {
        state.biometric_id = "";
        state.employee = null;
        load_kiosk_data();
    };

    const execute_punch = (jc_name) => {
        if (!state.device_id) {
            frappe.msgprint(__("Please click 'Select Terminal Device' at the top right to bind this kiosk first."));
            return;
        }
        if (!state.biometric_id || !state.employee) {
            frappe.msgprint(__("Please scan your Biometric ID first."));
            return;
        }

        frappe.call({
            method: "workshop_dealership.procurement_hooks.workshop_biometric_punch",
            args: {
                device_id: state.device_id,
                biometric_id: state.biometric_id,
                job_card_name: jc_name
            },
            callback(r) {
                let res = r.message;
                if (!res) return;
                frappe.utils.play_sound("submit");
                let is_paused = res.action === "Paused";
                $root.find(".kiosk-banner").html(`
                    <div style="background:${is_paused ? "#fef3c7" : "#dcfce7"};border:2px solid ${is_paused ? "#d97706" : "#16a34a"};border-radius:12px;padding:20px;text-align:center;">
                        <div style="font-size:22px;font-weight:900;color:${is_paused ? "#92400e" : "#166534"};">
                            ✓ ${res.action.toUpperCase()} — ${frappe.utils.escape_html(jc_name)}
                        </div>
                        <div style="font-size:15px;font-weight:700;margin-top:6px;">
                            Technician: ${frappe.utils.escape_html(res.employee_name)} (${res.employee_id}) &nbsp;|&nbsp; Terminal: ${res.device_id}
                        </div>
                        <div style="font-size:12px;color:#475569;margin-top:6px;">Resetting for next technician in 4 seconds...</div>
                    </div>
                `);
                setTimeout(reset_punch, 4000);
            }
        });
    };

    const render_kiosk = () => {
        let dev_badge = state.device_id
            ? `<span class="badge" style="background:#dcfce7;color:#166534;font-size:12px;padding:5px 10px;">Terminal: ${frappe.utils.escape_html(state.device_id)}</span>`
            : `<span class="badge" style="background:#fee2e2;color:#991b1b;font-size:12px;padding:5px 10px;">No Terminal Bound — Click 'Select Terminal Device'</span>`;

        let step_html = "";
        if (!state.employee) {
            step_html = `
                <div style="background:var(--fg-color);border:2px solid #2563eb;border-radius:12px;padding:24px;text-align:center;">
                    <div style="font-size:13px;text-transform:uppercase;font-weight:800;color:#2563eb;letter-spacing:0.6px;">Step 1 of 2</div>
                    <div style="font-size:22px;font-weight:800;margin:6px 0 14px 0;">Scan Fingerprint / Tap RFID / Enter Biometric ID</div>
                    <input type="text" class="form-control kiosk-bio-input"
                           placeholder="Waiting for Biometric ID + Enter..."
                           style="max-width:420px;margin:0 auto;height:52px;font-size:20px;font-weight:800;text-align:center;border:2px solid #2563eb;">
                </div>
            `;
        } else {
            let active_notice = state.employee.active_job
                ? `<div style="margin-top:8px;padding:6px 12px;background:#fef3c7;color:#92400e;border-radius:6px;font-weight:700;display:inline-block;">
                     Currently Running: ${state.employee.active_job} (Scan same job to Pause)
                   </div>`
                : `<div style="margin-top:6px;font-size:13px;color:#166534;font-weight:700;">Ready to clock onto a Job Card</div>`;

            let job_cards_html = (state.open_jobs || []).map((j) => {
                let is_my_running = state.employee.active_job === j.name;
                let disabled = j.has_unissued && !is_my_running;
                let btn_label = is_my_running ? "⏸ Pause Job" : (disabled ? "⏳ Waiting Parts" : "▶ Clock On");
                let btn_cls = is_my_running ? "btn-warning" : (disabled ? "btn-default" : "btn-success");

                return `
                    <div style="background:var(--fg-color);border:1px solid var(--border-color);border-left:5px solid ${is_my_running ? "#d97706" : (disabled ? "#94a3b8" : "#16a34a")};border-radius:10px;padding:12px;display:flex;justify-content:space-between;align-items:center;gap:10px;">
                        <div>
                            <div style="font-size:16px;font-weight:800;">${frappe.utils.escape_html(j.reg_no)} <span style="font-size:12px;font-weight:600;color:var(--text-muted);">(${j.name})</span></div>
                            <div style="font-size:12px;color:var(--text-muted);">${frappe.utils.escape_html(j.car_label || j.status)} • Logged: ${flt(j.total_clocked_hours).toFixed(2)}h</div>
                        </div>
                        <button class="btn btn-sm ${btn_cls} kiosk-job-btn" data-jc="${j.name}" ${disabled ? "disabled" : ""} style="height:42px;min-width:120px;font-weight:800;">
                            ${btn_label}
                        </button>
                    </div>
                `;
            }).join("");

            step_html = `
                <div style="background:var(--fg-color);border:2px solid #16a34a;border-radius:12px;padding:18px;margin-bottom:14px;">
                    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
                        <div>
                            <div style="font-size:11px;text-transform:uppercase;font-weight:800;color:#16a34a;">Step 2 of 2 • Technician Verified</div>
                            <div style="font-size:20px;font-weight:800;">${frappe.utils.escape_html(state.employee.employee_name)} <span style="font-size:13px;color:var(--text-muted);">(${state.employee.employee_id})</span></div>
                            ${active_notice}
                        </div>
                        <button class="btn btn-sm btn-default kiosk-cancel-btn" style="height:38px;font-weight:700;">✕ Switch Technician</button>
                    </div>

                    <div style="margin-top:14px;">
                        <input type="text" class="form-control kiosk-jc-input"
                               placeholder="Scan Job Card Barcode (e.g. JC-26-00009) or Tap Vehicle Below..."
                               style="height:48px;font-size:18px;font-weight:700;border:2px solid #16a34a;">
                    </div>
                </div>

                <div style="display:grid;grid-template-columns:repeat(auto-fill, minmax(360px, 1fr));gap:10px;">
                    ${job_cards_html}
                </div>
            `;
        }

        $root.html(`
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
                <div style="font-size:13px;color:var(--text-muted);font-weight:600;">Payroll Attendance Clock is Separate • Bay Time Only</div>
                <div>${dev_badge}</div>
            </div>
            <div class="kiosk-banner">${step_html}</div>
        `);

        setTimeout(() => {
            if (!state.employee) $root.find(".kiosk-bio-input").focus();
            else $root.find(".kiosk-jc-input").focus();
        }, 100);
    };

    const load_kiosk_data = () => {
        frappe.call({
            method: "workshop_dealership.workshop_dealership.page.biometric_kiosk.biometric_kiosk.get_kiosk_init_data",
            callback(r) {
                if (r.message) {
                    state.devices = r.message.devices || [];
                    state.open_jobs = r.message.open_jobs || [];
                    if (!state.device_id && state.devices.length === 1) {
                        state.device_id = state.devices[0].device_id;
                        localStorage.setItem("ws_biometric_device_id", state.device_id);
                    }
                    render_kiosk();
                }
            }
        });
    };

    $root.on("keydown", ".kiosk-bio-input", function (e) {
        if (e.key === "Enter") {
            e.preventDefault();
            let val = $(this).val().trim();
            $(this).val("");
            if (!val) return;
            frappe.call({
                method: "workshop_dealership.workshop_dealership.page.biometric_kiosk.biometric_kiosk.verify_biometric_employee",
                args: { biometric_id: val },
                callback(r) {
if (r.message) {
frappe.utils.play_sound("submit");
state.biometric_id = val;
state.employee = r.message;
render_kiosk();
}
}
});
}
});
$root.on("keydown", ".kiosk-jc-input", function (e) {
if (e.key === "Enter") {
e.preventDefault();
let jc = $(this).val().trim().toUpperCase();
$(this).val("");
if (jc) execute_punch(jc);
}
});
$root.on("click", ".kiosk-job-btn", function () {
execute_punch($(this).data("jc"));
});
$root.on("click", ".kiosk-cancel-btn", reset_punch);
load_kiosk_data();
};
