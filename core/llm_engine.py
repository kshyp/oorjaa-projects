"""LLM integration for Oorjaa Projects concierge — Moonshot API."""

import json
import logging
import re
import threading
import time
from datetime import timedelta

import requests

import config
import db.connection as db
from core import media_manager

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT: str | None = None
_moonshot_semaphore = threading.Semaphore(2)


def load_system_prompt() -> str:
    """Load and cache Oorjaa system prompt from file."""
    global _SYSTEM_PROMPT
    if _SYSTEM_PROMPT is not None:
        return _SYSTEM_PROMPT
    with open("prompts/oorjaa_system.txt", "r", encoding="utf-8") as f:
        _SYSTEM_PROMPT = f.read().strip()
    return _SYSTEM_PROMPT


_MATERIALS_STYLES_BLOCK = """
--- OORJAA MATERIALS & STYLES ---
We work with materials such as Banana Fibre, Faux Cement, Cork, and Lantana. We also work with handmade paper (lokta, shibori), natural fibre (banana bark, rattan, vine), metal (brass, copper, steel), wood, and concrete/ceramic.

Styles: Organic/Sculptural, Minimal/Contemporary, Wabi Sabi, Industrial, Warm/Earthy.

When asked about materials or styles, give a concise 1-paragraph answer. If relevant catalog PDFs are attached, mention them briefly."""


_MATERIALS_STYLE_KEYWORDS = [
    "material", "materials", "what materials do you use", "what is this made of",
    "what material is this", "material details", "tell me about the material",
    "finish", "finishes", "texture", "textures", "fibre", "fiber", "banana fibre",
    "banana fabric", "cement", "faux cement", "cork", "lantana",
    "natural materials", "sustainable materials", "eco friendly materials",
    "handcrafted materials", "artisanal materials", "earthy materials",
    "organic materials", "raw materials", "woven materials", "surface finish",
    "tactile finish", "how is this made", "what is the process",
    "what medium is used", "what do you make this with", "is this handmade",
    "is this natural", "is this sustainable", "tell me more about this finish",
    "what kind of texture is this", "does this come in other finishes",
    "what collections do you have in this material",
    "what products do you have in cork", "what do you make in cement",
    "show me banana fibre work", "do you have cork lighting",
    "do you have lantana products", "what is faux cement",
    "can i see material options", "what are your signature materials",
    "what are your speciality materials", "what materials are available",
    "material options", "available finishes", "custom finishes",
    "handcrafted finish", "rustic finish", "wabi sabi finish",
    "earthy texture", "matte texture", "natural texture", "woven texture",
    "style", "styles", "aesthetic", "aesthetics",
    "options", "directions", "paper", "brass",
    "metal", "wood", "concrete", "ceramic",
    "organic", "minimal", "contemporary", "wabi sabi", "industrial",
    "process", "how do you make", "what kind of",
]


def _build_catalogs_block() -> str | None:
    """Build a catalog list block so the LLM never hallucinates catalog names."""
    catalogs = media_manager.get_catalogs()
    if not catalogs:
        return None
    lines = ["\n--- AVAILABLE CATALOGS ---"]
    lines.append("When mentioning a catalog, you MUST pick from this list. NEVER make up a catalog name.")
    for c in catalogs:
        tags = ", ".join(c.get("tags", [])[:6])
        title = c.get("title", "").strip()
        lines.append(f"- {title} — {tags}")
    return "\n".join(lines)


# Keywords that indicate the user explicitly wants to see reference images / projects
_EXPLICIT_IMAGE_REQUEST_KEYWORDS = [
    "reference", "references", "image", "images", "inspiration",
    "photo", "photos", "picture", "pictures", "pic", "pics",
    "example", "examples", "visual idea", "visual ideas", "design reference",
    "mood board", "moodboard", "moodboards", "sample design", "sample designs",
    "concept", "concepts", "look and feel", "aesthetic reference",
    "style reference", "can i see", "show me some option", "show me some options",
    "show me designs", "show me", "send me",
    "do you have example", "do you have examples", "previous work", "project reference",
    "finished project", "product photo", "product image",
    "catalogue", "catalog", "brochure", "collection", "range", "portfolio",
    "what does it look like", "any visual", "any visuals",
    "can you share picture", "can you share pictures",
    "can you show me", "any idea for my space", "texture", "finish",
    "material reference", "swatch", "sample", "design language",
    "visual direction", "styling idea", "décor idea", "decor idea",
    "lighting reference", "installation reference", "handcrafted reference",
    "artisanal reference", "earthy look", "wabi sabi style", "rustic reference",
    "contemporary reference", "minimal reference",
    # Suggestion requests — user wants design direction / recommendations
    "suggest", "suggestions", "recommend", "recommendations",
    "what would work", "what do you suggest", "what would you recommend",
    "give me ideas", "some ideas", "design ideas", "lighting ideas",
    # Project inquiries — user asks for projects/work/examples
    "projects you have done", "projects you have worked on", "projects you have",
    "show me your work", "tell me about your projects", "what projects have you done",
    "what work have you done", "share some projects", "show me projects",
    "projects in", "work you have done", "work you have",
]


