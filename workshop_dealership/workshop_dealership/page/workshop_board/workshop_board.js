frappe.pages["workshop-board"].on_page_load = function (wrapper) {
    var page = frappe.ui.make_app_page({
        parent: wrapper,
        title: "Workshop Control Board",
        single_column: true,
    });

    // Primary & Secondary Top Action Buttons
    page.set_primary_action(__("+ New Job Card"), () => frappe.new_doc("Workshop Job Card"));
    page.set_secondary_action(__("Refresh Board"), () => load_board());
    page.add_inner_button(__("TV Wallboard"), () => frappe.set_route("workshop-board-tv"));

    // Live Filter Bar (Search by Reg, VIN, Customer + Job Type Filter)
    let search_field = page.add_field({
        label: __("Search Reg / VIN / Customer"),
        fieldtype: "Data",
        fieldname: "search_query",
        change() { filter_cards(); }
    });

    let type_field = page.add_field({
        label: __("Job Type"),
        fieldtype: "Select",
        fieldname: "job_type_filter",
        options: "\nCustomer Service / Repair\nInsurance Claim\nDealership Vehicle Recon\nWarranty",
        change() { filter_cards(); }
    });

    const columns = [
        { key: "Check-In", label: "Check-In", color: "#64748b" },
        { key: "Waiting Quote Approval", label: "Waiting Quote Approval", color: "#8b5cf6" },
        { key: "In Progress", color: "#2563eb" },
        { key: "Waiting Parts", color: "#d97706" },
        { key: "Quality Control", color: "#7c3aed" },
        { key: "Ready", color: "#16a34a" }
    ];

    const type_badges = {
        "Customer Service / Repair": { label: "Service", bg: "#e0f2fe", text: "#0369a1" },
        "Insurance Claim": { label: "Insurance", bg: "#fef3c7", text: "#b45309" },
        "Dealership Vehicle Recon": { label: "Dealer Recon", bg: "#f3e8ff", text: "#7e22ce" },
        "Warranty": { label: "Warranty", bg: "#dcfce7", text: "#15803d" }
    };

    // Build Kanban Grid Container
    let $board = $(`
        <div class="workshop-kanban-grid" style="
            display: grid;
            grid-template-columns: repeat(5, minmax(230px, 1fr));
            gap: 14px;
            padding: 16px 0;
            overflow-x: auto;
        "></div>
    `).appendTo(page.body);

    columns.forEach((col) => {
        let $col = $(`
            <div class="kanban-col" data-status="${col.key}" style="
                background: var(--subtle-fg);
                border-radius: 10px;
                padding: 12px;
                min-height: 74vh;
                border-top: 4px solid ${col.color};
                transition: background 0.15s ease;
            ">
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
                    <span style="font-weight:700;font-size:13px;text-transform:uppercase;letter-spacing:0.4px;">
                        ${col.key}
                    </span>
                    <span class="col-count badge" style="background:var(--card-bg);color:var(--text-color);font-weight:700;">0</span>
                </div>
                <div class="cards-dropzone" style="display:flex;flex-direction:column;gap:10px;min-height:65vh;"></div>
            </div>
        `).appendTo($board);

        // Drag-and-Drop Event Handlers on Column
        $col.on("dragover", (e) => {
            e.preventDefault();
            $col.css("background", "var(--control-bg)");
        });

        $col.on("dragleave", () => {
            $col.css("background", "var(--subtle-fg)");
        });

        $col.on("drop", (e) => {
            e.preventDefault();
            $col.css("background", "var(--subtle-fg)");
            let job_card_id = e.originalEvent.dataTransfer.getData("text/plain");
            let old_status = e.originalEvent.dataTransfer.getData("old_status");
            if (!job_card_id || old_status === col.key) return;

            frappe.call({
                method: "workshop_dealership.workshop_dealership.page.workshop_board.workshop_board.update_job_status",
                args: { job_card: job_card_id, new_status: col.key },
                callback: () => {
                    frappe.show_alert({
                        message: __("{0} moved to {1}", [job_card_id, col.key]),
                        indicator: "green"
                    });
                    load_board();
                }
            });
        });
    });

    function load_board() {
        frappe.call({
            method: "workshop_dealership.workshop_dealership.page.workshop_board.workshop_board.get_board_data",
            callback: (r) => {
                $board.find(".cards-dropzone").empty();
                let items = r.message || [];

                items.forEach((jc) => {
                    let badge = type_badges[jc.job_type] || { label: jc.job_type, bg: "#eee", text: "#333" };
                    let reg = jc.registration_number || jc.vehicle;
                    let car_title = [jc.make, jc.model].filter(Boolean).join(" ") || "Vehicle";
                    let customer_label = jc.customer_name || (jc.job_type === "Dealership Vehicle Recon" ? "Internal Dealership Stock" : "Walk-In");

                    let $card = $(`
                        <div class="jc-card frappe-card" draggable="true"
                             data-search="${(reg + ' ' + jc.vehicle + ' ' + customer_label + ' ' + jc.name).toLowerCase()}"
                             data-type="${jc.job_type}"
                             style="padding:12px;cursor:grab;border-radius:8px;box-shadow:0 1px 3px rgba(0,0,0,0.06);">

                            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
                                <span style="font-weight:800;font-size:14px;color:var(--heading-color);">${reg}</span>
                                <span style="font-size:10px;font-weight:700;padding:2px 7px;border-radius:12px;background:${badge.bg};color:${badge.text};">
                                    ${badge.label}
                                </span>
                            </div>

                            <div style="font-size:12px;font-weight:600;color:var(--text-color);margin-bottom:2px;">
                                ${car_title}
                            </div>
                            <div style="font-size:11px;color:var(--text-muted);margin-bottom:8px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
                                ${customer_label}
                            </div>

                            <div style="display:flex;justify-content:space-between;align-items:center;padding-top:8px;border-top:1px solid var(--border-color);font-size:11px;">
                                <span style="color:var(--text-muted);">
                                    ${jc.bay_number ? `<b>${jc.bay_number}</b> • ` : ""}${jc.technician_name || "Unassigned"}
                                </span>
                                <span style="font-weight:700;color:var(--primary);">
                                    R ${format_number(jc.grand_total || 0, null, 2)}
                                </span>
                            </div>
                        </div>
                    `);

                    // Drag Start
                    $card.on("dragstart", (e) => {
                        e.originalEvent.dataTransfer.setData("text/plain", jc.name);
                        e.originalEvent.dataTransfer.setData("old_status", jc.status);
                        $card.css("opacity", "0.5");
                    });

                    $card.on("dragend", () => $card.css("opacity", "1"));

                    // Click Card to Open Full Job Card
                    $card.on("click", () => frappe.set_route("Form", "Workshop Job Card", jc.name));

                    $board.find(`.kanban-col[data-status="${jc.status}"] .cards-dropzone`).append($card);
                });

                filter_cards();
            }
        });
    }

    function filter_cards() {
        let q = (search_field.get_value() || "").toLowerCase().trim();
        let selected_type = type_field.get_value() || "";

        $board.find(".jc-card").each(function () {
            let matches_search = !q || $(this).data("search").includes(q);
            let matches_type = !selected_type || $(this).data("type") === selected_type;
            $(this).toggle(matches_search && matches_type);
        });

        // Update visible card count badges per column
        $board.find(".kanban-col").each(function () {
            let visible_count = $(this).find(".jc-card:visible").length;
            $(this).find(".col-count").text(visible_count);
        });
    }

    // Initial load + Auto-refresh every 60 seconds
    load_board();
    setInterval(() => {
        if (frappe.get_route_str() === "workshop-board") {
            load_board();
        }
    }, 60000);
};

