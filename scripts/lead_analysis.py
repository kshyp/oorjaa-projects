"""
Lead & Conversation Analysis for Oorjaa WhatsApp Concierge.

Reads local PostgreSQL conversations + Pipedrive leads/notes, then produces:
- lead_analysis_report.md
- sales_priority_list.csv
- false_leads_to_close.csv
- hot_untouched_leads.csv
"""

import csv
import json
import os
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

import psycopg2
from psycopg2.extras import RealDictCursor
import requests

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://oorjaa:oorjaa_db_2026@localhost:5433/oorjaa_projects")
PIPEDRIVE_TOKEN = os.environ.get("PIPEDRIVE_API_TOKEN", "")
if not PIPEDRIVE_TOKEN:
    raise RuntimeError("PIPEDRIVE_API_TOKEN environment variable is required")
BASE_URL = "https://api.pipedrive.com/v1"

LABEL_HOT = "2a9a3576-4b8a-445c-83f6-94bd875e8af9"
LABEL_WARM = "43744a92-d818-476a-baed-9e7ceb4382ca"
LABEL_COLD = "ef7b0ec5-324a-4af4-8dd1-0b565c8ae1de"

OUT_DIR = "/home/azureuser/oorjaa-projects/analysis_output"
os.makedirs(OUT_DIR, exist_ok=True)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def normalize_phone(phone: str | None) -> str:
    if not phone:
        return ""
    return re.sub(r"\D", "", str(phone))


def label_name(label_ids: list[str] | None) -> str:
    if not label_ids:
        return "None"
    if LABEL_HOT in label_ids:
        return "Hot"
    if LABEL_WARM in label_ids:
        return "Warm"
    if LABEL_COLD in label_ids:
        return "Cold"
    return "None"


def safe_json(value: Any, default: Any = None) -> Any:
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return default if default is not None else {}
    return default if default is not None else {}


def parse_dt(value: str | datetime | None) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------------------
# Data fetching
# ---------------------------------------------------------------------------
def get_db_conn():
    conn = psycopg2.connect(DATABASE_URL)
    conn.cursor_factory = RealDictCursor
    return conn


def fetch_local_data():
    conn = get_db_conn()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM conversations")
    conversations = [dict(r) for r in cursor.fetchall()]
    for c in conversations:
        c["context"] = safe_json(c.get("context"), {})

    cursor.execute("SELECT * FROM messages ORDER BY timestamp")
    messages = [dict(r) for r in cursor.fetchall()]

    cursor.execute("SELECT * FROM customer_profiles")
    profiles = {p["conversation_id"]: dict(p) for p in cursor.fetchall()}
    for p in profiles.values():
        for key in ["style_preferences", "material_preferences", "style_avoids", "material_avoids", "objections"]:
            p[key] = safe_json(p.get(key), [])

    cursor.execute("SELECT * FROM events ORDER BY created_at")
    events = [dict(r) for r in cursor.fetchall()]

    conn.close()
    return conversations, messages, profiles, events


def pipedrive_get(endpoint: str, params: dict | None = None) -> dict:
    p = params or {}
    p["api_token"] = PIPEDRIVE_TOKEN
    resp = requests.get(BASE_URL + endpoint, params=p, timeout=30)
    return resp.json()


def fetch_pipedrive_leads():
    all_leads = []
    start = 0
    while True:
        data = pipedrive_get("/leads", {"archived_status": "not_archived", "start": start, "limit": 500, "sort": "add_time DESC"})
        if not data.get("success"):
            break
        all_leads.extend(data.get("data") or [])
        pagination = data.get("additional_data", {}).get("pagination", {})
        if not pagination.get("more_items_in_collection"):
            break
        start = pagination.get("next_start", start + 500)
    return all_leads


def fetch_pipedrive_notes_for_lead(lead_id: str) -> list[dict]:
    data = pipedrive_get("/notes", {"lead_id": lead_id, "limit": 100, "sort": "add_time DESC"})
    if not data.get("success"):
        return []
    return data.get("data") or []