def _is_explicit_image_request(user_message: str) -> bool:
    """Return True if the user is explicitly asking for images/references/examples."""
    user_lower = user_message.lower()
    return any(kw in user_lower for kw in _EXPLICIT_IMAGE_REQUEST_KEYWORDS)


def _build_materials_styles_block(user_message: str) -> str | None:
    """Inject materials/styles knowledge base when user asks about them."""
    user_lower = user_message.lower()
    if any(kw in user_lower for kw in _MATERIALS_STYLE_KEYWORDS):
        return _MATERIALS_STYLES_BLOCK
    return None


_PRICING_KEYWORDS = [
    "how much", "pricing", "quote", "estimate", "what is the price", "what's the price",
    "cost of", "price for", "price range", "cost range", "pricey", "expensive", "costly",
    "too much", "over budget", "out of budget", "cheaper", "discount", "cost?",
]
_INSTALLATION_TIMELINE_KEYWORDS = [
    "install", "installation", "how long", "delivery time", "lead time",
    "when can", "how soon", "timeline", "time frame", "timeframe",
    "turnaround", "how quickly", "how fast", "arrive", "delivered",
]


def _has_pricing_or_timeline_query(user_message: str) -> bool:
    """Return True if the user message contains pricing or timeline queries."""
    lowered = user_message.lower()
    return any(kw in lowered for kw in _PRICING_KEYWORDS) or any(kw in lowered for kw in _INSTALLATION_TIMELINE_KEYWORDS)


def _build_matching_projects_block(context: dict, user_message: str | None = None) -> str | None:
    """Build a hallucination-proof matching projects block for the LLM.

    Searches the portfolio for projects matching the user's space_type and location.
    Also incorporates the user's actual message (e.g. 'wall lights') so the LLM
    sees relevant fixture types even if they are tagged under a different project type.
    Returns a formatted string with up to 5 real projects, or None if no match.
    """
    space_type = context.get("detected_project_type")
    location = context.get("detected_location")
    space = context.get("detected_space_type")
    if not space_type:
        return None

    # Search by space_type + location + space + fixture_type + user message terms
    query_parts = [space_type]
    if location:
        query_parts.append(location)
    if space:
        query_parts.append(space)
    fixture = context.get("detected_fixture_type")
    if fixture:
        query_parts.append(fixture)
    if user_message:
        query_parts.append(user_message)
    query = " ".join(query_parts)
    matches = media_manager.search_projects(query, limit=10, preferred_type=space_type)

    # If no match, try space_type only
    if not matches:
        matches = media_manager.get_projects_by_type(space_type, limit=10)

    # Also try space-specific search if we have a space type
    if not matches and space:
        matches = media_manager.search_projects(space, limit=10, preferred_type=space_type)

    if not matches:
        return None

    # If user explicitly asked for a fixture type, filter results to that fixture type only.
    # This prevents the LLM from mentioning floor lamps when the user asked for wall lights.
    fixture = context.get("detected_fixture_type")
    if fixture:
        fixture_lower = fixture.lower()
        fixture_filtered = []
        for p in matches:
            pft = p.get("fixture_type", "").lower()
            if pft:
                # Allow "Wall Lamp" to match "Wall Installation" (same base concept)
                if fixture_lower.replace(" ", "") in pft.replace(" ", "") or pft.replace(" ", "") in fixture_lower.replace(" ", ""):
                    fixture_filtered.append(p)
                elif "wall" in fixture_lower and "wall" in pft:
                    fixture_filtered.append(p)
                elif "floor" in fixture_lower and "floor" in pft:
                    fixture_filtered.append(p)
                elif "ceiling" in fixture_lower and "ceiling" in pft:
                    fixture_filtered.append(p)
                elif "hanging" in fixture_lower and "hanging" in pft:
                    fixture_filtered.append(p)
        # Only apply filter if we have enough matches; otherwise fall back to full list
        if len(fixture_filtered) >= 2:
            matches = fixture_filtered

    # Pick top 5, preferring projects with images
    picked = []
    for p in matches:
        if len(picked) >= 5:
            break
        if media_manager.get_project_image_url(p["id"]):
            picked.append(p)

    if not picked:
        return None

    lines = ["\n--- MATCHING PROJECTS ---"]
    lines.append("You may ONLY reference projects from this list below. Pick ONE that best fits the user's context. Mention the title in 4-5 words max. If the user asked for images, the image of the project you mention will auto-send. Do NOT mention any project that is NOT on this list.")
    for p in picked:
        style = p.get("style", "")
        mats = ", ".join(p.get("materials", [])[:2])
        spatial = ", ".join(p.get("spatial_tags", [])[:2])
        setting = p.get("setting", "")
        desc_parts = [p.get("type", "")]
        if setting:
            desc_parts.append(setting)
        if spatial:
            desc_parts.append(spatial)
        if style:
            desc_parts.append(style)
        if mats:
            desc_parts.append(mats)
        desc = " — ".join(desc_parts)
        lines.append(f"- {p['title']} ({desc})")
    return "\n".join(lines)


