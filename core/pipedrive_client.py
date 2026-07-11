"""Pipedrive CRM client for Oorjaa WhatsApp concierge.

Creates/updates leads and persons on human handoff. Fire-and-forget from
the state machine — failures are logged but never block the user response.
"""

import logging
import os
import tempfile
from typing import Any

import requests

import config

logger = logging.getLogger(__name__)

BASE_URL = "https://api.pipedrive.com/v1"

# CTWA-Bot channel ID in Pipedrive
CTWA_BOT_CHANNEL_ID = 63

# Lead label IDs from Pipedrive
LEAD_LABEL_HOT = "2a9a3576-4b8a-445c-83f6-94bd875e8af9"
LEAD_LABEL_WARM = "43744a92-d818-476a-baed-9e7ceb4382ca"
LEAD_LABEL_COLD = "ef7b0ec5-324a-4af4-8dd1-0b565c8ae1de"

# Custom field keys for editable lead fields
CF_TIMELINE = "6e1781e4f94aed90daf60c910b738e93c0539fd1"
CF_BUDGET_INDICATION = "ba98c0f3cf65b4f7c18a0a9c5dcc8d0708f4c7b6"
CF_CALL_READINESS = "7086eb86caff26a66f9b0a9b264c1e4cb17a2e41"


def _compute_lead_label(profile: dict, context: dict, trigger: str) -> str:
    """Hybrid scoring: stage + engagement + trigger → Hot/Warm/Cold label ID.

    Hot is gated: requires genuine engagement (call_score >= 50, outbound_turns >= 3,
    filled >= 3) to prevent false positives from out-of-scope or early-turn inquiries.
    """
    stage = context.get("stage", "welcomed")
    contact_count = context.get("contact_count", 0)
    trigger_lower = trigger.lower()

    # Out-of-scope inquiries are always Cold
    if stage == "out_of_scope":
        return LEAD_LABEL_COLD

    # Compute readiness metrics for gating
    try:
        from core.lead_scoring import compute_call_readiness, get_template_progress
        call_score = compute_call_readiness(profile, context)
        filled, _ = get_template_progress(profile, context)
    except Exception:
        call_score = 0
        filled = 0

    outbound_turns = context.get("outbound_turn_count", 0)

    # HOT conditions — gated to prevent false positives
    hot_stages = {"human_handoff", "proposal_requested", "site_visit_scheduled", "budget_discussed"}
    hot_triggers = {"pricing", "visit", "project", "budget", "reescalation"}

    if stage in hot_stages:
        # All human handoffs are Hot — if the team is taking over, it's a real lead
        if stage == "human_handoff":
            return LEAD_LABEL_HOT
        return LEAD_LABEL_HOT

    if any(ht in trigger_lower for ht in hot_triggers):
        if call_score >= 50 and outbound_turns >= 3 and filled >= 3:
            return LEAD_LABEL_HOT
        elif call_score >= 40:
            return LEAD_LABEL_WARM
        else:
            return LEAD_LABEL_COLD

    if call_score >= 60:
        return LEAD_LABEL_HOT

    # WARM conditions — only if there's actual engagement (not just inferred stage from turn 1)
    warm_stages = {"portfolio_shown", "catalog_shown", "design_exploration"}
    if stage in warm_stages and contact_count >= 3:
        return LEAD_LABEL_WARM
    if contact_count >= 5:
        return LEAD_LABEL_WARM
    if call_score >= 40:
        return LEAD_LABEL_WARM

    # Default
    return LEAD_LABEL_COLD


def _api_get(endpoint: str, params: dict | None = None) -> dict:
    url = f"{BASE_URL}{endpoint}"
    p = params or {}
    p["api_token"] = config.PIPEDRIVE_API_TOKEN
    resp = requests.get(url, params=p, timeout=30)
    return resp.json()


def _api_post(endpoint: str, data: dict | None = None, files: dict | None = None) -> dict:
    url = f"{BASE_URL}{endpoint}"
    if files:
        resp = requests.post(url, params={"api_token": config.PIPEDRIVE_API_TOKEN}, data=data, files=files, timeout=30)
    else:
        resp = requests.post(url, params={"api_token": config.PIPEDRIVE_API_TOKEN}, json=data, timeout=30)
    return resp.json()


