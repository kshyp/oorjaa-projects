"""Customer memory engine: preference extraction, session summarization, and memory building."""

import json
import logging
import re
from datetime import datetime, timedelta, timezone

import db.connection as db
from core import llm_engine

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Preference extraction
# ---------------------------------------------------------------------------

_PREFERENCE_EXTRACTION_PROMPT = """You are a customer intelligence extractor for a high-end lighting design studio.

Given a customer message and an existing profile, extract ONLY new or updated signals.
Respond with a JSON object. Include ONLY fields that changed or are newly discovered.
Omit fields entirely if there is no new information.

Existing profile:
{existing_profile}

Customer message:
"{user_message}"

Extract:
- style_preferences: styles the customer likes (warm, organic, minimal, dramatic, etc.). Do NOT include spatial settings like outdoor, indoor, courtyard, terrace, deck, balcony, garden, patio, poolside — these are NOT styles.
- style_avoids: styles they dislike
- material_preferences: materials they respond to (fibre, paper, cork, metal, concrete, etc.). Do NOT include spatial settings.
- material_avoids: materials they don't want
- mood: the feeling they want (intimate, grand, calm, energetic, etc.)
- budget_indication: compact, moderate, premium, luxury, or descriptive
- timeline: immediate, 1-3 months, 3-6 months, flexible, or descriptive
- decision_ecosystem: who they're working with (architect, designer, spouse, alone, etc.)
- objections: concerns or hesitations
- closing_readiness: exploring | interested | ready | not_ready

Response format (JSON only, no markdown):
{{
  "style_preferences": ["..."],
  "style_avoids": ["..."],
  "material_preferences": ["..."],
  "material_avoids": ["..."],
  "mood": "...",
  "budget_indication": "...",
  "timeline": "...",
  "decision_ecosystem": "...",
  "objections": ["..."],
  "closing_readiness": "..."
}}
"""