def _build_contextual_projects_block(context: dict, user_message: str | None = None) -> str | None:
    """Build a filtered project list matching user's detected type and spatial context.

    Returns ~5-15 relevant project names so the LLM has real options without
    seeing unrelated projects that might tempt wrong mentions.
    """
    portfolio = media_manager.get_portfolio()
    if not portfolio:
        return None

    preferred_type = context.get("detected_project_type")
    detected_styles = context.get("detected_styles") or []
    outdoor_terms = media_manager.detect_outdoor_keywords(
        " ".join(filter(None, [
            context.get("detected_space_type", ""),
            " ".join(detected_styles),
        ]))
    )
    is_outdoor_context = bool(outdoor_terms) or context.get("detected_space_type") in ("Outdoor", "Terrace", "Courtyard", "Balcony", "Garden")

    # Detect explicit lighting fixture requests from user message
    explicit_lighting_request = False
    lighting_terms = set()
    if user_message:
        user_lower = user_message.lower()
        for term in list(media_manager._SPATIAL_SYNONYMS.keys()) + list(media_manager._LIGHTING_SYNONYMS.keys()):
            if term in user_lower:
                explicit_lighting_request = True
                lighting_terms.update(media_manager._SPATIAL_SYNONYMS.get(term, []))
                lighting_terms.update(media_manager._LIGHTING_SYNONYMS.get(term, []))
                lighting_terms.add(term)

    # When user explicitly asks for a lighting type, use search results so relevant
    # cross-type projects (e.g. wall lamps tagged Hospitality) rank at the top.
    # Include fixture type in the search if known.
    if explicit_lighting_request and user_message:
        search_query = user_message
        fixture = context.get("detected_fixture_type")
        if fixture:
            search_query = f"{fixture} {search_query}"
        candidates = media_manager.search_projects(search_query, limit=20, preferred_type=preferred_type)
        # Filter out projects that fail spatial check
        filtered = []
        for p in candidates:
            setting = p.get("setting", "")
            spatial = [t.lower() for t in p.get("spatial_tags", [])]
            if is_outdoor_context:
                spatial_ok = setting in ("outdoor", "mixed") or any(t in ("outdoor", "terrace", "courtyard", "garden", "verandah", "balcony", "patio", "deck") for t in spatial)
            else:
                spatial_ok = True
            if spatial_ok:
                filtered.append(p)
        candidates = filtered
    else:
        candidates = []
        for p in portfolio:
            proj_type = p.get("type", "")
            setting = p.get("setting", "")
            spatial = [t.lower() for t in p.get("spatial_tags", [])]

            type_ok = not preferred_type or proj_type == preferred_type

            if is_outdoor_context:
                spatial_ok = setting in ("outdoor", "mixed") or any(t in ("outdoor", "terrace", "courtyard", "garden", "verandah", "balcony", "patio", "deck") for t in spatial)
            else:
                spatial_ok = True

            if type_ok and spatial_ok:
                candidates.append(p)

    # If user explicitly asked for a fixture type, filter candidates to that type only.
    fixture = context.get("detected_fixture_type")
    if fixture and candidates:
        fixture_lower = fixture.lower()
        fixture_filtered = []
        for p in candidates:
            pft = p.get("fixture_type", "").lower()
            if pft:
                if fixture_lower.replace(" ", "") in pft.replace(" ", "") or pft.replace(" ", "") in fixture_lower.replace(" ", ""):
                    fixture_filtered.append(p)
                elif "wall" in fixture_lower and "wall" in pft:
                    fixture_filtered.append(p)
                elif "floor" in fixture_lower and "floor" in pft:
                    fixture_filtered.append(p)
                elif "ceiling" in fixture_lower and "ceiling" in pft:
                    fixture_filtered.append(p)
                elif "hanging" in fixture_lower and "hanging" in pft:
                    fixture_filtered.append(p)
        if len(fixture_filtered) >= 2:
            candidates = fixture_filtered

    if not candidates:
        return None

    # If too many, cap to ~15
    if len(candidates) > 15:
        candidates = candidates[:15]

    names = [p["title"] for p in candidates]
    return (
        f"\n--- RELEVANT PROJECTS ({len(names)} found) ---\n"
        f"{', '.join(names)}\n"
        f"If you mention a project, it MUST be from this list OR from MATCHING PROJECTS above. "
        f"Do NOT mention any other project name."
    )