def _api_put(endpoint: str, data: dict) -> dict:
    url = f"{BASE_URL}{endpoint}"
    resp = requests.put(url, params={"api_token": config.PIPEDRIVE_API_TOKEN}, json=data, timeout=30)
    return resp.json()


def _api_patch(endpoint: str, data: dict) -> dict:
    url = f"{BASE_URL}{endpoint}"
    resp = requests.patch(url, params={"api_token": config.PIPEDRIVE_API_TOKEN}, json=data, timeout=30)
    return resp.json()


def _api_delete(endpoint: str) -> dict:
    url = f"{BASE_URL}{endpoint}"
    resp = requests.delete(url, params={"api_token": config.PIPEDRIVE_API_TOKEN}, timeout=30)
    return resp.json()


def _is_configured() -> bool:
    return bool(config.PIPEDRIVE_API_TOKEN and config.PIPEDRIVE_DEFAULT_OWNER_ID)


# ---------------------------------------------------------------------------
# Person helpers
# ---------------------------------------------------------------------------
def find_person_by_phone(phone: str) -> dict | None:
    """Search for an existing person by exact phone match."""
    clean_phone = "".join(ch for ch in phone if ch.isdigit() or ch == "+")
    result = _api_get("/persons/search", {"term": clean_phone, "fields": "phone", "exact_match": 1, "limit": 1})
    if not result.get("success"):
        return None
    items = result.get("data", {}).get("items", [])
    if items:
        return items[0]["item"]
    return None


def create_person(phone: str, profile: dict) -> dict | None:
    """Create a new person in Pipedrive."""
    name = profile.get("name", phone)
    if not name or name == phone:
        name = f"WhatsApp Lead — {phone}"
    data: dict[str, Any] = {
        "name": name,
        "phone": [{"value": phone, "primary": True, "label": "WhatsApp"}],
        "visible_to": "3",  # Entire company so any team member can convert leads
    }
    email = profile.get("email")
    if email:
        data["email"] = [{"value": email, "primary": True, "label": "Work"}]
    result = _api_post("/persons", data)
    if result.get("success"):
        return result["data"]
    logger.error("Pipedrive create person failed: %s", result.get("error"))
    return None


def find_or_create_person(phone: str, profile: dict) -> dict | None:
    person = find_person_by_phone(phone)
    if person:
        logger.info("Found existing Pipedrive person: %s (id=%s)", person.get("name"), person.get("id"))
        return person
    person = create_person(phone, profile)
    if person:
        logger.info("Created Pipedrive person: %s (id=%s)", person.get("name"), person.get("id"))
    return person


# ---------------------------------------------------------------------------
# Lead helpers
# ---------------------------------------------------------------------------
def _build_lead_title(phone: str, profile: dict, context: dict, trigger: str) -> str:
    # Name may be in context (from conversation record) or profile; fall back to Unknown
    name = context.get("name") or profile.get("name") or "Unknown"
    return f"DC June 2026 | {name} | {phone}"


def _parse_expected_close_date(timeline_text: str | None) -> str | None:
    """Parse timeline text into a YYYY-MM-DD date."""
    if not timeline_text:
        return None
    timeline = timeline_text.lower()
    from datetime import datetime, timedelta
    now = datetime.now()
    if any(w in timeline for w in ("immediate", "now", "asap", "urgent", "1 week", "one week")):
        return (now + timedelta(days=7)).strftime("%Y-%m-%d")
    if any(w in timeline for w in ("2 week", "two week", "2week")):
        return (now + timedelta(days=14)).strftime("%Y-%m-%d")
    if any(w in timeline for w in ("1 month", "one month", "30 day")):
        return (now + timedelta(days=30)).strftime("%Y-%m-%d")
    if any(w in timeline for w in ("1-3 month", "2 month", "two month", "60 day")):
        return (now + timedelta(days=60)).strftime("%Y-%m-%d")
    if any(w in timeline for w in ("3 month", "three month", "next quarter", "90 day")):
        return (now + timedelta(days=90)).strftime("%Y-%m-%d")
    if any(w in timeline for w in ("6 month", "six month", "180 day")):
        return (now + timedelta(days=180)).strftime("%Y-%m-%d")
    if any(w in timeline for w in ("1 year", "one year", "12 month", "next year")):
        return (now + timedelta(days=365)).strftime("%Y-%m-%d")
    return (now + timedelta(days=30)).strftime("%Y-%m-%d")