# ---------------------------------------------------------------------------
# Sales-note categorization
# ---------------------------------------------------------------------------
FALSE_PATTERNS = [
    "not potential", "vendor", "supplier", "dealer", "electrician", "painting",
    "false ceiling", "modular kitchen", "does not exist", "wrong number",
    "inactive", "not in service", "showroom", "looking to sell", "selling",
    "partnership", "partnership at no cost", "reselling", "dealership",
    "import export", "scouting for vendors", "browsing", "just browsing",
    "no requirement", "dead lead"
]
NO_RESPONSE_PATTERNS = [
    "no response", "disconnected", "not answering", "not answer", "call back",
    "callback", "busy", "will call back", "could not connect", "unreachable",
    "did not pick", "didn't pick", "no answer", "not picking", "returned the call"
]
INTEREST_PATTERNS = [
    "interested", "shared reference", "requirement", "planning to finalise",
    "finalise", "in discussion", "discussion", "proposal", "budget constraints",
    "follow-up", "follow up", "spoke with", "spoke to", "chandelier", "lighting requirement",
    "evaluating", "review", "catalogue shared", "website link", "options shared"
]
ORDER_PATTERNS = [
    "placing an order", "placed order", "payment", "paid", "closed won",
    "purchased", "bought", "order online"
]
LOST_PATTERNS = [
    "purchased from another vendor", "bought from", "already purchased",
    "not interested", "not looking", "no active requirement", "closed lost"
]


def categorize_sales_note(content: str) -> str:
    text = content.lower()
    if any(p in text for p in LOST_PATTERNS):
        return "Lost / Purchased elsewhere"
    if any(p in text for p in ORDER_PATTERNS):
        return "Order intent / Purchase"
    if any(p in text for p in FALSE_PATTERNS):
        return "False lead / Vendor / Not potential"
    if any(p in text for p in NO_RESPONSE_PATTERNS):
        return "No response / Unreachable"
    if any(p in text for p in INTEREST_PATTERNS):
        return "Interested / In discussion"
    return "Other / General follow-up"


