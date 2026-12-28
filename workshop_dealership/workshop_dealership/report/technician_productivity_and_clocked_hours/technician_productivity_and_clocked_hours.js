frappe.query_reports["Technician Productivity and Clocked Hours"] = {
    filters: [
        {
            fieldname: "from_date",
            label: __("From Date"),
            fieldtype: "Date",
            default: frappe.datetime.add_months(frappe.datetime.get_today(), -1),
            reqd: 1,
        },
        {
            fieldname: "to_date",
            label: __("To Date"),
            fieldtype: "Date",
            default: frappe.datetime.get_today(),
            reqd: 1,
        },
        {
            fieldname: "technician",
            label: __("Technician"),
            fieldtype: "Data",
        },
        {
            fieldname: "bay_number",
            label: __("Service Bay"),
            fieldtype: "Data",
        },
    ],
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (!data || data.is_total_row) return value;

        if (column.fieldname === "efficiency_pct") {
            const pct = parseFloat(data.efficiency_pct || 0);
            const bg = pct >= 95 ? "#dcfce7;color:#166534" : (pct >= 75 ? "#fef3c7;color:#92400e" : "#fee2e2;color:#991b1b");
            return `<span style="background:${bg};padding:2px 8px;border-radius:12px;font-weight:700;font-size:11.5px;">${pct.toFixed(1)}%</span>`;
        }
        return value;
    },
};