def _parse_budget_value(budget_text: str | None) -> int | None:
    """Map qualitative budget indication to approximate INR value."""
    if not budget_text:
        return None
    budget = budget_text.lower()
    mapping = {
        "compact": 75000,
        "small": 50000,
        "medium": 200000,
        "moderate": 200000,
        "standard": 200000,
        "large": 500000,
        "big": 500000,
        "luxury": 1000000,
        "premium": 1000000,
        "high": 1000000,
        "unlimited": 1500000,
    }
    for key, value in mapping.items():
        if key in budget:
            return value
    # Try to extract numeric value if present
    import re
    numbers = re.findall(r'[\d,]+', budget_text)
    if numbers:
        cleaned = numbers[0].replace(',', '')
        try:
            return int(cleaned)
        except ValueError:
            pass
    return None


def find_leads_for_person(person_id: int) -> list[dict]:
    """Return open leads for this person. Paginates through all leads."""
    all_leads = []
    start = 0
    limit = 100
    while True:
        result = _api_get("/leads", {"archived_status": "not_archived", "limit": limit, "start": start})
        if not result.get("success"):
            break
        leads = result.get("data", []) or []
        all_leads.extend(leads)
        pagination = result.get("additional_data", {}).get("pagination", {})
        if not pagination.get("more_items_in_collection"):
            break
        start = pagination.get("next_start", start + limit)
    return [lead for lead in all_leads if lead.get("person_id") == person_id]


def create_lead(person_id: int, phone: str, profile: dict, context: dict, trigger: str) -> dict | None:
    """Create a new Pipedrive lead."""
    title = _build_lead_title(phone, profile, context, trigger)
    owner_id = int(config.PIPEDRIVE_DEFAULT_OWNER_ID) if config.PIPEDRIVE_DEFAULT_OWNER_ID else None
    label_id = _compute_lead_label(profile, context, trigger)

    data: dict[str, Any] = {
        "title": title,
        "person_id": person_id,
        "owner_id": owner_id,
        "channel": CTWA_BOT_CHANNEL_ID,
        "label_ids": [label_id],
        "visible_to": "3",  # Entire company — so non-owner users can convert to deal
    }

    # Expected close date from timeline
    timeline = profile.get("timeline") or context.get("detected_timeline")
    close_date = _parse_expected_close_date(timeline)
    if close_date:
        data["expected_close_date"] = close_date

    # Budget value (as custom field since deal_value is not editable on leads)
    budget = profile.get("budget_indication")
    budget_value = _parse_budget_value(budget)
    if budget_value:
        data[CF_BUDGET_INDICATION] = f"₹{budget_value:,}"
    elif budget:
        data[CF_BUDGET_INDICATION] = budget

    # Timeline custom field
    if timeline:
        data[CF_TIMELINE] = timeline

    # Call readiness score
    call_score = context.get("call_readiness_score", 0)
    if call_score:
        data[CF_CALL_READINESS] = call_score

    # Email (from profile or WhatsApp form data in context)
    email = profile.get("email") or context.get("customer_email")
    if email:
        data["person_email"] = email

    result = _api_post("/leads", data)
    if result.get("success"):
        lead = result["data"]
        logger.info("Created Pipedrive lead: %s (id=%s)", title, lead["id"])
        return lead
    logger.error("Pipedrive create lead failed: %s", result.get("error", result.get("data", "unknown")))
    return None


