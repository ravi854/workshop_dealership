frappe.query_reports["Workshop Parts & Job Margin Report"] = {
    filters: [
        {
            fieldname: "from_date",
            label: __("From Date"),
            fieldtype: "Date",
            default: frappe.datetime.month_start(),
            reqd: 1
        },
        {
            fieldname: "to_date",
            label: __("To Date"),
            fieldtype: "Date",
            default: frappe.datetime.get_today(),
            reqd: 1
        },
        {
            fieldname: "status",
            label: __("Status"),
            fieldtype: "Select",
            options: ["", "Check-In", "In Progress", "Waiting Parts", "Quality Control", "Ready", "Invoiced"]
        },
        {
            fieldname: "job_type",
            label: __("Job Type"),
            fieldtype: "Select",
            options: ["", "Customer Service / Repair", "Insurance / Panel Claim", "Dealership Vehicle Recon", "Warranty"]
        },
        {
            fieldname: "technician",
            label: __("Technician"),
            fieldtype: "Data"
        },
        {
            fieldname: "bay_number",
            label: __("Service Bay"),
            fieldtype: "Data"
        }
    ],
    onload(report) {
        report.chart_collapsed = false;
        const bindChartToggle = () => {
            const $wrap = report.page.main.find(".chart-container");
            if (!$wrap.length) return;
            if (!$wrap.prev(".wf-chart-bar-hdr").length) {
                const $hdr = $(`
                    <div class="wf-chart-bar-hdr" style="display:flex;justify-content:space-between;align-items:center;padding:8px 14px;margin:10px 15px 0 15px;background:var(--fg-color);border:1px solid var(--border-color);border-radius:8px;cursor:pointer;">
                        <span style="font-weight:700;font-size:13px;">&#128202; Revenue vs. Cost &amp; Gross Profit Chart</span>
                        <button type="button" class="btn btn-xs btn-default wf-chart-toggle" style="font-weight:700;">Collapse &#9650;</button>
                    </div>
                `);
                $wrap.before($hdr);
                $hdr.on("click", () => {
                    report.chart_collapsed = !report.chart_collapsed;
                    $wrap.toggle(!report.chart_collapsed);
                    $hdr.find(".wf-chart-toggle").html(report.chart_collapsed ? "Expand &#9660;" : "Collapse &#9650;");
                });
            }
            $wrap.toggle(!report.chart_collapsed);
            $wrap.prev(".wf-chart-bar-hdr").find(".wf-chart-toggle").html(report.chart_collapsed ? "Expand &#9660;" : "Collapse &#9650;");
        };

        if (typeof report.render_chart === "function") {
            const orig_render_chart = report.render_chart.bind(report);
            report.render_chart = function (...args) {
                const res = orig_render_chart(...args);
                setTimeout(bindChartToggle, 50);
                return res;
            };
        }
        setTimeout(bindChartToggle, 150);
    },
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (!data || data.is_total_row) return value;

        if (column.fieldname === "margin_pct") {
            const pct = parseFloat(data.margin_pct || 0);
            const bg = pct >= 30 ? "#dcfce7;color:#166534" : (pct >= 15 ? "#fef3c7;color:#92400e" : "#fee2e2;color:#991b1b");
            return `<span style="background:${bg};padding:2px 8px;border-radius:12px;font-weight:700;font-size:11.5px;">${pct.toFixed(1)}%</span>`;
        }
        return value;
    }
};