# ---------------------------------------------------------------------------
# Main analysis
# ---------------------------------------------------------------------------
def analyze():
    print("Fetching local data...")
    conversations, messages, profiles, events = fetch_local_data()

    print("Fetching Pipedrive data...")
    pipedrive_leads = fetch_pipedrive_leads()

    # Build phone -> conversation map
    conv_by_phone = {normalize_phone(c["phone"]): c for c in conversations}
    conv_by_id = {c["id"]: c for c in conversations}

    # Build messages by conversation
    msgs_by_conv = defaultdict(list)
    for m in messages:
        msgs_by_conv[m["conversation_id"]].append(m)

    # Build Pipedrive lookup maps
    lead_by_id = {l["id"]: l for l in pipedrive_leads}
    leads_by_phone = {}
    for l in pipedrive_leads:
        # Person phone lookup requires separate fetch; do lazily
        leads_by_phone.setdefault(l.get("person_id"), []).append(l)

    # Fetch persons for phone mapping
    print("Fetching Pipedrive persons...")
    persons = []
    start = 0
    while True:
        data = pipedrive_get("/persons", {"start": start, "limit": 500, "sort": "add_time DESC"})
        if not data.get("success"):
            break
        persons.extend(data.get("data") or [])
        pagination = data.get("additional_data", {}).get("pagination", {})
        if not pagination.get("more_items_in_collection"):
            break
        start = pagination.get("next_start", start + 500)

    person_by_id = {p["id"]: p for p in persons}

    # Enrich leads with local conversation + sales notes
    print("Fetching sales notes and cross-referencing...")
    enriched = []
    for lead in pipedrive_leads:
        lead_id = lead["id"]
        person_id = lead.get("person_id")
        person = person_by_id.get(person_id) if person_id else None
        phone = ""
        if person and person.get("phone"):
            phone = normalize_phone(person["phone"][0].get("value", ""))
        conv = conv_by_phone.get(phone)
        profile = profiles.get(conv["id"]) if conv else None

        notes = fetch_pipedrive_notes_for_lead(lead_id)
        sales_notes = []
        bot_notes = []
        for note in notes:
            content = note.get("content", "") or ""
            if "WhatsApp Lead Summary" in content or "**Trigger:**" in content or "Source:** Design Concierge" in content:
                bot_notes.append(note)
            else:
                sales_notes.append(note)

        sales_note_categories = [categorize_sales_note(n.get("content", "")) for n in sales_notes]
        first_sales_note_time = sales_notes[-1].get("add_time") if sales_notes else None

        enriched.append({
            "lead_id": lead_id,
            "title": lead.get("title", ""),
            "owner_id": lead.get("owner_id"),
            "creator_id": lead.get("creator_id"),
            "label": label_name(lead.get("label_ids")),
            "value": lead.get("value", {}),
            "expected_close_date": lead.get("expected_close_date"),
            "was_seen": lead.get("was_seen", False),
            "add_time": lead.get("add_time"),
            "visible_to": lead.get("visible_to"),
            "person_id": person_id,
            "person_visible_to": person.get("visible_to") if person else None,
            "phone": phone,
            "conversation": conv,
            "profile": profile,
            "message_count": len(msgs_by_conv.get(conv["id"], [])) if conv else 0,
            "inbound_count": sum(1 for m in msgs_by_conv.get(conv["id"], []) if m["direction"] == "inbound") if conv else 0,
            "outbound_count": sum(1 for m in msgs_by_conv.get(conv["id"], []) if m["direction"] == "outbound") if conv else 0,
            "last_message_time": max((m["timestamp"] for m in msgs_by_conv.get(conv["id"], [])), default=None) if conv else None,
            "bot_notes": len(bot_notes),
            "sales_notes": len(sales_notes),
            "sales_note_categories": sales_note_categories,
            "first_sales_note_time": first_sales_note_time,
            "latest_sales_note_time": sales_notes[0].get("add_time") if sales_notes else None,
        })

    # Also include local conversations without Pipedrive lead
    local_only = []
    for conv in conversations:
        phone = normalize_phone(conv["phone"])
        if not any(e["phone"] == phone for e in enriched):
            profile = profiles.get(conv["id"])
            msgs = msgs_by_conv.get(conv["id"], [])
            local_only.append({
                "lead_id": None,
                "title": f"Local only | {conv.get('name') or 'Unknown'} | {conv['phone']}",
                "owner_id": None,
                "label": conv.get("context", {}).get("pipedrive_label", "Unknown"),
                "phone": phone,
                "conversation": conv,
                "profile": profile,
                "message_count": len(msgs),
                "inbound_count": sum(1 for m in msgs if m["direction"] == "inbound"),
                "outbound_count": sum(1 for m in msgs if m["direction"] == "outbound"),
                "last_message_time": max((m["timestamp"] for m in msgs), default=None),
                "sales_notes": 0,
                "sales_note_categories": [],
            })

    all_records = enriched + local_only
    print(f"Total records: {len(all_records)} ({len(enriched)} Pipedrive, {len(local_only)} local-only)")

    # -----------------------------------------------------------------------
    # Analytics
    # -----------------------------------------------------------------------
    dc_records = [r for r in all_records if "DC June 2026" in r["title"]]

    # Funnel from local stage
    stage_order = ["welcomed", "discovering_project", "design_exploration", "portfolio_shown", "proposal_requested", "human_handoff", "site_visit_scheduled", "closed_won", "closed_lost", "out_of_scope", "cold_nurture", "resting"]
    stage_counts = Counter()
    for r in all_records:
        conv = r.get("conversation")
        if conv:
            stage = conv.get("stage") or conv.get("context", {}).get("stage") or "unknown"
        else:
            stage = "unknown"
        stage_counts[stage] += 1

    # Label distribution
    label_counts = Counter(r["label"] for r in all_records)

    # Temperature distribution
    temp_counts = Counter()
    for r in all_records:
        ctx = r.get("conversation", {}).get("context", {}) if r.get("conversation") else {}
        temp_counts[ctx.get("lead_temperature", "unknown")] += 1

    # Persona, space type, project type distributions
    persona_counts = Counter()
    space_counts = Counter()
    project_counts = Counter()
    for r in all_records:
        ctx = r.get("conversation", {}).get("context", {}) if r.get("conversation") else {}
        persona = ctx.get("client_persona", "")
        if persona:
            persona_counts[persona] += 1
        space = ctx.get("detected_space_type", "")
        if space:
            space_counts[space] += 1
        project = ctx.get("detected_project_type", "")
        if project:
            project_counts[project] += 1

    # Message engagement distribution
    msg_counts = [r["message_count"] for r in all_records]
    avg_messages = sum(msg_counts) / len(msg_counts) if msg_counts else 0
    engagement_buckets = {
        "0 messages": sum(1 for x in msg_counts if x == 0),
        "1-3 messages": sum(1 for x in msg_counts if 1 <= x <= 3),
        "4-7 messages": sum(1 for x in msg_counts if 4 <= x <= 7),
        "8-15 messages": sum(1 for x in msg_counts if 8 <= x <= 15),
        "16+ messages": sum(1 for x in msg_counts if x >= 16),
    }

    # Sales engagement
    has_sales_note = [r for r in all_records if r["sales_notes"] > 0]
    hot_no_note = [r for r in all_records if r["label"] == "Hot" and r["sales_notes"] == 0]
    warm_no_note = [r for r in all_records if r["label"] == "Warm" and r["sales_notes"] == 0]

    # False lead list
    false_leads = []
    for r in all_records:
        conv = r.get("conversation")
        ctx = conv.get("context", {}) if conv else {}
        stage = conv.get("stage") if conv else ctx.get("stage", "")
        if stage == "out_of_scope":
            false_leads.append(r)
            continue
        for cat in r.get("sales_note_categories", []):
            if cat == "False lead / Vendor / Not potential":
                false_leads.append(r)
                break

    # Hot untouched
    hot_untouched = [r for r in all_records if r["label"] in ("Hot", "Warm") and r["sales_notes"] == 0]

    # Recent / stale handoffs
    now = datetime.now(timezone.utc)
    handoff_stale = []
    for r in all_records:
        conv = r.get("conversation")
        ctx = conv.get("context", {}) if conv else {}
        if (conv.get("stage") if conv else ctx.get("stage")) == "human_handoff" and r["sales_notes"] == 0:
            last_contact = ctx.get("last_contact")
            dt = parse_dt(last_contact)
            if dt and (now - dt).total_seconds() > 48 * 3600:
                handoff_stale.append(r)

    # Owner coverage
    owner_coverage = Counter(r["owner_id"] for r in all_records if r.get("owner_id"))

    # -----------------------------------------------------------------------
    # Generate report
    # -----------------------------------------------------------------------
    report_path = os.path.join(OUT_DIR, "lead_analysis_report.md")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("# Oorjaa WhatsApp Concierge — Lead Analysis Report\n\n")
        f.write(f"_Generated: {now.isoformat()}_{'Z' if now.tzinfo else ''}_\n\n")

        f.write("## Executive Summary\n\n")
        f.write(f"- **Total conversations in local DB:** {len(conversations)}\n")
        f.write(f"- **Total messages:** {len(messages)}\n")
        f.write(f"- **Pipedrive leads synced:** {len(pipedrive_leads)}\n")
        f.write(f"- **Leads titled 'DC June 2026':** {len(dc_records)}\n")
        f.write(f"- **Leads with sales-team notes:** {len(has_sales_note)}\n")
        f.write(f"- **Hot leads never touched by sales:** {len(hot_no_note)}\n")
        f.write(f"- **Warm leads never touched by sales:** {len(warm_no_note)}\n")
        f.write(f"- **False leads / vendors flagged:** {len(false_leads)}\n")
        f.write(f"- **Hot handoffs stale >48h with no sales note:** {len(handoff_stale)}\n\n")

        f.write("## 1. Pipeline Funnel (Local Stages)\n\n")
        f.write(f"_Note: {stage_counts.get('unknown', 0)} records are Pipedrive leads with no matching local conversation, so their local stage is unknown._\n\n")
        f.write("| Stage | Count |\n|---|---|\n")
        for stage in stage_order:
            if stage in stage_counts:
                f.write(f"| {stage} | {stage_counts[stage]} |\n")
        for stage, count in stage_counts.items():
            if stage not in stage_order:
                f.write(f"| {stage} | {count} |\n")

        f.write("\n## 2. Lead Label Distribution\n\n")
        f.write("| Label | Count |\n|---|---|\n")
        for label, count in label_counts.most_common():
            f.write(f"| {label} | {count} |\n")

        f.write("\n## 3. Lead Temperature Distribution (Context)\n\n")
        f.write("| Temperature | Count |\n|---|---|\n")
        for temp, count in temp_counts.most_common():
            f.write(f"| {temp} | {count} |\n")

        f.write("\n## 4. Persona, Space Type & Project Type\n\n")
        f.write("### Persona\n\n")
        f.write("| Persona | Count |\n|---|---|\n")
        for persona, count in persona_counts.most_common():
            f.write(f"| {persona} | {count} |\n")
        f.write("\n### Space Type\n\n")
        f.write("| Space Type | Count |\n|---|---|\n")
        for space, count in space_counts.most_common(15):
            f.write(f"| {space} | {count} |\n")
        f.write("\n### Project Type\n\n")
        f.write("| Project Type | Count |\n|---|---|\n")
        for project, count in project_counts.most_common(15):
            f.write(f"| {project} | {count} |\n")

        f.write("\n## 5. Conversation Engagement\n\n")
        f.write(f"- Average messages per lead: **{avg_messages:.1f}**\n")
        f.write("- Message count distribution:\n\n")
        f.write("| Bucket | Count |\n|---|---|\n")
        for bucket, count in engagement_buckets.items():
            f.write(f"| {bucket} | {count} |\n")

        f.write("\n## 6. Sales Team Engagement\n\n")
        f.write(f"- Leads with sales notes: **{len(has_sales_note)} / {len(all_records)}** ({len(has_sales_note)/len(all_records)*100:.1f}%)\n")
        f.write(f"- Hot leads untouched: **{len(hot_no_note)}**\n")
        f.write(f"- Warm leads untouched: **{len(warm_no_note)}**\n")
        f.write("\n### Coverage by owner (Pipedrive owner_id)\n\n")
        f.write("| Owner ID | Lead Count |\n|---|---|\n")
        for owner, count in owner_coverage.most_common():
            f.write(f"| {owner} | {count} |\n")

        f.write("\n## 7. Sales Note Categories\n\n")
        cat_counts = Counter()
        for r in all_records:
            for cat in r.get("sales_note_categories", []):
                cat_counts[cat] += 1
        f.write("| Category | Count |\n|---|---|\n")
        for cat, count in cat_counts.most_common():
            f.write(f"| {cat} | {count} |\n")

        f.write("\n## 8. Immediate Action Items\n\n")
        f.write("### 8.1 Hot leads to call today\n")
        if hot_no_note:
            for r in hot_no_note[:20]:
                conv = r.get("conversation")
                ctx = conv.get("context", {}) if conv else {}
                name = ctx.get("name", "Unknown")
                stage = conv.get("stage") if conv else ctx.get("stage", "")
                f.write(f"- {name} | +{r['phone']} | stage: {stage} | msgs: {r['message_count']}\n")
        else:
            f.write("- None\n")

        f.write("\n### 8.2 Warm leads with no sales note\n")
        if warm_no_note:
            for r in warm_no_note[:20]:
                ctx = r.get("conversation", {}).get("context", {}) if r.get("conversation") else {}
                name = ctx.get("name", "Unknown")
                f.write(f"- {name} | +{r['phone']} | stage: {ctx.get('stage','')} | msgs: {r['message_count']}\n")
        else:
            f.write("- None\n")

        f.write("\n### 8.3 Stale handoffs (>48h, no sales activity)\n")
        if handoff_stale:
            for r in handoff_stale[:20]:
                conv = r.get("conversation")
                ctx = conv.get("context", {}) if conv else {}
                name = ctx.get("name", "Unknown")
                f.write(f"- {name} | +{r['phone']} | last contact: {ctx.get('last_contact','')}\n")
        else:
            f.write("- None\n")

        f.write("\n## 9. Recommendations\n\n")
        f.write("1. **Prioritize the Hot-untouched list.** These are the highest-value conversations the bot already handed off; sales should contact them within 24 hours.\n")
        f.write("2. **Review false-lead patterns.** Many sales notes identify vendors/dealers/electricians. Tighten bot out-of-scope detection or add earlier qualification questions.\n")
        f.write("3. **Follow up stale handoffs.** Leads in `human_handoff` >48h with no sales note are at risk of going cold.\n")
        f.write("4. **Reconcile local-only leads.** Some conversations exist in the local DB but not in Pipedrive; confirm sync is working or manually create leads.\n")
        f.write("5. **Address Warm leads systematically.** Large Warm pool with no sales activity represents untapped pipeline.\n")

    print(f"Report written to {report_path}")

    # -----------------------------------------------------------------------
    # CSVs
    # -----------------------------------------------------------------------
    def write_csv(filename: str, rows: list[dict], fieldnames: list[str]):
        path = os.path.join(OUT_DIR, filename)
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow(row)
        print(f"CSV written to {path}")

    # Sales priority list
    priority_rows = []
    for r in all_records:
        conv = r.get("conversation")
        ctx = conv.get("context", {}) if conv else {}
        stage = conv.get("stage") if conv else ctx.get("stage", "")
        label = r.get("label", "Unknown")
        sales_note_cats = " | ".join(r.get("sales_note_categories", []))

        # Determine priority tier
        if label == "Hot" and r["sales_notes"] == 0:
            tier = "P1 - Hot untouched"
        elif label == "Warm" and r["sales_notes"] == 0:
            tier = "P2 - Warm untouched"
        elif stage == "human_handoff" and r["sales_notes"] == 0:
            tier = "P3 - Stale handoff"
        elif any(c == "Interested / In discussion" for c in r.get("sales_note_categories", [])):
            tier = "P4 - Re-engage interest"
        elif any(c == "No response / Unreachable" for c in r.get("sales_note_categories", [])):
            tier = "P5 - Retry unreachable"
        elif any(c == "False lead / Vendor / Not potential" for c in r.get("sales_note_categories", [])):
            tier = "P6 - Close / Out of scope"
        else:
            tier = "P7 - Nurture / Monitor"

        priority_rows.append({
            "priority_tier": tier,
            "name": ctx.get("name", "Unknown"),
            "phone": r["phone"],
            "lead_id": r.get("lead_id", ""),
            "pipedrive_title": r.get("title", ""),
            "stage": stage,
            "label": label,
            "owner_id": r.get("owner_id", ""),
            "message_count": r["message_count"],
            "inbound_count": r["inbound_count"],
            "outbound_count": r["outbound_count"],
            "last_message_time": r.get("last_message_time", ""),
            "sales_notes": r["sales_notes"],
            "sales_note_categories": sales_note_cats,
            "detected_space_type": ctx.get("detected_space_type", ""),
            "detected_project_type": ctx.get("detected_project_type", ""),
            "persona": ctx.get("client_persona", ""),
            "recommended_action": "Call immediately" if tier.startswith("P1") else (
                "Follow up today" if tier.startswith("P2") else (
                    "Re-engage stale handoff" if tier.startswith("P3") else (
                        "Re-engage interested lead" if tier.startswith("P4") else (
                            "Retry contact" if tier.startswith("P5") else (
                                "Mark closed-lost or out_of_scope" if tier.startswith("P6") else "Nurture"
                            )
                        )
                    )
                )
            ),
        })

    priority_rows.sort(key=lambda x: x["priority_tier"])
    write_csv("sales_priority_list.csv", priority_rows, [
        "priority_tier", "name", "phone", "lead_id", "pipedrive_title", "stage", "label",
        "owner_id", "message_count", "inbound_count", "outbound_count", "last_message_time",
        "sales_notes", "sales_note_categories", "detected_space_type", "detected_project_type",
        "persona", "recommended_action"
    ])

    # False leads
    false_rows = []
    for r in false_leads:
        ctx = r.get("conversation", {}).get("context", {}) if r.get("conversation") else {}
        reason = "out_of_scope stage"
        for cat in r.get("sales_note_categories", []):
            if cat == "False lead / Vendor / Not potential":
                reason = "sales flagged as vendor/not potential"
                break
        false_rows.append({
            "name": ctx.get("name", "Unknown"),
            "phone": r["phone"],
            "lead_id": r.get("lead_id", ""),
            "pipedrive_title": r.get("title", ""),
            "label": r.get("label", ""),
            "stage": ctx.get("stage", ""),
            "reason": reason,
            "sales_note_preview": " | ".join(r.get("sales_note_categories", []))[:200],
        })
    write_csv("false_leads_to_close.csv", false_rows, [
        "name", "phone", "lead_id", "pipedrive_title", "label", "stage", "reason", "sales_note_preview"
    ])

    # Hot untouched
    hot_untouched_rows = []
    for r in hot_untouched:
        ctx = r.get("conversation", {}).get("context", {}) if r.get("conversation") else {}
        hot_untouched_rows.append({
            "name": ctx.get("name", "Unknown"),
            "phone": r["phone"],
            "lead_id": r.get("lead_id", ""),
            "pipedrive_title": r.get("title", ""),
            "label": r.get("label", ""),
            "stage": ctx.get("stage", ""),
            "message_count": r["message_count"],
            "last_message_time": r.get("last_message_time", ""),
            "owner_id": r.get("owner_id", ""),
        })
    write_csv("hot_untouched_leads.csv", hot_untouched_rows, [
        "name", "phone", "lead_id", "pipedrive_title", "label", "stage", "message_count", "last_message_time", "owner_id"
    ])

    print("\nAnalysis complete.")


if __name__ == "__main__":
    analyze()
