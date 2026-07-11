#!/usr/bin/env python3
"""Classify hot leads by space type from conversation text and context."""

import os
import sys
import json
import re
from collections import defaultdict

os.environ.setdefault("DATABASE_URL", "postgresql://oorjaa:oorjaa_db_2026@localhost:5433/oorjaa_projects")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db.connection as db

# Classification keywords
SPACE_TYPE_KEYWORDS = {
    "Home / Residential": [
        "home", "house", "residence", "residential", "villa", "apartment", "flat",
        "bungalow", "townhouse", "penthouse", "farmhouse", "living room", "bedroom",
        "dining room", "kitchen", "hall", "staircase", "foyer", "lobby", "balcony",
        "my home", "my house", "new house", "own house", "interior", "renovation",
        "personal", "family", "parents", "in-laws", "guest room", "study room",
    ],
    "Restaurant / Cafe / Bar": [
        "restaurant", "cafe", "coffee shop", "bar", "pub", "lounge", "bistro",
        "diner", "eatery", "food", "kitchen", "dining", "brewery", "winery",
        "bakery", "cloud kitchen", "dark kitchen", "qsr", "fast food",
    ],
    "Hotel / Resort / Hospitality": [
        "hotel", "resort", "hospitality", "guest house", "guesthouse", "homestay",
        "bnb", "airbnb", "boutique hotel", "5 star", "five star", "lodging",
        "inn", "motel", "hostel", "spa", "wellness center", "retreat",
        "club house", "clubhouse", "beach resort", "hill resort", "farm stay",
    ],
    "Office / Commercial / Retail": [
        "office", "commercial", "retail", "shop", "store", "showroom", "mall",
        "workspace", "co-working", "coworking", "corporate", "headquarters",
        "hq", "studio", "workplace", "it park", "business park", "startup",
        "salon", "clinic", "pharmacy", "diagnostic", "hospital", "medical",
        "gym", "fitness", "yoga", "wellness", "sports", "stadium",
    ],
    "Wedding / Event / Exhibition": [
        "wedding", "marriage", "event", "exhibition", "trade show", "fair",
        "conference", "banquet", "party", "celebration", "function hall",
        "community hall", "convention", "fest", "festival", "mela",
    ],
    "Architect / Designer / Project": [
        "architect", "architecture", "interior designer", "designer", "interior",
        "project", "consultant", "contractor", "builder", "developer",
        "real estate", "realtor", "construction", "civil", "structural",
        "landscape", "landscaping", "exterior", "facade", "elevation",
    ],
    "Bulk / Export / Dealer": [
        "bulk", "wholesale", "export", "importer", "dealer", "distributor",
        "reseller", "trader", "trading", "supplier", "vendor", "manufacturer",
        "factory", "production", "oem", "b2b", "corporate gift", "institutional",
        "project supplier", "project dealer", "lighting dealer", "lighting supplier",
        "buy in bulk", "large quantity", "moq", "container", "shipment",
    ],
    "Outdoor / Landscape / Garden": [
        "outdoor", "garden", "landscape", "terrace", "patio", "deck", "courtyard",
        "lawn", "park", "pathway", "driveway", "entrance", "gate", "boundary",
        "compound", "perimeter", "street", "public", "municipal",
    ],
}


def classify_by_text(text: str) -> str | None:
    """Classify space type from free text."""
    if not text:
        return None
    lowered = text.lower()
    scores = defaultdict(int)
    for category, keywords in SPACE_TYPE_KEYWORDS.items():
        for kw in keywords:
            if kw in lowered:
                scores[category] += 1
    if scores:
        return max(scores, key=scores.get)
    return None


def get_recent_messages(conversation_id: int, limit: int = 15) -> list[str]:
    """Get recent message contents for classification."""
    conn = db.get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT content, caption FROM messages WHERE conversation_id = %s ORDER BY timestamp DESC LIMIT %s",
        (conversation_id, limit),
    )
    rows = cursor.fetchall()
    conn.close()
    texts = []
    for row in rows:
        text = row["content"] or row["caption"] or ""
        if text and text != "(media)":
            texts.append(text)
    return texts


def get_all_hot_leads() -> list[dict]:
    """Get all hot leads from DB."""
    conn = db.get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, phone, name, stage, context, created_at, updated_at
        FROM conversations
        WHERE (context->>'lead_temperature' = 'hot' OR stage = 'human_handoff')
          AND stage NOT IN ('out_of_scope', 'resting', 'closed_lost')
        ORDER BY id
    """)
    rows = cursor.fetchall()
    conn.close()

    leads = []
    for row in rows:
        ctx = row["context"]
        if isinstance(ctx, str):
            ctx = json.loads(ctx)
        leads.append({
            "id": row["id"],
            "phone": row["phone"],
            "name": row["name"],
            "stage": row["stage"],
            "context": ctx,
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        })
    return leads


def classify_leads(leads: list[dict]) -> dict:
    """Classify all leads by space type."""
    categories = defaultdict(list)
    unclassified = []

    for lead in leads:
        ctx = lead["context"]
        texts = []

        # 1. Use detected fields from context
        detected_type = ctx.get("detected_project_type") or ""
        detected_space = ctx.get("detected_space_type") or ""
        if detected_type:
            texts.append(detected_type)
        if detected_space:
            texts.append(detected_space)

        # 2. Get recent messages for richer classification
        msgs = get_recent_messages(lead["id"], limit=20)
        texts.extend(msgs)

        combined = " ".join(texts)
        category = classify_by_text(combined)

        if category:
            lead["classification_source"] = "messages" if msgs else "context"
            categories[category].append(lead)
        else:
            unclassified.append(lead)

    return dict(categories), unclassified


def build_report(categories: dict, unclassified: list) -> str:
    lines = [
        "=" * 80,
        "  HOT LEADS CLASSIFIED BY SPACE TYPE",
        "=" * 80,
        "",
    ]

    total = sum(len(v) for v in categories.values()) + len(unclassified)
    lines.append(f"Total hot leads: {total}")
    lines.append("")

    # Sort categories by count descending
    for category in sorted(categories, key=lambda k: len(categories[k]), reverse=True):
        leads = categories[category]
        lines.append(f"\n{'─' * 80}")
        lines.append(f"  {category} ({len(leads)} leads)")
        lines.append(f"{'─' * 80}")
        for lead in leads:
            name = lead["name"] or "(no name)"
            phone = lead["phone"]
            stage = lead["stage"]
            ctx = lead["context"]
            location = ctx.get("detected_location") or ""
            loc_str = f" | {location}" if location else ""
            lines.append(f"    • {name} | {phone}{loc_str} | stage: {stage}")

    if unclassified:
        lines.append(f"\n{'─' * 80}")
        lines.append(f"  Unclassified / Unknown ({len(unclassified)} leads)")
        lines.append(f"{'─' * 80}")
        for lead in unclassified:
            name = lead["name"] or "(no name)"
            phone = lead["phone"]
            stage = lead["stage"]
            lines.append(f"    • {name} | {phone} | stage: {stage}")

    lines.append("")
    lines.append("=" * 80)
    return "\n".join(lines)


def main():
    leads = get_all_hot_leads()
    categories, unclassified = classify_leads(leads)
    report = build_report(categories, unclassified)
    print(report)

    # Save to file
    import datetime
    date_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d")
    output_path = f"hot_leads_by_space_type_{date_str}.txt"
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"\nReport saved to: {output_path}")


if __name__ == "__main__":
    main()