def _extract_email(text: str) -> str | None:
    """Extract an email address from text using regex."""
    match = re.search(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", text)
    return match.group(0) if match else None


def extract_preferences(user_message: str, existing_profile: dict | None = None) -> dict:
    """Extract structured customer signals from a single message."""
    if not user_message or not user_message.strip():
        return {}

    existing = existing_profile or {}
    prompt = _PREFERENCE_EXTRACTION_PROMPT.format(
        existing_profile=json.dumps(existing, indent=2, ensure_ascii=False),
        user_message=user_message.replace('"', '\\"'),
    )

    try:
        messages = [
            {"role": "system", "content": "You extract structured customer intelligence. Output valid JSON only."},
            {"role": "user", "content": prompt},
        ]
        raw = llm_engine.call_moonshot(messages, temperature=0.2)
        # Try to extract JSON from the response
        parsed = _extract_json(raw)
        if parsed:
            # Clean up: only keep non-empty values
            cleaned = {}
            for k, v in parsed.items():
                if v is None:
                    continue
                if isinstance(v, list) and len(v) == 0:
                    continue
                if isinstance(v, str) and v.strip() == "":
                    continue
                cleaned[k] = v
            # Sanitize: move city names from style/material to location
            from core import media_manager
            for pref_field in ("style_preferences", "material_preferences"):
                if pref_field in cleaned:
                    kept = []
                    for item in cleaned[pref_field]:
                        city = media_manager.detect_location(item)
                        if city:
                            cleaned["location"] = city
                        else:
                            kept.append(item)
                    cleaned[pref_field] = kept
            # Sanitize: move project-type words from style to space_type
            if "style_preferences" in cleaned:
                kept = []
                for item in cleaned["style_preferences"]:
                    ptype = media_manager.detect_project_type(item)
                    if ptype and item.lower() in ("home", "house", "residential", "residence", "apartment", "flat", "villa"):
                        cleaned["space_type"] = ptype
                    else:
                        kept.append(item)
                cleaned["style_preferences"] = kept

            # Sanitize: remove spatial settings from style/material preferences
            spatial_terms = {"outdoor", "indoor", "courtyard", "terrace", "deck", "balcony", "garden", "patio", "poolside", "verandah", "pergola", "alfresco", "landscape"}
            for pref_field in ("style_preferences", "material_preferences", "style_avoids", "material_avoids"):
                if pref_field in cleaned:
                    cleaned[pref_field] = [
                        item for item in cleaned[pref_field]
                        if item.lower().strip() not in spatial_terms
                    ]

            # Sanitize: remove project names and catalog names from style/material preferences
            from core import media_manager as _mm
            all_project_titles = {p.get("title", "").lower() for p in _mm.get_portfolio()}
            all_catalog_titles = {c.get("title", "").lower() for c in _mm.get_catalogs()}
            forbidden = all_project_titles | all_catalog_titles
            for pref_field in ("style_preferences", "material_preferences", "style_avoids", "material_avoids"):
                if pref_field in cleaned:
                    cleaned[pref_field] = [
                        item for item in cleaned[pref_field]
                        if item.lower().strip() not in forbidden and len(item.strip().split()) <= 3
                    ]
            # Regex-based email extraction as fallback
            email = _extract_email(user_message)
            if email:
                cleaned["email"] = email
            return cleaned
    except Exception as exc:
        logger.warning("Preference extraction failed: %s", exc)

    return {}


def merge_profile(existing: dict, delta: dict) -> dict:
    """Merge extracted preferences into an existing profile. Lists are deduplicated."""
    merged = dict(existing)
    list_fields = ["style_preferences", "style_avoids", "material_preferences", "material_avoids", "objections"]
    for key, value in delta.items():
        if key in list_fields:
            if not isinstance(value, list):
                value = [value] if value else []
            existing_list = merged.get(key, [])
            if not isinstance(existing_list, list):
                existing_list = [existing_list] if existing_list else []
            # Add new items, preserving order, case-insensitive dedup
            combined = existing_list[:]
            for item in value:
                item_lower = item.lower().strip()
                if item_lower and not any(c.lower().strip() == item_lower for c in combined):
                    combined.append(item)
            merged[key] = combined
        else:
            merged[key] = value
    return merged


# ---------------------------------------------------------------------------
# Session summarization
# ---------------------------------------------------------------------------

_SUMMARIZATION_PROMPT = """Summarize the following customer conversation for a lighting design studio.

Write 2-3 sentences that capture:
1. What the customer is looking for (space type, project type)
2. What they responded to positively or negatively
3. Where they are in the decision process
4. Any specific details (timeline, budget, decision makers)

Conversation:
{conversation_text}

Summary:"""


def summarize_session(messages: list[dict]) -> str:
    """Generate a natural-language summary of a conversation session."""
    if not messages:
        return ""

    # Format messages as text
    lines = []
    for msg in messages:
        direction = "Customer" if msg["direction"] == "inbound" else "Oorjaa"
        lines.append(f"{direction}: {msg['content']}")
    conversation_text = "\n".join(lines)

    try:
        prompt = _SUMMARIZATION_PROMPT.format(conversation_text=conversation_text)
        summary_messages = [
            {"role": "system", "content": "You summarize customer conversations concisely."},
            {"role": "user", "content": prompt},
        ]
        raw = llm_engine.call_moonshot(summary_messages, temperature=0.3)
        return raw.strip()
    except Exception as exc:
        logger.warning("Session summarization failed: %s", exc)
        return ""


def extract_key_takeaways(summary: str) -> list[str]:
    """Extract structured key takeaways from a summary string."""
    if not summary:
        return []

    prompt = f"""Given this conversation summary, extract 3-5 key facts as bullet points.
Each bullet should be a single standalone fact.

Summary:
{summary}

Key facts (one per line, no bullets or numbering):"""

    try:
        messages = [
            {"role": "system", "content": "You extract key facts from text. One fact per line."},
            {"role": "user", "content": prompt},
        ]
        raw = llm_engine.call_moonshot(messages, temperature=0.2)
        lines = [line.strip("-• ").strip() for line in raw.strip().split("\n") if line.strip()]
        return lines[:5]
    except Exception as exc:
        logger.warning("Key takeaway extraction failed: %s", exc)
        return []


# ---------------------------------------------------------------------------
# Project interaction detection
# ---------------------------------------------------------------------------

_LIKE_SIGNALS = ["love", "beautiful", "perfect", "this is it", "amazing", "wow", "exactly", "stunning", "gorgeous", "ideal"]
_DISLIKE_SIGNALS = ["not my style", "too ", "don't like", "hate", "no", "pass", "not for me", "don't want", "dislike"]


def detect_project_interactions(user_text: str, mentioned_projects: list[dict]) -> list[dict]:
    """Detect like/dislike/asked_about signals for projects mentioned in the response."""
    if not mentioned_projects or not user_text:
        return []

    text_lower = user_text.lower()
    interactions = []

    for p in mentioned_projects:
        title = p.get("title", "").lower()
        # Check if user mentioned this project specifically
        if title in text_lower:
            interaction_type = None
            if any(sig in text_lower for sig in _LIKE_SIGNALS):
                interaction_type = "liked"
            elif any(sig in text_lower for sig in _DISLIKE_SIGNALS):
                interaction_type = "disliked"
            else:
                interaction_type = "asked_about"

            if interaction_type:
                interactions.append({
                    "project_id": p["id"],
                    "interaction_type": interaction_type,
                    "context": user_text[:200],
                })

    return interactions


# ---------------------------------------------------------------------------
# Memory block building
# ---------------------------------------------------------------------------

def build_memory_block(conversation_id: int, is_returning: bool = False, context: dict | None = None) -> str:
    """Build an explicit Customer Memory block for LLM injection.

    Lists known facts as bullet points so the LLM never asks again.
    """
    profile = db.get_customer_profile(conversation_id) or {}
    summary = db.get_latest_summary(conversation_id)
    ctx = context or {}

    known = []

    if is_returning and summary:
        known.append(f"Returning user. Last time: {summary['summary']}")

    # Space type (from profile or context)
    space = profile.get("space_type") or ctx.get("detected_project_type")
    if space:
        known.append(f"Space: {space}")

    # Location
    loc = profile.get("location") or ctx.get("detected_location")
    if loc:
        known.append(f"Location: {loc}")

    # Timeline
    timeline = profile.get("timeline")
    if timeline:
        known.append(f"Timeline: {timeline}")

    # Budget
    budget = profile.get("budget_indication")
    if budget:
        known.append(f"Budget: {budget}")

    # Styles
    styles = profile.get("style_preferences", []) or ctx.get("detected_styles", [])
    if styles:
        known.append(f"Style: {', '.join(styles[:3])}")

    # Materials
    mats = profile.get("material_preferences", []) or ctx.get("detected_materials", [])
    if mats:
        known.append(f"Materials: {', '.join(mats[:3])}")

    # Persona
    persona = profile.get("persona") or ctx.get("client_persona")
    if persona and persona != "default":
        known.append(f"Persona: {persona}")

    # Email
    email = profile.get("email")
    if email:
        known.append(f"Email: {email}")

    if not known:
        return ""

    lines = ["\n--- WHAT YOU ALREADY KNOW ---"]
    lines.extend(known)
    lines.append("Do NOT ask about any of the above again. Move to the next missing field.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Persistence helpers
# ---------------------------------------------------------------------------

def save_profile(conversation_id: int, profile: dict) -> None:
    db.upsert_customer_profile(conversation_id, profile)


def save_summary(conversation_id: int, messages: list[dict]) -> None:
    if not messages:
        return
    summary_text = summarize_session(messages)
    if not summary_text:
        return
    key_takeaways = extract_key_takeaways(summary_text)
    timestamps = [msg.get("timestamp", "") for msg in messages if msg.get("timestamp")]
    start_time = min(timestamps) if timestamps else datetime.now(timezone.utc).isoformat()
    end_time = max(timestamps) if timestamps else datetime.now(timezone.utc).isoformat()
    db.save_conversation_summary(
        conversation_id=conversation_id,
        summary=summary_text,
        key_takeaways=key_takeaways,
        message_count=len(messages),
        start_time=start_time,
        end_time=end_time,
    )


def log_interaction(conversation_id: int, project_id: str, interaction_type: str, context: str | None = None) -> None:
    db.log_project_interaction(conversation_id, project_id, interaction_type, context)


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

def _extract_json(text: str) -> dict | None:
    """Extract a JSON object from text."""
    # Try direct parse first
    try:
        return json.loads(text.strip())
    except json.JSONDecodeError:
        pass

    # Try extracting from markdown code blocks
    import re
    match = re.search(r"```json\s*(.*?)\s*```", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1).strip())
        except json.JSONDecodeError:
            pass

    # Try finding the first { ... }
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            pass

    return None
