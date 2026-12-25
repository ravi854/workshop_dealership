import base64
import io
import json
import os
import re
import requests
from PIL import Image, ImageDraw
import frappe
from frappe.utils import cint

PHOTO_SLOTS = [
    ("Before: Front / Bumper", "before_photo_front"),
    ("Before: Rear / Tailgate", "before_photo_rear"),
    ("Before: Left Side", "before_photo_left"),
    ("Before: Right Side", "before_photo_right"),
    ("Pre-Existing Issue #1", "before_photo_damage_1"),
    ("Pre-Existing Issue #2", "before_photo_damage_2"),
]

PROMPT_SYSTEM = (
    "You are an automotive body shop damage assessor. Inspect the vehicle image and detect ALL visible exterior body defects "
    "(scratches, dents, dings, panel disjoints/misalignments, bumper cracks, broken glass/lights, scuffs, or rust). "
    "Return ONLY valid JSON with key 'issues', a list of objects each having: "
    "'type' (Scratch, Dent, Panel Disjoint, Crack, Broken Light/Glass, Scuff, or Rust), "
    "'severity' (Minor, Moderate, or Severe), "
    "'panel' (e.g. Front Bumper, Left Front Fender, Rear Door), and "
    "'box_2d' ([ymin, xmin, ymax, xmax] normalized integers from 0 to 1000). "
    "If no damage is visible, return {\"issues\": []}."
)

@frappe.whitelist()
def is_ai_vision_enabled():
    return cint(frappe.db.get_single_value("Workshop Settings", "enable_ai_vision")) == 1

def _load_image_bytes(file_url):
    if not file_url:
        return None, None
    site_path = frappe.get_site_path()
    rel = file_url.lstrip("/")
    if rel.startswith("files/"):
        disk_path = os.path.join(site_path, "public", rel)
    elif rel.startswith("private/files/"):
        disk_path = os.path.join(site_path, rel)
    else:
        return None, None
    if not os.path.exists(disk_path):
        return None, None
    with open(disk_path, "rb") as f:
        raw = f.read()
    ext = os.path.splitext(disk_path)[1].lower()
    mime = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")
    return raw, mime

def _call_vision_model(provider, api_key, img_bytes, mime_type):
    b64 = base64.b64encode(img_bytes).decode("ascii")
    if "OpenAI" in (provider or ""):
        resp = requests.post(
            "https://openai.com",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": "gpt-4o-mini",
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": PROMPT_SYSTEM},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "Detect all exterior body issues and return JSON."},
                            {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
                        ],
                    },
                ],
                "max_tokens": 900,
            },
            timeout=35,
        )
        resp.raise_for_status()
        txt = resp.json()["choices"][0]["message"]["content"]
    else:
        url = f"https://googleapis.com{api_key}"
        resp = requests.post(
            url,
            headers={"Content-Type": "application/json"},
            json={
                "contents": [
                    {
                        "parts": [
                            {"text": PROMPT_SYSTEM},
                            {"inline_data": {"mime_type": mime_type, "data": b64}},
                        ]
                    }
                ],
                "generationConfig": {"responseMimeType": "application/json"},
            },
            timeout=35,
        )
        resp.raise_for_status()
        txt = resp.json()["candidates"][0]["content"]["parts"][0]["text"]

    m = re.search(r"\{.*\}", txt, flags=re.DOTALL)
    parsed = json.loads(m.group(0) if m else txt)
    return parsed.get("issues") or []

