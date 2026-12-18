frappe.query_reports["SARS VAT201 Report"] = {
    filters: [
        {
            fieldname: "company",
            label: __("Company"),
            fieldtype: "Link",
            options: "Company",
            default: frappe.defaults.get_user_default("Company")
        },
        {
            fieldname: "from_date",
            label: __("Tax Period From"),
            fieldtype: "Date",
            default: frappe.datetime.add_months(frappe.datetime.month_start(), -1),
            reqd: 1
        },
        {
            fieldname: "to_date",
            label: __("Tax Period To"),
            fieldtype: "Date",
            default: frappe.datetime.month_end(),
            reqd: 1
        }
    ],
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (!data) return value;
        if (data.is_header) {
            return `<span style="font-weight:800;color:#0284c7;text-transform:uppercase;">${value}</span>`;
        }
        if (data.is_final) {
            return `<span style="font-weight:900;font-size:13px;color:#0f172a;">${value}</span>`;
        }
        if (data.is_bold) {
            return `<span style="font-weight:800;">${value}</span>`;
        }
        return value;
    }
};
