frappe.pages["workshop-training"].on_page_load = function (wrapper) {
    const page = frappe.ui.make_app_page({
        parent: wrapper,
        title: "Workshop & Dealership Staff Training Guide",
        single_column: true,
    });

    page.set_primary_action(__("Print / Save PDF"), () => window.print());
    page.add_inner_button(__("Open Control Board"), () => frappe.set_route("workshop-board"));

    const $body = $(wrapper).find(".layout-main-section");
    $body.html(`
        <style>
            .trg-wrap { max-width: 1120px; margin: 0 auto; padding: 12px 4px 36px; font-family: system-ui, -apple-system, sans-serif; }
            .trg-hero { background: linear-gradient(135deg, #0b1c20, #0f5c56); color: #fff; padding: 22px 26px; border-radius: 12px; margin-bottom: 16px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }
            .trg-search { width: 320px; max-width: 100%; height: 40px; border-radius: 8px; border: none; padding: 0 14px; font-size: 14px; color: #0f172a; }
            .trg-tabs { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 16px; }
            .trg-tab { padding: 8px 15px; border-radius: 8px; border: 1px solid #cbd5e1; background: #fff; font-weight: 700; font-size: 13px; cursor: pointer; color: #0f172a; }
            .trg-tab.active { background: #0f766e; color: #fff; border-color: #0f766e; }
            .trg-card { background: #fff; border: 1px solid #cbd5e1; border-top: 4px solid #0f766e; border-radius: 10px; padding: 18px 20px; margin-bottom: 14px; box-shadow: 0 2px 8px rgba(15,23,42,0.04); }
            .trg-card h3 { margin: 0 0 8px 0; font-size: 16px; font-weight: 800; color: #0f2428; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; }
            .trg-role { font-size: 11px; background: #f0fdfa; color: #0f766e; border: 1px solid #99f6e4; padding: 2px 9px; border-radius: 999px; font-weight: 800; text-transform: uppercase; }
            .trg-steps { margin: 8px 0 12px 20px; color: #334155; font-size: 13.5px; line-height: 1.65; }
            .trg-steps li { margin-bottom: 5px; }
            .trg-links { display: flex; gap: 8px; flex-wrap: wrap; }
            .trg-link-btn { background: #f8fafc; border: 1px solid #cbd5e1; color: #0f2428; padding: 6px 12px; border-radius: 6px; font-size: 12.5px; font-weight: 700; text-decoration: none; }
            .trg-link-btn:hover { background: #0f766e; color: #fff; border-color: #0f766e; }
        </style>
        <div class="trg-wrap">
            <div class="trg-hero">
                <div>
                    <div style="font-size:11px;text-transform:uppercase;color:#5eead4;font-weight:700;letter-spacing:0.6px;">Standard Operating Procedures (SOPs)</div>
                    <h2 style="margin:4px 0;font-size:21px;font-weight:900;color:#fff;">Workshop &amp; Dealership Training Hub</h2>
                    <div style="font-size:13px;color:#cbd5e1;">Role-by-role workflows with direct links to live ERP screens.</div>
                </div>
                <input type="text" id="wd-trg-search" class="trg-search" placeholder="Search SOPs (e.g. quote, check-in, TV, CSI)...">
            </div>

            <div class="trg-tabs">
                <button type="button" class="trg-tab active" data-role="all">All Roles</button>
                <button type="button" class="trg-tab" data-role="advisor">Service Advisors</button>
                <button type="button" class="trg-tab" data-role="tech">Technicians &amp; Foremen</button>
                <button type="button" class="trg-tab" data-role="sales">Dealership Sales &amp; F&amp;I</button>
                <button type="button" class="trg-tab" data-role="finance">Finance &amp; Managers</button>
            </div>

            <div id="wd-trg-list">
                <div class="trg-card" data-role="advisor">
                    <h3><span>1. Vehicle Check-In &amp; 16-Point Inspection</span><span class="trg-role">Service Advisors</span></h3>
                    <ol class="trg-steps">
                        <li>Open <b>16-Point Check-In (Inspection_M)</b>, select the <b>Vehicle Unit</b>, and record <b>Odometer In</b> and <b>Fuel Level</b>.</li>
                        <li>Inspect all 16 vehicle checkpoints, tyre tread depths, and pre-existing bodywork marks.</li>
                        <li>Click <b>Actions &rarr; Digital E-Sign / WhatsApp Link</b> so the customer signs on a counter tablet or mobile phone, then print the <b>16-Point Vehicle Check-In Sheet</b>.</li>
                    </ol>
                    <div class="trg-links">
                        <a href="/desk/inspection-m/new" class="trg-link-btn">Open New Check-In &rarr;</a>
                        <a href="/desk/vehicle-unit" class="trg-link-btn">Vehicle Units &rarr;</a>
                    </div>
                </div>

                <div class="trg-card" data-role="advisor">
                    <h3><span>2. Repair Estimates &amp; WhatsApp Online Quote Approval</span><span class="trg-role">Service Advisors</span></h3>
                    <ol class="trg-steps">
                        <li>Create a <b>Quotation</b> with parts and labour hours. Verify the <b>Spend-Control &amp; Vetting</b> banner (if flagged <i>Requires Manager Approval</i>, request a Manager Spend Override).</li>
                        <li>Click <b>Actions &rarr; Online Approval Link</b> and tap <b>Send via WhatsApp</b>.</li>
                        <li>The customer reviews the 15% VAT quote on their phone, enters their <b>Full Name</b>, <b>SA ID / Driver Licence / Passport</b>, and <b>Cell Number</b>, and approves online.</li>
                    </ol>
                    <div class="trg-links">
                        <a href="/desk/quotation" class="trg-link-btn">Open Quotations &rarr;</a>
                    </div>
                </div>

                <div class="trg-card" data-role="tech">
                    <h3><span>3. Workshop Bay Execution, Parts Pick Lists &amp; TV Wallboard</span><span class="trg-role">Technicians &amp; Foremen</span></h3>
                    <ol class="trg-steps">
                        <li>Monitor bay assignments on the <b>Workshop Control Board</b> or mount the <b>32"&ndash;100" Workshop TV Wallboard</b> in Full Screen mode on the shop floor.</li>
                        <li>Log technician hours on the <b>Workshop Job Card</b> and issue parts/serial numbers (tyres &amp; batteries) via the digital Pick List.</li>
                        <li>For scheduled interval services, ensure <b>Counts as Scheduled Maintenance Service</b> is checked so the next service due km rolls forward automatically on submit.</li>
                        <li>Foreman completes <b>Outgoing QC (Inspection_Out)</b> before moving any job to <b>Ready for Collection</b>.</li>
                    </ol>
                    <div class="trg-links">
                        <a href="/desk/workshop-board" class="trg-link-btn">Workshop Control Board &rarr;</a>
                        <a href="/desk/workshop-board-tv" class="trg-link-btn">Launch TV Wallboard &rarr;</a>
                        <a href="/desk/workshop-job-card" class="trg-link-btn">Workshop Job Cards &rarr;</a>
                    </div>
                </div>

                <div class="trg-card" data-role="advisor">
                    <h3><span>4. Vehicle Handover, Release Sign-Off &amp; Post-Service CSI Rating</span><span class="trg-role">Service Advisors</span></h3>
                    <ol class="trg-steps">
                        <li>Generate the <b>Sales Invoice</b> (15% SARS VAT) from the completed <b>Workshop Job Card</b>.</li>
                        <li>Click <b>Actions &rarr; Digital E-Sign / WhatsApp Link</b> for customer release sign-off and print the <b>Workshop Repair Order &amp; Gate Pass</b>.</li>
                        <li>Click <b>Actions &rarr; Send CSI Rating Link (WhatsApp)</b> so the customer rates their service (1&ndash;5 stars). Scores of 3 stars or below immediately alert Service Managers.</li>
                    </ol>
                    <div class="trg-links">
                        <a href="/desk/workshop-job-card" class="trg-link-btn">Open Job Cards &rarr;</a>
                        <a href="/desk/sales-invoice" class="trg-link-btn">Sales Invoices &rarr;</a>
                    </div>
                </div>

                <div class="trg-card" data-role="sales">
                    <h3><span>5. Vehicle Sales, Trade-Ins &amp; Deal Jackets</span><span class="trg-role">Dealership Sales &amp; F&amp;I</span></h3>
                    <ol class="trg-steps">
                        <li>Open a <b>Vehicle Deal Jacket</b> for retail or fleet vehicle deals, attach trade-in valuations, and complete FICA / NaTIS checklists.</li>
                        <li>Use <b>Actions &rarr; Digital E-Sign / WhatsApp Link</b> to capture buyer signatures and print the <b>Offer to Purchase &amp; Delivery Pack</b>.</li>
                    </ol>
                    <div class="trg-links">
                        <a href="/desk/vehicle-deal-jacket" class="trg-link-btn">Vehicle Deal Jackets &rarr;</a>
                    </div>
                </div>

                <div class="trg-card" data-role="finance">
                    <h3><span>6. SARS VAT201, Sage Pastel Export &amp; Spend Rules</span><span class="trg-role">Finance &amp; Managers</span></h3>
                    <ol class="trg-steps">
                        <li>Configure auto-approval Rand limits, repeat-part warranty lookback days, and hard-block rules in <b>Workshop Settings</b>.</li>
                        <li>At month-end, run <b>SARS VAT201 Summary</b> and <b>Sage Pastel Partner Export</b> directly from ERPNext.</li>
                    </ol>
                    <div class="trg-links">
                        <a href="/desk/workshop-settings" class="trg-link-btn">Workshop Settings &rarr;</a>
                        <a href="/desk/query-report/SARS VAT201 Summary" class="trg-link-btn">SARS VAT201 Report &rarr;</a>
                    </div>
                </div>
            </div>
        </div>
    `);

    const filterCards = () => {
        const q = ($("#wd-trg-search").val() || "").toLowerCase();
        const role = $(".trg-tab.active").data("role");
        $("#wd-trg-list .trg-card").each(function () {
            const matchRole = role === "all" || $(this).data("role") === role;
            const matchText = !q || $(this).text().toLowerCase().includes(q);
            $(this).toggle(matchRole && matchText);
        });
    };

    $("#wd-trg-search").on("input", filterCards);
    $(".trg-tab").on("click", function () {
        $(".trg-tab").removeClass("active");
        $(this).addClass("active");
        filterCards();
    });
};