def _draw_damage_boxes(img_bytes, issues):
    im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    w, h = im.size
    draw = ImageDraw.Draw(im)
    line_w = max(3, int(min(w, h) * 0.006))

    sev_colors = {
        "Severe": "#dc2626",
        "Moderate": "#f59e0b",
        "Minor": "#0284c7",
    }

    for idx, item in enumerate(issues, start=1):
        box = item.get("box_2d") or []
        if len(box) != 4:
            continue
        ymin, xmin, ymax, xmax = [max(0, min(1000, int(v))) for v in box]
        x1, y1 = int((xmin / 1000.0) * w), int((ymin / 1000.0) * h)
        x2, y2 = int((xmax / 1000.0) * w), int((ymax / 1000.0) * h)
        if x2 <= x1 or y2 <= y1:
            continue

        sev = item.get("severity") or "Moderate"
        color = sev_colors.get(sev, "#dc2626")
        draw.rectangle([x1, y1, x2, y2], outline=color, width=line_w)

        label = f"#{idx} {item.get('type', 'Issue')} ({sev})"
        pad = 4
        txt_w = len(label) * 7 + pad * 2
        txt_h = 18 + pad
        ly1 = max(0, y1 - txt_h)
        draw.rectangle([x1, ly1, min(w, x1 + txt_w), ly1 + txt_h], fill=color)
        draw.text((x1 + pad, ly1 + 2), label, fill="#ffffff")

    out = io.BytesIO()
    im.save(out, format="JPEG", quality=88)
    return out.getvalue()

@frappe.whitelist()
def run_ai_body_inspection(inspection_name):
    if not inspection_name or not frappe.db.exists("Inspection_M", inspection_name):
        frappe.throw("Inspection_M record not found.")

    ws = frappe.get_single("Workshop Settings")
    if not cint(getattr(ws, "enable_ai_vision", 0)):
        frappe.throw("AI-Assisted Body Inspection is currently disabled in Workshop Settings.")

    provider = getattr(ws, "ai_vision_provider", None) or "Google Gemini (gemini-2.5-flash)"
    api_key = ""
    try:
        api_key = ws.get_password("ai_vision_api_key") or ""
    except Exception:
        api_key = ""

    if not api_key:
        frappe.throw("Please enter your AI Vision API Key (Google Gemini or OpenAI) in Workshop Settings first.")

    doc = frappe.get_doc("Inspection_M", inspection_name)
    all_findings = []
    marked_urls = []

    for slot_label, fieldname in PHOTO_SLOTS:
        url = getattr(doc, fieldname, None)
        if not url:
            continue
        raw_bytes, mime = _load_image_bytes(url)
        if not raw_bytes:
            continue

        issues = _call_vision_model(provider, api_key, raw_bytes, mime)
        if issues:
            annotated_bytes = _draw_damage_boxes(raw_bytes, issues)
            fdoc = frappe.get_doc({
                "doctype": "File",
                "file_name": f"AI_MARKED_{inspection_name}_{fieldname}.jpg",
                "attached_to_doctype": "Inspection_M",
                "attached_to_name": inspection_name,
                "content": annotated_bytes,
                "is_private": 0,
            })
            fdoc.save(ignore_permissions=True)
            marked_urls.append(fdoc.file_url)

            for it in issues:
                all_findings.append(
                    f"[{slot_label}] {it.get('type', 'Issue')} ({it.get('severity', 'Moderate')}) — {it.get('panel', 'Body Panel')}"
                )

    existing_notes = (getattr(doc, "pre_existing_damage_notes", None) or "").strip()
    if all_findings:
        ai_summary = "AI Body Scan Findings:\n• " + "\n• ".join(all_findings)
    else:
        ai_summary = "AI Body Scan Findings: No exterior scratches, dents, cracks, or panel disjoints detected."

    new_notes = f"{existing_notes}\n\n{ai_summary}".strip() if existing_notes else ai_summary
    updates = {
        "pre_existing_damage_notes": new_notes,
        "ai_damage_findings_json": json.dumps(all_findings)[:1000],
    }
    if len(marked_urls) >= 1:
        updates["ai_annotated_photo_1"] = marked_urls[0]
    if len(marked_urls) >= 2:
        updates["ai_annotated_photo_2"] = marked_urls[1]

    frappe.db.set_value("Inspection_M", inspection_name, updates, update_modified=True)
    frappe.db.commit()

    return {
        "count": len(all_findings),
        "findings": all_findings,
        "marked_urls": marked_urls,
        "summary": ai_summary,
    }
