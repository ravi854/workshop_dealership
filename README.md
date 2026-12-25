# Workshop & Dealership ERP (`workshop_dealership`)

**Complete Automotive Workshop, Service Bay, Parts Store & Vehicle Dealership Management for ERPNext v16.**

Built by [A1ITS](https://a1its.net), `workshop_dealership` extends your base [`workshop`](https://github.com) inspection app on ERPNext v16 (and integrates seamlessly with [`fleet_roadcall`](https://github.com) when installed).

## Key Features
- **Live Workshop Control Board & 32"–100" TV Wallboard (`/desk/workshop-board`, `/desk/workshop-board-tv`):** Real-time Kanban bay tracking with edge-to-edge Full Screen kiosk mode and customer pricing privacy.
- **AI-Assisted Vehicle Body Damage Inspection (`Inspection_M`):** Configurable Enable/Disable AI Vision toggle (**Google Gemini** or **OpenAI**) that scans check-in photos for scratches, dents, panel disjoints, and cracks, draws bounding-box markers on annotated images, and auto-populates damage notes.
- **16-Point Check-In, Outgoing QC & Side-by-Side Before/After Photos (`Inspection_M` / `Inspection_Out`):** Standardized digital walkarounds with 6-angle Before-Admission and 4-angle After-Repair evidence rendered side-by-side on release certificates, WhatsApp quotes, and e-sign pages.
- **Customer Online Quote Approval (`/quote-approval`):** Tamper-proof WhatsApp approval links with anti-spam protection, Before-Admission inspection photos, and Signatory Full Name, ID/Driver Licence/Passport, and mobile capture.
- **Customer Satisfaction (CSI) Post-Service Rating (`/service-rating`):** 1–5 star WhatsApp survey links with Job Card + Vehicle Reg lookup, instant low-score manager alerts, and a **CSI Analytics & Technician Leaderboard** report.
- **Serialized Parts, Vehicle Deal Jackets & Built-In SOPs (`/desk/workshop-training`):** Serial warranty tracking for tyres/batteries, vehicle trade-ins & deal jackets, native `Module Onboarding`, and a searchable role-based staff training hub.

## Installation (Frappe / ERPNext v16)
Install the base **`workshop`** inspection app first, followed by **`workshop_dealership`**:

```bash
# 1. Install base Workshop & Inspection app (provides Inspection_M & Inspection_Out)
bench get-app https://github.com --branch version-16
bench --site your-site.local install-app workshop

# 2. Install Workshop & Dealership ERP
bench get-app https://github.com --branch version-16
bench --site your-site.local install-app workshop_dealership

bench --site your-site.local migrate

License

MIT License — Copyright (c) 2026 A1ITS (Pty) Ltd