def build_conversation_context(conversation_id: int, user_message: str, stage: str = "welcomed", nudge: str | None = None, catalog_hint: str | None = None, image_path: str | None = None) -> list[dict]:
    """Build messages array for LLM.

    CRITICAL: One concise system message. All dynamic guidance is combined
    into a single system string. No bloat.
    """
    system_prompt = load_system_prompt()
    system_parts = [system_prompt]

    # Load conversation and customer profile
    conv = db.get_conversation_by_id(conversation_id)
    conv_context = conv.get("context") or {} if conv else {}

    # Inject customer name for personalization
    customer_name = conv.get("name") if conv else None
    if customer_name:
        system_parts.append(f"\n--- CUSTOMER ---\nThe customer's name is {customer_name}. Use it naturally when greeting or acknowledging them, but do not overuse it.")

    # Inject available catalogs only on turn 4+ (outbound_turn_count >= 3)
    # On turns 1-3 the LLM should NOT see catalog names to avoid mentioning them early
    if conv_context.get("outbound_turn_count", 0) >= 3:
        catalogs_block = _build_catalogs_block()
        if catalogs_block:
            system_parts.append(catalogs_block)

    # Determine if this is a returning user (gap > 24h)
    is_returning = False
    last_contact = conv_context.get("last_contact")
    if last_contact:
        try:
            from datetime import datetime, timezone
            last_dt = datetime.fromisoformat(last_contact)
            if datetime.now(timezone.utc) - last_dt > timedelta(hours=24):
                is_returning = True
        except Exception:
            pass

    # Fetch recent conversation history
    recent = db.get_recent_messages(conversation_id, limit=10)
    # If there are zero outbound (assistant) messages, this is a first message.
    is_first_message = not any(m["direction"] == "outbound" for m in recent)

    # Inject explicit Customer Memory block
    from core import memory_engine
    memory_block = memory_engine.build_memory_block(conversation_id, is_returning=is_returning, context=conv_context)
    if memory_block:
        system_parts.append(memory_block)

    # Inject lightweight project catalog ONLY when user explicitly asks for broad examples
    # or stage is portfolio_shown. Follow-up requests like "another project" should NOT
    # get the full catalog — the LLM must stick to MATCHING PROJECTS.
    user_lower = user_message.lower()
    asking_for_examples = any(k in user_lower for k in [
        "example", "examples", "portfolio", "past work", "what have you done",
        "projects you", "your work", "reference", "similar project", "like that"
    ])
    # Exclude follow-up phrases that would broaden the project list inappropriately
    followup_phrases = ["another project", "different project", "more projects", "show me another", "send me another"]
    is_followup_request = any(fp in user_lower for fp in followup_phrases)
    
    if (asking_for_examples and not is_followup_request) or stage == "portfolio_shown":
        catalog = media_manager.build_lightweight_catalog(conv_context)
        if catalog:
            system_parts.append(f"\n{catalog}")

    # Inject matching real projects when user explicitly asks for references/examples
    # or when stage is portfolio_shown. Also inject in human_handoff if the user
    # explicitly asks for images — the LLM needs real projects to mention so images
    # can be sent for the projects it describes.
    should_inject_projects = (
        _is_explicit_image_request(user_message) or stage == "portfolio_shown"
    )
    if (
        stage not in ("resting",)
        and should_inject_projects
    ):
        projects_block = _build_matching_projects_block(conv_context, user_message)
        if projects_block:
            system_parts.append(projects_block)
        # Also inject contextually filtered project names to prevent hallucinations
        contextual_block = _build_contextual_projects_block(conv_context, user_message)
        if contextual_block:
            system_parts.append(contextual_block)

    # Inject materials/styles knowledge base when user asks about them
    ms_block = _build_materials_styles_block(user_message)
    if ms_block:
        system_parts.append(ms_block)

    # Inject proactive catalog hint if available
    if catalog_hint:
        system_parts.append(f"\n--- CATALOG GUIDANCE ---\n{catalog_hint}")

    # Inject vision instructions when user sent a photo
    if image_path:
        system_parts.append(
            "\n--- USER IMAGE ---\n"
            "The user has shared a photo of their space. "
            "Briefly describe what you see (room type, ceiling height, style, natural light). "
            "Then suggest 1-2 relevant Oorjaa projects or collections that would suit this space. "
            "Keep it to 1-2 short paragraphs."
        )

    # Every-turn template reminder (project-first qualification)
    if stage not in ("human_handoff", "site_visit_scheduled", "resting"):
        from core import lead_scoring
        filled, total = lead_scoring.get_template_progress(
            db.get_customer_profile(conversation_id) or {}, conv_context
        )
        outbound_turn_count = conv_context.get("outbound_turn_count", 0)

        # Conversation progress block
        lead_temperature = conv_context.get("lead_temperature", "nurture")
        progress_lines = [
            f"\n--- CONVERSATION PROGRESS ---",
            f"Lead temperature: {lead_temperature.upper()}. Template fields known: {filled}/{total}. Outbound turns so far: {outbound_turn_count}.",
        ]
        has_pricing_query = _has_pricing_or_timeline_query(user_message)
        if lead_temperature == "hot":
            progress_lines.append("Flow: This is a HOT lead. Do NOT ask another question. Append escalate_human action immediately.")
        elif lead_temperature == "warm":
            progress_lines.append("Flow: This is a WARM lead (3+ fields AND 3+ bot responses). Offer a relevant catalog from AVAILABLE CATALOGS if not yet offered. State our Design Concierge will reach out. Append escalate_human action.")
        elif outbound_turn_count < 3:
            progress_lines.append("Flow: Turn 1-3. This is NURTURE. Do NOT mention past projects or reference images unless the user explicitly asks for them. Do NOT mention catalogs. Ask the next missing question. EXCEPTION: if the user explicitly asks for projects/examples in their first message, you MAY mention 1-2 relevant projects from the injected list.")
        else:
            progress_lines.append("Flow: This is a NURTURE lead. Do NOT mention past projects or reference images unless the user explicitly asks for them. Ask next missing question.")

        # Early pricing guidance: do NOT escalate on pricing until we have enough context
        if has_pricing_query and outbound_turn_count < 3 and filled < 3:
            progress_lines.append(
                "PRICING GUIDANCE: The user asked about pricing or timeline early. "
                "Do NOT escalate to human. Instead, ask about their budget range and project scope. "
                "Give a brief 1-sentence explanation that every project is unique and we prepare custom estimates based on scope, materials, and timeline. "
                "Then ask ONE question about their budget or space."
            )

        system_parts.append(" ".join(progress_lines))

        missing = []
        field_questions = {
            "space_type": "What type of space is this — home, restaurant, hotel, or office?",
            "location": "Which city or region is this in?",
            "timeline": "What's your timeline — are you opening soon, or still planning?",
            "budget_indication": "Are you exploring directions first, or do you have a sense of the investment range?",
            "style_materials": "What style and materials are you drawn to — organic, minimal, industrial, with handmade paper, metal, or natural fibre?",
        }

        # Check which fields are missing
        missing_space = False
        missing_location = False
        for field in lead_scoring.REQUIRED_FIELDS:
            val = (db.get_customer_profile(conversation_id) or {}).get(field)
            if field == "space_type" and not val:
                val = conv_context.get("detected_project_type")
                if not val or not str(val).strip():
                    missing_space = True
            if field == "location" and not val:
                val = conv_context.get("detected_location")
                if not val or not str(val).strip():
                    missing_location = True
            if field == "style_materials":
                styles = (db.get_customer_profile(conversation_id) or {}).get("style_preferences")
                materials = (db.get_customer_profile(conversation_id) or {}).get("material_preferences")
                has_style = styles and isinstance(styles, list) and len(styles) > 0
                has_materials = materials and isinstance(materials, list) and len(materials) > 0
                if not has_style:
                    has_style = bool(conv_context.get("detected_styles"))
                if not has_materials:
                    has_materials = bool(conv_context.get("detected_materials"))
                if not has_style and not has_materials:
                    missing.append(field_questions[field])
            elif field not in ("space_type", "location"):
                if not val or not str(val).strip():
                    missing.append(field_questions[field])

        # Combine space_type + location into first question when both missing
        if missing_space and missing_location:
            missing.insert(0, "What kind of space is this (home, office, restaurant, hotel) and which city is it in?")
        elif missing_space:
            missing.insert(0, field_questions["space_type"])
        elif missing_location:
            missing.insert(0, field_questions["location"])

        if missing:
            next_q = missing[0]
            system_parts.append(
                f"\n--- YOUR NEXT QUESTION ---\n"
                f"You have gathered {filled}/{total} key details. "
                f"Ask: {next_q}\n"
                f"CRITICAL: If you already know the answer to this from WHAT YOU ALREADY KNOW above, SKIP this question and ask the next missing field instead. "
                f"Only one question."
            )

    # First message vs reply instructions
    if is_first_message:
        first_msg_guide = (
            "\n--- FORMAT FOR THIS MESSAGE ---\n"
            "This is the FIRST message. "
            "Start with 'Hello. I'm so glad you reached out.' "
            "Briefly introduce Oorjaa. "
            "Ask ONE question only. "
        )
        if _is_explicit_image_request(user_message):
            first_msg_guide += (
                " The user is asking for projects/examples/images in their very first message. "
                "You MAY mention 1-2 relevant past projects from the project list. "
                "Be brief — 1 short paragraph introducing Oorjaa, then 1 sentence per project. "
                "Images will auto-send for the projects you mention."
            )
        else:
            first_msg_guide += " Do NOT mention past projects."
        first_msg_guide += " Keep it to 1 short paragraph, 2 max."
        system_parts.append(first_msg_guide)
    else:
        reply_guide = (
            "\n--- FORMAT FOR THIS MESSAGE ---\n"
            "This is a REPLY. Pick up the thread directly. "
            "No 'Hello.' No reintroduction. "
            "Turns 1-3: Do NOT mention past projects or reference images unless the user explicitly asks for them. Do NOT mention catalogs. Ask the next missing question. "
            "Turn 4+ (3+ fields): mention the relevant catalog(s) from AVAILABLE CATALOGS, state our Design Concierge will reach out, append escalate_human action. "
            "If >= 4 fields known: do NOT ask another question. Append escalate_human action immediately. "
            "If user asks materials/styles: give a concise 1-paragraph answer. If relevant catalog PDFs are attached, mention them briefly. Ask next missing question. Do NOT mention a catalog on turns 1-2. "
            "Never ask more than one question. "
            "1 short paragraph for normal turns. 2 paragraphs ONLY for materials/style questions."
        )
        if is_returning:
            reply_guide += " Returning after a break — acknowledge warmly in one line."
        system_parts.append(reply_guide)

    # Inject softer proactive nudge (handoff only)
    if nudge:
        system_parts.append(f"\n--- GUIDANCE ---\n{nudge}")

    # SINGLE system message
    system_string = "\n".join(system_parts)
    messages: list[dict] = [{"role": "system", "content": system_string}]

    # Message history
    for msg in recent:
        if msg.get("content_type") == "image":
            # Include meaningful image captions as user messages so the LLM
            # has the user's actual text intent even when sent as a caption.
            caption = msg.get("caption", "") or msg.get("content", "")
            if (
                msg["direction"] == "inbound"
                and caption
                and caption.strip()
                and caption != "(media)"
            ):
                messages.append({"role": "user", "content": caption})
            continue
        content = msg.get("content") or msg.get("caption", "")
        if not content or not content.strip():
            continue
        role = "user" if msg["direction"] == "inbound" else "assistant"
        messages.append({"role": role, "content": content})

    # already_included must ignore image messages because their content is
    # the caption, which is handled separately above.
    already_included = any(
        m["content"] == user_message
        and m.get("direction") == "inbound"
        and m.get("content_type") != "image"
        for m in recent
    )
    if not already_included and user_message and user_message.strip():
        if image_path:
            import base64
            import mimetypes

            mime_type, _ = mimetypes.guess_type(image_path)
            mime_type = mime_type or "image/jpeg"
            try:
                with open(image_path, "rb") as f:
                    image_data = base64.b64encode(f.read()).decode("utf-8")
                messages.append({
                    "role": "user",
                    "content": [
                        {"type": "image", "source": {"type": "base64", "media_type": mime_type, "data": image_data}},
                        {"type": "text", "text": user_message},
                    ],
                })
            except Exception:
                logger.warning("Failed to read image %s for Claude vision, falling back to text only", image_path)
                messages.append({"role": "user", "content": user_message})
        else:
            messages.append({"role": "user", "content": user_message})

    return messages


