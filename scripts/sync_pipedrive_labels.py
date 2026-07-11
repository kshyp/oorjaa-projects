#!/usr/bin/env python3
"""Sync Pipedrive lead labels back to PostgreSQL and track discrepancies.

Run hourly via cron:
    0 * * * * cd ~/oorjaa-projects && source venv/bin/activate && python scripts/sync_pipedrive_labels.py >> logs/pipedrive_label_sync.log 2>&1
"""

import json
import logging
import os
import sys
from datetime import datetime, timezone

# Ensure DATABASE_URL is set
os.environ.setdefault("DATABASE_URL", "postgresql://oorjaa:oorjaa_db_2026@localhost:5433/oorjaa_projects")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db.connection as db
from core.pipedrive_client import (
    LEAD_LABEL_HOT,
    LEAD_LABEL_WARM,
    LEAD_LABEL_COLD,
    _api_get,
    _is_configured,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

_LABEL_MAP = {
    LEAD_LABEL_HOT: "Hot",
    LEAD_LABEL_WARM: "Warm",
    LEAD_LABEL_COLD: "Cold",
}

_ORDER = {"Cold": 1, "Warm": 2, "Hot": 3}


def _label_id_to_name(label_ids: list[str] | None) -> str:
    if not label_ids:
        return "None"
    for lid in label_ids:
        if lid in _LABEL_MAP:
            return _LABEL_MAP[lid]
    return "None"


def _classify_discrepancy(bot_label: str, sales_label: str) -> str:
    bot_score = _ORDER.get(bot_label, 0)
    sales_score = _ORDER.get(sales_label, 0)
    if bot_score > sales_score:
        return "bot_over"
    if bot_score < sales_score:
        return "bot_under"
    return "match"


def _get_bot_leads() -> list[dict]:
    """Paginate through bot-created leads in Pipedrive (title contains 'DC June 2026')."""
    all_leads = []
    start = 0
    limit = 100
    while True:
        result = _api_get("/leads", {"limit": limit, "start": start})
        if not result.get("success"):
            logger.error("Failed to fetch leads: %s", result.get("error"))
            break
        leads = result.get("data", []) or []
        # Only keep bot-created leads
        for lead in leads:
            title = lead.get("title", "")
            if "DC June 2026" in title:
                all_leads.append(lead)
        pagination = result.get("additional_data", {}).get("pagination", {})
        if not pagination.get("more_items_in_collection"):
            break
        start = pagination.get("next_start", start + limit)
    return all_leads


def _get_conversations_with_lead_ids() -> dict[str, dict]:
    """Return mapping of pipedrive_lead_id -> conversation dict."""
    conn = db.get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, phone, context FROM conversations WHERE context->>'pipedrive_lead_id' IS NOT NULL")
    rows = cursor.fetchall()
    conn.close()

    mapping = {}
    for row in rows:
        ctx = row["context"]
        if isinstance(ctx, str):
            ctx = json.loads(ctx)
        lead_id = ctx.get("pipedrive_lead_id")
        if lead_id:
            mapping[str(lead_id)] = {
                "id": row["id"],
                "phone": row["phone"],
                "context": ctx,
            }
    return mapping


def sync_labels() -> dict:
    """Main sync routine. Returns summary stats."""
    if not _is_configured():
        logger.error("Pipedrive not configured — skipping sync")
        return {"error": "not configured"}

    leads = _get_bot_leads()
    conv_map = _get_conversations_with_lead_ids()

    stats = {
        "total_leads_checked": len(leads),
        "matched": 0,
        "discrepancies": 0,
        "bot_over": 0,
        "bot_under": 0,
        "updated": 0,
    }

    for lead in leads:
        lead_id = str(lead.get("id"))
        if lead_id not in conv_map:
            continue

        conv = conv_map[lead_id]
        ctx = conv["context"]
        sales_label = _label_id_to_name(lead.get("label_ids"))
        bot_label = ctx.get("pipedrive_label", "Unknown")

        # Skip if no change
        prev_sales_label = ctx.get("sales_label")
        if prev_sales_label == sales_label:
            stats["matched"] += 1
            continue

        discrepancy = _classify_discrepancy(bot_label, sales_label)
        ctx["sales_label"] = sales_label
        ctx["bot_label"] = bot_label
        ctx["discrepancy"] = discrepancy
        ctx["label_synced_at"] = datetime.now(timezone.utc).isoformat()

        db.update_conversation(conv["phone"], context=ctx)
        db.log_event(
            conv["id"],
            "label_discrepancy" if discrepancy != "match" else "label_sync",
            bot_label,
            sales_label,
            {"discrepancy": discrepancy, "lead_id": lead_id},
        )

        stats["updated"] += 1
        if discrepancy != "match":
            stats["discrepancies"] += 1
            if discrepancy == "bot_over":
                stats["bot_over"] += 1
            else:
                stats["bot_under"] += 1

            logger.info(
                "Discrepancy detected: conv=%s bot=%s sales=%s type=%s",
                conv["id"], bot_label, sales_label, discrepancy,
            )

    return stats


def main():
    logger.info("Starting Pipedrive label sync")
    stats = sync_labels()
    logger.info("Sync complete: %s", stats)


if __name__ == "__main__":
    main()
