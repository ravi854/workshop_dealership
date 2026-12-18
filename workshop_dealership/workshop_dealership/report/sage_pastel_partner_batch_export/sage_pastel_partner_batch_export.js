frappe.query_reports["Sage Pastel Partner Batch Export"] = {
    filters: [
        {
            fieldname: "transaction_type",
            label: __("Transaction Batch"),
            fieldtype: "Select",
            options: ["Customer Transactions (Sales Invoices)", "Supplier Transactions (Purchase Invoices)"],
            default: "Customer Transactions (Sales Invoices)",
            reqd: 1
        },
        { fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.month_start(), reqd: 1 },
        { fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.month_end(), reqd: 1 },
        { fieldname: "pastel_period", label: __("Pastel Period (1-12)"), fieldtype: "Int", default: 10, reqd: 1 },
        { fieldname: "contra_account", label: __("Pastel Contra GL Account"), fieldtype: "Data" }
    ],
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (column.fieldname === "pastel_status" && data) {
            return data.is_new_master
                ? `<span style="color:#d97706;font-weight:700;">${value}</span>`
                : `<span style="color:#16a34a;font-weight:600;">${value}</span>`;
        }
        return value;
    },
    onload(report) {
        report.page.add_inner_button(__("1. Download New Pastel Accounts CSV"), () => {
            const rows = (frappe.query_report.data || []).filter((r) => cint(r.is_new_master) === 1);
            if (!rows.length) {
                frappe.msgprint(__("All Customers/Suppliers in this batch are already mapped to Sage Pastel Partner."));
                return;
            }
            const is_cust = (frappe.query_report.get_filter_value("transaction_type") || "").startsWith("Customer");
            const party_type = is_cust ? "Customer" : "Supplier";

            frappe.call({
                method: "workshop_dealership.workshop_dealership.report.sage_pastel_partner_batch_export.sage_pastel_partner_batch_export.export_new_pastel_master_accounts",
                args: { party_type: party_type, items_json: rows },
                callback(r) {
                    if (!r.message) return;
                    const blob = new Blob([r.message], { type: "text/csv;charset=utf-8;" });
                    const url = URL.createObjectURL(blob);
                    const a = document.createElement("a");
                    a.href = url;
                    a.download = `Pastel_New_${party_type}_Masters_${frappe.datetime.now_date()}.csv`;
                    a.click();
                    URL.revokeObjectURL(url);
                    frappe.show_alert({ message: __("Exported new {0} master accounts and saved Pastel codes.", [party_type]), indicator: "green" });
                    report.refresh();
                }
            });
        });

        report.page.add_inner_button(__("2. Download Pastel Transactions CSV"), () => {
            const rows = frappe.query_report.data || [];
            if (!rows.length) {
                frappe.msgprint(__("No transactions found for the selected period."));
                return;
            }
            const csv_lines = rows.map((r) => [
                r.period, r.pastel_date, r.gdc,
                `"${(r.account_code || "").replace(/"/g, '""')}"`,
                `"${(r.reference || "").replace(/"/g, '""')}"`,
                `"${(r.description || "").replace(/"/g, '""')}"`,
                Number(r.amount_incl || 0).toFixed(2),
                r.tax_type,
                Number(r.tax_amount || 0).toFixed(2),
                `"${(r.contra_account || "").replace(/"/g, '""')}"`
            ].join(","));

            const blob = new Blob([csv_lines.join("\r\n")], { type: "text/csv;charset=utf-8;" });
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a");
            const tx = (frappe.query_report.get_filter_value("transaction_type") || "").startsWith("Customer") ? "Pastel_Customers" : "Pastel_Suppliers";
            a.href = url;
            a.download = `${tx}_Batch_${frappe.datetime.now_date()}.csv`;
            a.click();
            URL.revokeObjectURL(url);
        });
    }
};
