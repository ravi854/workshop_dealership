(function () {
    function getV16SelectedPrintFormat(doctype) {
        // 1. Frappe v16 ControlLink puts data-fieldname="print_format" on the wrapper div, with <input> inside
        const linkInput = document.querySelector('[data-fieldname="print_format"] input, input[data-fieldname="print_format"]');
        if (linkInput && linkInput.value && linkInput.value.trim()) {
            return linkInput.value.trim();
        }

        // 2. Check Frappe user_settings (print.js saves selected_format() here on every change)
        if (doctype && frappe.model && frappe.model.user_settings) {
            const us = frappe.model.user_settings.get(doctype);
            if (us && us.print_format) {
                return us.print_format;
            }
        }

        // 3. Check live preview iframe URL (?format=...)
        const iframe = document.querySelector('iframe.print-format-container, .print-format-builder-preview iframe, iframe[src*="printview"]');
        if (iframe && iframe.src) {
            const m = iframe.src.match(/[?&]format=([^&]+)/);
            if (m && m[1]) {
                return decodeURIComponent(m[1].replace(/\+/g, " "));
            }
        }

        return "Standard";
    }

    document.addEventListener("click", async function (e) {
        const btn = e.target.closest(".btn-whatsapp-share");
        if (!btn) return;

        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation();

        const routeParts = frappe.get_route() || [];
        const doctype = routeParts[1];
        const docname = routeParts[2];
        const print_format = getV16SelectedPrintFormat(doctype);

        if (!doctype || !docname) {
            frappe.msgprint(__("Could not read Document details. Please reload the Print Preview page."));
            return;
        }

        const pdf_url = `/api/method/frappe.utils.print_format.download_pdf?doctype=${encodeURIComponent(doctype)}&name=${encodeURIComponent(docname)}&format=${encodeURIComponent(print_format)}&no_letterhead=0`;

        try {
            frappe.show_alert({ message: __("Compiling {0} PDF...", [print_format]), indicator: "blue" });

            const response = await fetch(pdf_url);
            if (!response.ok) throw new Error("Server failed to compile PDF.");

            const blob = await response.blob();
            const safe_pf = print_format.replace(/[^a-zA-Z0-9_-]/g, "_");
            const file = new File([blob], `${docname}_${safe_pf}.pdf`, { type: "application/pdf" });

            if (navigator.canShare && navigator.canShare({ files: [file] })) {
                await navigator.share({
                    files: [file],
                    title: `${print_format} - ${docname}`,
                    text: `Attached: ${print_format} (${docname})`
                });
            } else {
                window.open(pdf_url, "_blank");
                frappe.msgprint(__("PDF downloaded ({0}). Attach it in WhatsApp.", [print_format]));
            }
        } catch (err) {
            frappe.msgprint(__("Error generating file asset: ") + err.message);
        }
    }, true);
})();
