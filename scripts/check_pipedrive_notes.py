#!/usr/bin/env python3
"""Check Pipedrive for sales-team notes on HOT leads.

Usage:
    cd ~/oorjaa-projects && /home/azureuser/oorjaa-concierge/venv/bin/python scripts/check_pipedrive_notes.py

Outputs a dated report to stdout and saves a copy to logs/pipedrive_notes_YYYYMMDD.txt
"""

import json
import logging
import os
import sys
from datetime import datetime, timezone

os.environ.setdefault("DATABASE_URL", "postgresql://oorjaa:oorjaa_db_2026@localhost:5433/oorjaa_projects")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.pipedrive_client import (
    LEAD_LABEL_HOT,
    _api_get,
    _is_configured,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def _get_bot_leads(label_id: str | None = None) -> list[dict]:
    """Paginate through bot-created leads in Pipedrive."""
    all_leads = []
    start = 0
    limit = 100
    while True:
        params = {"limit": limit, "start": start}
        if label_id:
            params["label_ids"] = label_id
        result = _api_get("/leads", params)
        if not result.get("success"):
            logger.error("Failed to fetch leads: %s", result.get("error"))
            break
        leads = result.get("data", []) or []
        for lead in leads:
            title = lead.get("title", "")
            if "DC June 2026" in title:
                all_leads.append(lead)
        pagination = result.get("additional_data", {}).get("pagination", {})
        if not pagination.get("more_items_in_collection"):
            break
        start = pagination.get("next_start", start + limit)
    return all_leads


def _get_notes_for_lead(lead_id: str) -> list[dict]:
    """Fetch notes attached to a specific lead."""
    result = _api_get("/notes", {"lead_id": lead_id, "sort": "add_time DESC", "limit": 50})
    if not result.get("success"):
        logger.error("Failed to fetch notes for lead %s: %s", lead_id, result.get("error"))
        return []
    return result.get("data", []) or []


def _get_person_name(person_id: int) -> str:
    """Fetch person name by ID."""
    result = _api_get(f"/persons/{person_id}")
    if result.get("success"):
        return result.get("data", {}).get("name", "Unknown")
    return "Unknown"


def build_report() -> str:
    """Build a text report of HOT leads and their sales notes."""
    if not _is_configured():
        return "Pipedrive not configured — cannot fetch notes.\n"

    hot_leads = _get_bot_leads(label_id=LEAD_LABEL_HOT)
    lines = [
        "=" * 70,
        f"  Pipedrive HOT Leads — Sales Notes Report",
        f"  Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
        "=" * 70,
        "",
        f"Total HOT leads found: {len(hot_leads)}",
        "",
    ]

    if not hot_leads:
        lines.append("No HOT leads found.")
        return "\n".join(lines)

    leads_with_notes = 0
    leads_without_notes = 0

    for lead in hot_leads:
        lead_id = str(lead.get("id"))
        title = lead.get("title", "Untitled")
        person_id = lead.get("person_id")
        person_name = _get_person_name(person_id) if person_id else "Unknown"
        add_time = lead.get("add_time", "Unknown")
        expected_close = lead.get("expected_close_date", "Not set")

        lines.append("-" * 70)
        lines.append(f"Lead: {title}")
        lines.append(f"  Pipedrive ID: {lead_id}")
        lines.append(f"  Person: {person_name}")
        lines.append(f"  Created: {add_time}")
        lines.append(f"  Expected close: {expected_close}")

        notes = _get_notes_for_lead(lead_id)
        # Filter out auto-generated bot notes (they contain "WhatsApp Lead Summary")
        sales_notes = [n for n in notes if "WhatsApp Lead Summary" not in (n.get("content") or "")]

        if sales_notes:
            leads_with_notes += 1
            lines.append(f"  Sales notes: {len(sales_notes)}")
            for i, note in enumerate(sales_notes[:5], 1):  # Show up to 5 notes
                author = note.get("user", {}).get("name", "Unknown")
                note_time = note.get("add_time", "Unknown")
                content = (note.get("content") or "").strip()
                # Strip HTML if present
                import re
                content = re.sub(r"<[^>]+>", "", content)
                lines.append(f"    Note #{i} — {author} @ {note_time}")
                lines.append(f"      {content[:400]}{'...' if len(content) > 400 else ''}")
            if len(sales_notes) > 5:
                lines.append(f"    ... and {len(sales_notes) - 5} more notes")
        else:
            leads_without_notes += 1
            lines.append("  Sales notes: None yet")

        lines.append("")

    lines.append("-" * 70)
    lines.append(f"Summary: {leads_with_notes} leads with sales notes, {leads_without_notes} without.")
    lines.append("=" * 70)
    return "\n".join(lines)


def main():
    report = build_report()
    print(report)

    # Save to dated log file
    date_str = datetime.now(timezone.utc).strftime("%Y%m%d")
    log_path = f"logs/pipedrive_notes_{date_str}.txt"
    os.makedirs("logs", exist_ok=True)
    with open(log_path, "w", encoding="utf-8") as f:
        f.write(report)
    logger.info("Report saved to %s", log_path)


if __name__ == "__main__":
    main()