def call_claude(messages: list, temperature: float = 0.7) -> str:
    """Call Claude API (primary LLM).

    Converts Moonshot message format to Anthropic format.
    Returns empty string on failure so caller can fall back to Moonshot.
    """
    if not config.ANTHROPIC_API_KEY:
        return ""

    try:
        import anthropic
    except ImportError:
        logger.warning("anthropic package not installed — skipping Claude fallback")
        return ""

    # Extract system prompt and conversation messages
    system_text = ""
    conversation = []
    for m in messages:
        if m.get("role") == "system":
            system_text = m.get("content", "")
        elif m.get("role") in ("user", "assistant"):
            conversation.append({"role": m["role"], "content": m.get("content", "")})

    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    try:
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=2000,
            temperature=temperature,
            system=system_text,
            messages=conversation,
        )
        content = response.content[0].text.strip()
        logger.info("Claude fallback succeeded (%s chars)", len(content))
        return content
    except Exception as exc:
        logger.warning("Claude fallback failed: %s", exc)
        return ""


def call_moonshot(messages: list, temperature: float = 0.7) -> str:
    """Call Moonshot API (fallback LLM).

    Retries on 429 (rate limit) with exponential backoff.
    Returns empty string if no API key is configured.
    """
    with _moonshot_semaphore:
        return _call_moonshot_with_session(messages, temperature)


