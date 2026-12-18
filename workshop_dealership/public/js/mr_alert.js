frappe.ui.form.on("Material Request", {
    refresh(frm) {
        setTimeout(() => {
            $(frm.wrapper).find(".timeline-item").each(function () {
                if ($(this).text().includes("REPEAT ORDER ALERT")) {
                    $(this).find(".timeline-content").css({
                        "background-color": "#dc2626",
                        "color": "#ffffff",
                        "border": "1px solid #991b1b",
                        "border-radius": "6px"
                    }).find("*").css("color", "#ffffff");
                }
            });
        }, 400);
    }
});
