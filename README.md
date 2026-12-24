# Workshop & Dealership ERP (`workshop_dealership`)

**Complete Automotive Workshop, Service Bay, Parts Store & Vehicle Dealership Management for ERPNext v16.**

Built by [A1ITS](https://a1its.net), `workshop_dealership` runs 100% standalone on ERPNext v16 (and integrates seamlessly with `fleet_roadcall` when installed).

## Key Features
- **Live Workshop Control Board & 32"–100" TV Wallboard (`/desk/workshop-board`, `/desk/workshop-board-tv`):** Real-time Kanban bay tracking with edge-to-edge Full Screen kiosk mode and customer pricing privacy.
- **16-Point Vehicle Check-In & Outgoing QC (`Inspection_M` / `Inspection_Out`):** Standardized digital walkarounds with branded PDF gate passes and release certificates.
- **Customer Online Quote Approval (`/quote-approval`):** Tamper-proof WhatsApp approval links capturing Signatory Full Name, SA ID / Driver Licence / Passport, and mobile number.
- **Customer Satisfaction (CSI) Post-Service Rating (`/service-rating`):** 1–5 star WhatsApp survey links with Job Card + Vehicle Reg lookup, instant low-score manager alerts, and a **CSI Analytics & Technician Leaderboard** report.
- **Serialized Parts & Vehicle Deal Jackets:** Track tyre/battery serial warranties, digital Pick Lists, trade-in appraisals, FICA/NaTIS checklists, and SARS 15% VAT invoicing.
- **Built-In Onboarding & Staff Training Hub (`/desk/workshop-training`):** Interactive ERPNext Module Onboarding checklist and searchable role-based SOP guide.

## Installation (Frappe / ERPNext v16)
```bash
bench get-app https://github.com --branch version-16
bench --site your-site.local install-app workshop_dealership
bench --site your-site.local migrate
MIT License — Copyright (c) 2026 A1ITS (Pty) Ltd