def update_lead(lead_id: str, phone: str, profile: dict, context: dict, trigger: str) -> dict | None:
    """Update an existing lead with latest profile/context."""
    title = _build_lead_title(phone, profile, context, trigger)
    label_id = _compute_lead_label(profile, context, trigger)
    data: dict[str, Any] = {
        "title": title,
        "label_ids": [label_id],
    }

    # Update expected close date if timeline changed
    timeline = profile.get("timeline") or context.get("detected_timeline")
    close_date = _parse_expected_close_date(timeline)
    if close_date:
        data["expected_close_date"] = close_date

    # Update budget custom field
    budget = profile.get("budget_indication")
    budget_value = _parse_budget_value(budget)
    if budget_value:
        data[CF_BUDGET_INDICATION] = f"₹{budget_value:,}"
    elif budget:
        data[CF_BUDGET_INDICATION] = budget

    # Update timeline custom field
    if timeline:
        data[CF_TIMELINE] = timeline

    # Update call readiness score
    call_score = context.get("call_readiness_score", 0)
    if call_score:
        data[CF_CALL_READINESS] = call_score

    # NOTE: person_email is only valid on lead CREATE, not UPDATE.
    # Email is already stored on the linked person record.

    result = _api_patch(f"/leads/{lead_id}", data)
    if result.get("success"):
        lead = result["data"]
        logger.info("Updated Pipedrive lead id=%s", lead_id)
        return lead
    logger.error("Pipedrive update lead failed: %s", result.get("error"))
    return None


# ---------------------------------------------------------------------------
# Notes
# ---------------------------------------------------------------------------
def add_lead_note(lead_id: str, note_text: str) -> None:
    result = _api_post("/notes", {"content": note_text, "lead_id": lead_id})
    if result.get("success"):
        logger.info("Added note to lead id=%s", lead_id)
    else:
        err = result.get("error", "")
        if "limit of 100 notes" in str(err).lower():
            logger.warning("Pipedrive note limit reached for lead %s — skipping note", lead_id)
        else:
            logger.error("Pipedrive add note failed: %s", err)


