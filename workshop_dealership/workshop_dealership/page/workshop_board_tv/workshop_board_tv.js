frappe.pages["workshop-board-tv"].on_page_load = function (wrapper) {
    const page = frappe.ui.make_app_page({
        parent: wrapper,
        title: "Workshop Live TV Wallboard",
        single_column: true,
    });

    const toggleTvFullScreen = () => {
        if (!document.fullscreenElement) {
            document.body.classList.add("tv-kiosk-active");
            document.documentElement.requestFullscreen().catch(() => {});
        } else {
            document.body.classList.remove("tv-kiosk-active");
            document.exitFullscreen().catch(() => {});
        }
    };

    document.addEventListener("fullscreenchange", () => {
        if (document.fullscreenElement && frappe.get_route_str() === "workshop-board-tv") {
            document.body.classList.add("tv-kiosk-active");
        } else {
            document.body.classList.remove("tv-kiosk-active");
        }
    });

    page.set_primary_action(__("Exit TV Mode"), () => {
        document.body.classList.remove("tv-kiosk-active");
        if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
        frappe.set_route("workshop-board");
    });
    page.add_inner_button(__("Full Screen"), toggleTvFullScreen);

    const $body = $(wrapper).find(".layout-main-section");
    $body.html(`
        <style>
            /* True edge-to-edge kiosk mode over Frappe v16 .body-sidebar-container */
            body.tv-kiosk-active .body-sidebar-container,
            body.tv-kiosk-active .body-sidebar,
            body.tv-kiosk-active .navbar,
            body.tv-kiosk-active .page-head,
            body.tv-kiosk-active .layout-side-section,
            body.tv-kiosk-active .desk-sidebar {
                display: none !important;
            }
            body.tv-kiosk-active .tv-board-wrap {
                position: fixed !important;
                inset: 0 !important;
                z-index: 9999 !important;
                width: 100vw !important;
                height: 100vh !important;
                min-height: 100vh !important;
                border-radius: 0 !important;
                margin: 0 !important;
            }
            body.tv-kiosk-active .tv-exit-fs {
                display: inline-flex !important;
            }

            /* Fluid 32-inch (1366px/1920px) to 100-inch (3840px 4K) TV scaling */
            .tv-board-wrap {
                background: #09171a;
                color: #f8fafc;
                min-height: calc(100vh - 95px);
                padding: clamp(10px, 1.1vw, 28px);
                border-radius: 12px;
                font-family: system-ui, -apple-system, sans-serif;
                display: flex;
                flex-direction: column;
                gap: clamp(10px, 1vw, 24px);
            }
            .tv-top {
                display: flex;
                justify-content: space-between;
                align-items: center;
                flex-wrap: wrap;
                gap: clamp(10px, 1vw, 24px);
                background: #0f2428;
                border: 1px solid #1e3a40;
                padding: clamp(10px, 1vw, 24px) clamp(14px, 1.4vw, 32px);
                border-radius: 10px;
            }
            .tv-title {
                font-size: clamp(16px, 1.35vw, 38px);
                font-weight: 900;
                color: #5eead4;
                letter-spacing: 0.5px;
                line-height: 1.15;
            }
            .tv-subhdr {
                font-size: clamp(11px, 0.75vw, 20px);
                color: #94a3b8;
                margin-top: 2px;
            }
            .tv-kpis { display: flex; gap: clamp(8px, 0.9vw, 22px); flex-wrap: wrap; }
            .tv-kpi {
                background: #09171a;
                border: 1px solid #1e3a40;
                padding: clamp(6px, 0.6vw, 16px) clamp(12px, 1.1vw, 28px);
                border-radius: 8px;
                font-size: clamp(12px, 0.85vw, 22px);
                font-weight: 700;
            }
            .tv-kpi b { color: #5eead4; font-size: clamp(15px, 1.15vw, 32px); margin-left: 6px; }
            .tv-right-grp { display: flex; align-items: center; gap: 12px; }
            .tv-clock { font-size: clamp(16px, 1.4vw, 38px); font-weight: 900; color: #fff; font-variant-numeric: tabular-nums; }
            .tv-exit-fs {
                display: none;
                background: rgba(255,255,255,0.1);
                border: 1px solid rgba(94,234,212,0.4);
                color: #5eead4;
                padding: 6px 12px;
                border-radius: 7px;
                font-size: clamp(11px, 0.75vw, 18px);
                font-weight: 700;
                cursor: pointer;
            }
            .tv-cols {
                display: grid;
                grid-template-columns: repeat(6, minmax(0, 1fr));
                gap: clamp(8px, 0.8vw, 22px);
                flex: 1;
                overflow-y: auto;
            }
            @media (max-width: 1100px) {
                .tv-cols { grid-template-columns: repeat(3, minmax(0, 1fr)); }
            }
            .tv-col {
                background: #0f2428;
                border: 1px solid #1e3a40;
                border-radius: 10px;
                padding: clamp(8px, 0.75vw, 20px);
                display: flex;
                flex-direction: column;
            }
            .tv-col-hdr {
                display: flex;
                justify-content: space-between;
                align-items: center;
                gap: 6px;
                font-size: clamp(11px, 0.8vw, 22px);
                font-weight: 900;
                letter-spacing: 0.4px;
                padding-bottom: clamp(6px, 0.6vw, 14px);
                margin-bottom: clamp(8px, 0.75vw, 18px);
                border-bottom: clamp(3px, 0.25vw, 6px) solid #0f766e;
                text-transform: uppercase;
            }
            .tv-cnt {
                background: #1e3a40;
                color: #5eead4;
                padding: 2px clamp(7px, 0.6vw, 16px);
                border-radius: 999px;
                font-size: clamp(11px, 0.8vw, 21px);
                flex-shrink: 0;
            }
            .tv-card {
                background: #132a2e;
                border: 1px solid #26484f;
                border-left: clamp(4px, 0.35vw, 9px) solid #5eead4;
                border-radius: 8px;
                padding: clamp(8px, 0.75vw, 20px) clamp(10px, 0.85vw, 22px);
                margin-bottom: clamp(8px, 0.7vw, 18px);
            }
            .tv-reg {
                font-size: clamp(15px, 1.2vw, 34px);
                font-weight: 900;
                color: #ffffff;
                letter-spacing: 0.4px;
                word-break: break-word;
            }
            .tv-sub {
                font-size: clamp(11.5px, 0.82vw, 22px);
                color: #cbd5e1;
                margin-top: 3px;
                white-space: nowrap;
                overflow: hidden;
                text-overflow: ellipsis;
            }
            .tv-meta {
                display: flex;
                justify-content: space-between;
                gap: 6px;
                font-size: clamp(10.5px, 0.72vw, 19px);
                color: #94a3b8;
                margin-top: clamp(6px, 0.6vw, 14px);
                padding-top: clamp(5px, 0.5vw, 12px);
                border-top: 1px solid rgba(255,255,255,0.08);
            }
            .tv-empty {
                text-align: center;
                color: #64748b;
                font-size: clamp(11px, 0.8vw, 20px);
                padding: clamp(18px, 2vw, 48px) 0;
            }
        </style>
        <div class="tv-board-wrap">
            <div class="tv-top">
                <div>
                    <div class="tv-title">LIVE WORKSHOP FLOOR CONTROL WALLBOARD</div>
                    <div class="tv-subhdr">Auto-refreshing every 20s &bull; Optimized for 32&quot;&ndash;100&quot; Displays &bull; Pricing Hidden</div>
                </div>
                <div class="tv-kpis" id="tv-kpis"></div>
                <div class="tv-right-grp">
                    <div id="tv-clock" class="tv-clock"></div>
                    <button type="button" id="tv-btn-exit-fs" class="tv-exit-fs">Exit Full Screen</button>
                </div>
            </div>
            <div class="tv-cols" id="tv-cols"></div>
        </div>
    `);

    document.getElementById("tv-btn-exit-fs")?.addEventListener("click", toggleTvFullScreen);

    const stages = [
        { key: "Check-In", label: "Check-In", color: "#38bdf8", match: ["Check-In", "Draft"] },
        { key: "Waiting Quote", label: "Waiting Quote", color: "#a855f7", match: ["Waiting Quote Approval"] },
        { key: "In Progress", label: "In Progress", color: "#0284c7", match: ["Approved / In Progress", "In Progress"] },
        { key: "Waiting Parts", label: "Waiting Parts", color: "#f59e0b", match: ["Waiting Parts"] },
        { key: "Quality Control", label: "Quality Control", color: "#06b6d4", match: ["Outgoing QC", "Quality Control"] },
        { key: "Ready", label: "Ready", color: "#10b981", match: ["Ready for Collection", "Ready"] },
    ];

    const updateClock = () => {
        const el = document.getElementById("tv-clock");
        if (el) el.textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    };
    updateClock();
    setInterval(updateClock, 1000);

    const renderBoard = () => {
        frappe.call({
            method: "workshop_dealership.workshop_dealership.page.workshop_board_tv.workshop_board_tv.get_wallboard_jobs",
            callback(r) {
                const jobs = r.message || [];
                document.getElementById("tv-kpis").innerHTML = `
                    <div class="tv-kpi">Active Vehicles <b>${jobs.length}</b></div>
                    <div class="tv-kpi">In Bays <b>${jobs.filter(j => (j.status || "").includes("Progress")).length}</b></div>
                    <div class="tv-kpi">Waiting Parts <b>${jobs.filter(j => j.status === "Waiting Parts").length}</b></div>
                    <div class="tv-kpi">Ready <b>${jobs.filter(j => (j.status || "").includes("Ready")).length}</b></div>
                `;

                const colsHtml = stages.map((st) => {
                    const list = jobs.filter((j) => st.match.includes(j.status));
                    const cards = list.map((j) => `
                        <div class="tv-card" style="border-left-color:${st.color};">
                            <div class="tv-reg">${frappe.utils.escape_html(j.reg_display)}</div>
                            <div class="tv-sub">${frappe.utils.escape_html(j.model_display)}</div>
                            <div class="tv-meta">
                                <span>Tech: <b style="color:#e2e8f0;">${frappe.utils.escape_html(j.assigned_technician || "Unassigned")}</b></span>
                                <span>${frappe.utils.escape_html(j.bay_number || j.name)}</span>
                            </div>
                        </div>
                    `).join("") || `<div class="tv-empty">No vehicles</div>`;

                    return `
                        <div class="tv-col">
                            <div class="tv-col-hdr" style="border-bottom-color:${st.color};">
                                <span>${st.label}</span>
                                <span class="tv-cnt">${list.length}</span>
                            </div>
                            ${cards}
                        </div>
                    `;
                }).join("");

                document.getElementById("tv-cols").innerHTML = colsHtml;
            }
        });
    };

    renderBoard();
    setInterval(renderBoard, 20000);
};
