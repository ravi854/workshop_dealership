frappe.listview_settings["Workshop Job Card"] = {
    add_fields: ["status", "vehicle", "customer", "job_type", "grand_total"],
    has_indicator_for_draft: true,
    get_indicator(doc) {
        const status_colors = {
            "Check-In": "blue",
            "Waiting Quote Approval": "purple",
            "Waiting Parts": "orange",
            "In Progress": "yellow",
            "Quality Control": "cyan",
            "Ready": "green",
            "Invoiced": "gray"
        };
        const st = doc.status || "Check-In";
        return [__(st), status_colors[st] || "blue", `status,=,${st}`];
    },
    onload(listview) {
        listview.page.add_inner_button(__("Active Floor WIP"), () => {
            listview.filter_area.clear();
            listview.filter_area.add([
                ["Workshop Job Card", "docstatus", "=", 0],
                ["Workshop Job Card", "status", "!=", "Invoiced"]
            ]);
        });

        frappe.call({
            method: "workshop_dealership.procurement_hooks.get_floor_wip_summary",
            callback(r) {
                const d = r.message;
                if (!d) return;
                $(listview.page.main).find(".ws-floor-wip-strip").remove();
                const $strip = $(`
                    <div class="ws-floor-wip-strip" style="
                        background: var(--fg-color);
                        border: 1px solid var(--border-color);
                        border-left: 4px solid #0284c7;
                        border-radius: 8px;
                        padding: 10px 14px;
                        margin: 8px 15px 4px 15px;
                        display: flex;
                        justify-content: space-between;
                        align-items: center;
                        flex-wrap: wrap;
                        gap: 12px;
                        font-size: 12.5px;
                    ">
                        <div>
                            <span style="font-weight:800;text-transform:uppercase;color:#0284c7;">Floor WIP Status:</span>
                            <b style="font-size:14px;margin-left:6px;">${d.total_wip_count} Open Vehicles</b>
                            <span style="color:var(--text-muted);margin-left:10px;">
                                Approval: <b>${d.waiting_approval}</b> &bull;
                                Waiting Parts: <b style="color:#d97706;">${d.waiting_parts}</b> &bull;
                                In Bay / QC: <b style="color:#2563eb;">${d.in_progress}</b> &bull;
                                Ready: <b style="color:#16a34a;">${d.ready}</b>
                            </span>
                        </div>
                        <div style="font-weight:800;font-size:14px;">
                            Total Floor WIP Value: <span style="color:#0f172a;">R ${format_number(d.total_wip_value, null, 2)}</span>
                        </div>
                    </div>
                `);
                $(listview.page.main).find(".frappe-list").before($strip);
            }
        });
    }
};
