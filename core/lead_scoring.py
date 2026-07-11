"""Lead scoring and template-filling progress for call-readiness assessment."""

import logging

logger = logging.getLogger(__name__)

# Fields the bot tries to gather before suggesting a handoff
REQUIRED_FIELDS = [
    "space_type",
    "location",
    "timeline",
    "budget_indication",
    "style_materials",
]


def get_template_progress(profile: dict, context: dict | None = None) -> tuple[int, int]:
    """Return (filled_count, total_count) for the preference template.

    A field counts as "filled" if it has a non-empty value.
    - space_type, location, timeline, budget_indication: non-empty string
    - style_materials: non-empty list (from either style_preferences or material_preferences)

    Also checks context for fields detected by keyword matching (project type,
    space type, location) so we don't ask redundant questions.
    """
    filled = 0
    for field in REQUIRED_FIELDS:
        val = profile.get(field)
        # Fallback to context for fields detected by keyword matching
        if not val and context:
            if field == "space_type":
                val = context.get("detected_project_type")
            elif field == "location":
                val = context.get("detected_location")
        if field == "style_materials":
            # Count as filled if EITHER style OR materials is known (profile or context)
            styles = profile.get("style_preferences")
            materials = profile.get("material_preferences")
            has_style = styles and isinstance(styles, list) and len(styles) > 0
            has_materials = materials and isinstance(materials, list) and len(materials) > 0
            if not has_style and context:
                has_style = bool(context.get("detected_styles"))
            if not has_materials and context:
                has_materials = bool(context.get("detected_materials"))
            if has_style or has_materials:
                filled += 1
        else:
            if val and str(val).strip():
                filled += 1
    return filled, len(REQUIRED_FIELDS)


def compute_lead_temperature(
    filled: int,
    outbound_turn_count: int = 0,
    is_materials_question: bool = False,
    has_pricing_timeline_query: bool = False,
) -> str:
    """Return 'nurture', 'warm', or 'hot' based on conversation state.

    Hot: 4+ fields filled, 5+ outbound turns, or 3+ fields + pricing/timeline query.
    Warm: 3+ fields AND 2+ outbound turns (turn 3+, but not hot), or materials/aesthetic question with 2+ turns.
    Nurture: < 3 fields, fewer than 2 turns, no materials question, no hot trigger.
    """
    if filled >= 4 or outbound_turn_count >= 5 or (filled >= 3 and outbound_turn_count >= 3 and has_pricing_timeline_query):
        return "hot"
    if (filled >= 3 and outbound_turn_count >= 3) or (is_materials_question and outbound_turn_count >= 3):
        return "warm"
    return "nurture"


def compute_call_readiness(profile: dict, context: dict) -> int:
    """Score 0–100. >=60 = call-ready, 40–59 = warm, <40 = nurture.

    Dimensions:
    - Information completeness (30%)
    - Engagement depth (25%)
    - Timeline urgency (20%)
    - Persona match (15%)
    - Conversation stage (10%)
    """
    score = 0.0

    # 1. Information completeness (30 points)
    filled, total = get_template_progress(profile, context)
    score += (filled / total) * 30

    # 2. Engagement depth (25 points)
    viewed = len(context.get("last_projects_shown", []))
    liked = len(profile.get("projects_liked", []))
    messages = context.get("contact_count", 0)
    outbound_turns = context.get("outbound_turn_count", 0)
    # Back-and-forth depth matters more than raw message count
    engagement = min((viewed * 2) + (liked * 5) + (messages * 1) + (outbound_turns * 2), 25)
    score += engagement

    # 3. Timeline urgency (20 points)
    timeline = str(profile.get("timeline", "")).lower()
    if any(w in timeline for w in ("immediate", "now", "asap", "urgent")):
        score += 20
    elif any(w in timeline for w in ("3 month", "three month", "next quarter")):
        score += 15
    elif any(w in timeline for w in ("6 month", "six month", "next year")):
        score += 10
    else:
        score += 5

    # 4. Persona match (15 points)
    persona = profile.get("persona", "")
    if persona in ("luxury", "architect"):
        score += 15
    elif persona == "price_sensitive":
        score += 5
    else:
        score += 10

    # 5. Conversation stage (10 points)
    stage = context.get("stage", "welcomed")
    stage_scores = {
        "welcomed": 0,
        "discovering_project": 2,
        "space_assessment": 4,
        "design_exploration": 6,
        "portfolio_shown": 8,
        "proposal_requested": 10,
        "site_visit_scheduled": 10,
        "budget_discussed": 10,
        "human_handoff": 10,
        "resting": 6,
        "cold_nurture": 4,
    }
    score += stage_scores.get(stage, 0)

    # 6. Strong intent signals (bonus, up to 20 points)
    intent_bonus = 0
    if context.get("visit_requested"):
        intent_bonus += 10
    if context.get("handoff_reason") in ("pricing_or_timeline", "template_complete"):
        intent_bonus += 8
    if context.get("handoff_reason") == "project":
        intent_bonus += 10
    if context.get("handoff_reason") == "max_turns":
        # Scale with engagement depth — more back-and-forth = stronger intent
        if outbound_turns >= 10:
            intent_bonus += 12
        elif outbound_turns >= 7:
            intent_bonus += 10
        elif outbound_turns >= 5:
            intent_bonus += 8
        else:
            intent_bonus += 5
    score += min(intent_bonus, 20)

    final = min(int(score), 100)
    logger.info(
        "Call readiness: %s (filled=%s/%s, viewed=%s, liked=%s, msgs=%s, turns=%s, stage=%s, persona=%s, intent=%s)",
        final, filled, total, viewed, liked, messages, outbound_turns, stage, persona, intent_bonus
    )
    return final