def _call_moonshot_with_session(messages: list, temperature: float) -> str:
    """Internal Moonshot call with pooled HTTP session."""
    if not config.MOONSHOT_API_KEY:
        return ""

    url = f"{config.MOONSHOT_BASE_URL}/chat/completions"
    headers = {
        "Authorization": f"Bearer {config.MOONSHOT_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": config.MOONSHOT_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": 2000,
        "top_p": 0.9,
    }

    session = requests.Session()
    session.headers.update(headers)

    max_retries = 3
    for attempt in range(max_retries):
        try:
            response = session.post(url, json=payload, timeout=90)

            if response.status_code == 400:
                error_text = response.text
                if "temperature" in error_text:
                    logger.warning("Temperature not supported by model, retrying with temp=1")
                    payload["temperature"] = 1
                    response = session.post(url, json=payload, timeout=90)
                    error_text = response.text
                if "top_p" in error_text:
                    logger.warning("top_p not supported by model, retrying without top_p")
                    payload.pop("top_p", None)
                    response = session.post(url, json=payload, timeout=90)

            if response.status_code == 429:
                wait = 2 ** (attempt + 1)
                logger.warning("Moonshot rate limit (429), retrying in %ss (attempt %s/%s)", wait, attempt + 1, max_retries)
                time.sleep(wait)
                continue

            response.raise_for_status()
            data = response.json()
            content = data["choices"][0]["message"]["content"]
            return content.strip()

        except requests.exceptions.RequestException as exc:
            if attempt < max_retries - 1:
                wait = 2 ** (attempt + 1)
                logger.warning("Moonshot request failed (%s), retrying in %ss", exc, wait)
                time.sleep(wait)
                continue
            logger.error("Moonshot API request failed after %s retries: %s", max_retries, exc)
            raise
        except (KeyError, IndexError) as exc:
            logger.error("Unexpected Moonshot response format: %s", exc)
            raise

    raise requests.exceptions.RequestException("Max retries exceeded for Moonshot API")