def build_conversation_note(profile: dict, context: dict, trigger: str) -> str:
    """Build a rich Markdown note for the sales team."""
    lines = [
        "**WhatsApp Lead Summary**",
        "",
        "**Source:** Design Concierge",
        f"**Trigger:** {trigger}",
        "",
        "**Preferences:**",
        f"- Space: {profile.get('space_type', 'Unknown')} | {profile.get('space_subtype', '')}",
        f"- Location: {profile.get('location', 'Unknown')}",
        f"- Timeline: {profile.get('timeline', 'Unknown')}",
        f"- Budget: {profile.get('budget_indication', 'Unknown')}",
        f"- Style: {', '.join(profile.get('style_preferences', []))}",
        f"- Materials liked: {', '.join(profile.get('material_preferences', []))}",
        f"- Materials avoided: {', '.join(profile.get('material_avoids', []))}",
        "",
        "**Catalogs sent:**",
    ]
    for c in context.get("catalogs_sent", []):
        lines.append(f"- {c}")
    if not context.get("catalogs_sent"):
        lines.append("- (none)")

    lines += [
        "",
        f"**Conversation summary:** {profile.get('conversation_summary', 'N/A')}",
        "",
        "**Suggested projects to discuss:**",
    ]
    for p in context.get("suggested_projects", []):
        lines.append(f"- {p}")
    if not context.get("suggested_projects"):
        lines.append("- (none)")

    lines += [
        "",
        f"**Persona:** {profile.get('persona', 'default')}",
        f"**Call readiness score:** {context.get('call_readiness_score', 0)}/100",
        f"**Projects shown:** {', '.join(context.get('last_projects_shown', []))}",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Conversation file attachment
# ---------------------------------------------------------------------------
def _export_conversation_to_file(conversation_id: int, phone: str, name: str) -> str:
    """Export conversation messages to a temp file. Returns file path."""
    import db.connection as db_conn
    cursor = db_conn.get_db().cursor()
    cursor.execute(
        "SELECT direction, content, timestamp, media_url FROM messages "
        "WHERE conversation_id = %s ORDER BY timestamp",
        (conversation_id,),
    )
    messages = cursor.fetchall()
    cursor.connection.close()

    fd, path = tempfile.mkstemp(suffix=".txt", prefix=f"conversation_{phone}_")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(f"WhatsApp Conversation Transcript\n")
        f.write(f"Name: {name or 'Unknown'}\n")
        f.write(f"Phone: {phone}\n")
        f.write(f"Messages: {len(messages)}\n")
        f.write("=" * 60 + "\n\n")
        for m in messages:
            sender = "Customer" if m["direction"] == "inbound" else "Bot"
            ts = m["timestamp"]
            f.write(f"[{ts}] {sender}:\n")
            f.write(f"{m['content']}\n")
            if m["media_url"]:
                f.write(f"[Media: {m['media_url']}]\n")
            f.write("\n")
    return path


def _find_lead_files(lead_id: str) -> list[dict]:
    """Return files attached to a lead.

    Pipedrive's /files endpoint ignores lead_id filter, so we fetch
    recent files and filter client-side.
    """
    result = _api_get("/files", {"limit": 500, "sort": "add_time DESC"})
    if result.get("success"):
        all_files = result.get("data", []) or []
        return [f for f in all_files if f.get("lead_id") == lead_id]
    return []


def _delete_file(file_id: int) -> bool:
    """Delete a file from Pipedrive."""
    result = _api_delete(f"/files/{file_id}")
    if result.get("success"):
        logger.info("Deleted old file id=%s", file_id)
        return True
    logger.warning("Failed to delete file id=%s: %s", file_id, result.get("error"))
    return False


def attach_conversation_file(lead_id: str, conversation_id: int, phone: str, name: str, is_update: bool = False) -> None:
    """Export conversation and attach as file to the lead.

    If is_update is True, delete existing conversation files first
    so only the latest transcript remains attached.
    """
    try:
        # On update: remove old conversation files first
        if is_update:
            existing_files = _find_lead_files(lead_id)
            for f in existing_files:
                fname = f.get("name", "")
                if fname.startswith("conversation_") and fname.endswith(".txt"):
                    _delete_file(f["id"])

        file_path = _export_conversation_to_file(conversation_id, phone, name)
        with open(file_path, "rb") as f:
            files = {"file": (f"conversation_{phone}.txt", f, "text/plain")}
            data = {"lead_id": lead_id}
            result = _api_post("/files", data=data, files=files)
        os.unlink(file_path)
        if result.get("success"):
            logger.info("Attached conversation file to lead id=%s", lead_id)
        else:
            logger.error("Failed to attach conversation file: %s", result.get("error"))
    except Exception as exc:
        logger.exception("Conversation file attachment failed for lead %s: %s", lead_id, exc)


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------
def sync_deal(conversation_id: int, phone: str, profile: dict, context: dict, trigger: str) -> dict | None:
    """Create or update a Pipedrive lead for an escalated conversation.

    Returns the lead dict on success, None on failure. All failures are
    logged; this should never raise.
    """
    if not _is_configured():
        logger.info("Pipedrive not configured — skipping sync for %s", phone)
        return None

    try:
        person = find_or_create_person(phone, profile)
        if not person:
            logger.error("Could not find or create Pipedrive person for %s", phone)
            return None

        person_id = person["id"]

        # 1. If we already know the lead ID from a previous sync, update it directly
        known_lead_id = context.get("pipedrive_lead_id")
        if known_lead_id:
            lead = update_lead(known_lead_id, phone, profile, context, trigger)
            if lead:
                add_lead_note(lead["id"], build_conversation_note(profile, context, trigger))
                attach_conversation_file(lead["id"], conversation_id, phone, profile.get("name", context.get("name", "")), is_update=True)
                return lead
            # If update fails (lead deleted), fall through to find/create

        # 2. Search for existing leads for this person
        existing_leads = find_leads_for_person(person_id)

        if existing_leads:
            # Update the most recently created lead
            lead = sorted(existing_leads, key=lambda d: d.get("add_time", ""), reverse=True)[0]
            lead = update_lead(lead["id"], phone, profile, context, trigger)
            if lead:
                add_lead_note(lead["id"], build_conversation_note(profile, context, trigger))
                attach_conversation_file(lead["id"], conversation_id, phone, profile.get("name", context.get("name", "")), is_update=True)
            return lead
        else:
            lead = create_lead(person_id, phone, profile, context, trigger)
            if lead:
                add_lead_note(lead["id"], build_conversation_note(profile, context, trigger))
                attach_conversation_file(lead["id"], conversation_id, phone, profile.get("name", context.get("name", "")), is_update=False)
            return lead
    except Exception as exc:
        logger.exception("Pipedrive sync failed for %s: %s", phone, exc)
        return None
