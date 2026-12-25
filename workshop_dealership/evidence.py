import frappe

def get_inspection_out_before_after(doc):
    if isinstance(doc, str):
        doc = frappe.get_doc("Inspection_Out", doc)

    inc_name = None
    for f in doc.meta.fields:
        val = doc.get(f.fieldname)
        if isinstance(val, str) and val.strip() and frappe.db.exists("Inspection_M", val.strip()):
            inc_name = val.strip()
            break

    if not inc_name and doc.get("registration_number"):
        inc_name = frappe.db.get_value(
            "Inspection_M",
            {"registration_number": doc.get("registration_number"), "docstatus": ["<", 2]},
            "name",
            order_by="modified desc",
        )

    before_photos = []
    before_notes = ""
    if inc_name and frappe.db.exists("Inspection_M", inc_name):
        inc_doc = frappe.get_doc("Inspection_M", inc_name)
        before_notes = inc_doc.get("pre_existing_damage_notes") or ""
        for lbl, fn in [
            ("AI Marked Damage #1", "ai_annotated_photo_1"),
            ("AI Marked Damage #2", "ai_annotated_photo_2"),
            ("Before: Front / Bumper", "before_photo_front"),
            ("Before: Rear / Tailgate", "before_photo_rear"),
            ("Before: Left Side", "before_photo_left"),
            ("Before: Right Side", "before_photo_right"),
            ("Pre-Existing Issue #1", "before_photo_damage_1"),
            ("Pre-Existing Issue #2", "before_photo_damage_2"),
        ]:
            u = inc_doc.get(fn)
            if u:
                before_photos.append({"label": lbl, "url": u})

    after_photos = []
    after_notes = doc.get("outgoing_qc_photo_notes") or ""
    for lbl, fn in [
        ("After: Completed Repair #1", "after_photo_1"),
        ("After: Replaced / Worn Parts #2", "after_photo_2"),
        ("After: Exterior Release #3", "after_photo_3"),
        ("After: Dashboard / Odometer #4", "after_photo_4"),
    ]:
        u = doc.get(fn)
        if u:
            after_photos.append({"label": lbl, "url": u})

    return {
        "inc_name": inc_name or "Check-In",
        "before_photos": before_photos,
        "before_notes": before_notes,
        "after_photos": after_photos,
        "after_notes": after_notes,
    }