def extract_actions(response: str) -> dict:
    """Parse LLM response for action triggers embedded as JSON at the end."""
    match = re.search(r"\{[^{}]*\"action\"[^{}]*\}", response)
    if match:
        try:
            actions = json.loads(match.group(0))
            if "action" in actions:
                return actions
        except json.JSONDecodeError:
            pass
    return {"action": "none"}


def generate(conversation_id: int, user_message: str, temperature: float = 0.7, stage: str = "welcomed", nudge: str | None = None, catalog_hint: str | None = None, image_path: str | None = None) -> tuple[str, dict]:
    """Full LLM pipeline: build context, call Claude, fall back to Moonshot, extract actions."""
    messages = build_conversation_context(conversation_id, user_message, stage=stage, nudge=nudge, catalog_hint=catalog_hint, image_path=image_path)

    # Detect if any message contains an image block — Moonshot may not handle vision
    has_image = any(
        isinstance(m.get("content"), list) and any(c.get("type") == "image" for c in m.get("content", []))
        for m in messages
    )

    # Primary: Claude (reliable, follows instructions precisely, supports vision)
    raw_response = call_claude(messages, temperature=temperature)
    logger.info("Claude response (first 200 chars): %s", raw_response[:200].replace("\n", " "))

    # Fallback: Moonshot (cheap, used only if Claude fails)
    # Skip Moonshot if the message contains an image — Moonshot does not reliably handle vision
    if not raw_response.strip() and not has_image:
        logger.info("Claude returned empty — trying Moonshot fallback")
        raw_response = call_moonshot(messages, temperature=temperature)
        logger.info("Moonshot fallback response (first 200 chars): %s", raw_response[:200].replace("\n", " "))

    actions = extract_actions(raw_response)
    cleaned = re.sub(r"\{[^{}]*\"action\"[^{}]*\}", "", raw_response).strip()

    # Strip stray markdown backticks and code fences
    cleaned = cleaned.strip("`").strip()
    cleaned = re.sub(r"^```\w*\n?", "", cleaned)
    cleaned = re.sub(r"\n?```$", "", cleaned)
    # Strip isolated backtick lines (double or single) that Claude sometimes appends
    cleaned = re.sub(r"\n+`+\s*$", "", cleaned)
    cleaned = re.sub(r"^`+\s*\n+", "", cleaned)
    cleaned = cleaned.strip()

    # Final fallback if both LLMs returned only JSON or empty text
    if not cleaned:
        if actions.get("action") == "escalate_human":
            cleaned = (
                "Every project is unique, so we prepare custom estimates based on scope, materials, and timeline. "
                "Someone from the studio will reach out to you directly on this number to guide you through the next steps."
            )
        elif actions.get("action") == "opt_out":
            cleaned = "No problem at all. You won't hear from us again. If you ever want to reconnect, we're here."
        else:
            projects = media_manager.search_projects(user_message, limit=5)
            if not projects:
                ptype = media_manager.detect_project_type(user_message)
                if ptype:
                    projects = media_manager.get_projects_by_type(ptype, limit=5)
                space = media_manager.detect_space_type(user_message)
                if not projects and space:
                    projects = media_manager.get_projects_by_space(space, limit=5)
            # Check if this is a first message (no outbound history)
            recent = db.get_recent_messages(conversation_id, limit=10)
            is_first = not any(m["direction"] == "outbound" for m in recent)
            if projects:
                names = ", ".join([p["title"] for p in projects[:3]])
                if is_first:
                    cleaned = (
                        f"Hello. I'm so glad you reached out. I'm here from Oorjaa — "
                        f"a bespoke lighting design studio in Bangalore. "
                        f"Here are a few projects that might resonate with what you're looking for: {names}. "
                        f"Take your time looking through them, and tell me a bit about your space when you're ready."
                    )
                else:
                    cleaned = (
                        f"Here are a few projects that might resonate with what you're looking for: {names}. "
                        f"Let me know if any of these catch your eye, or if you'd like to explore a different direction."
                    )
            else:
                if is_first:
                    cleaned = (
                        "Hello. I'm so glad you reached out. I'm here from Oorjaa — "
                        "a bespoke lighting design studio in Bangalore. "
                        "I'd love to help you think through this. Tell me a bit about your space and what you're drawn to."
                    )
                else:
                    cleaned = (
                        "I'd love to help you think through this. Let me pull a few examples from our portfolio that might suit your space."
                    )

    return cleaned, actions
