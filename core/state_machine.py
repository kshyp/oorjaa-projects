"""Oorjaa Projects conversation state machine."""

import logging
from datetime import datetime, timedelta, timezone

import config
import db.connection as db
from core import llm_engine, media_manager, pipedrive_client, whatsapp_api

logger = logging.getLogger(__name__)

STAGES = [
    "welcomed",
    "discovering_project",
    "space_assessment",
    "design_exploration",
    "portfolio_shown",
    "proposal_requested",
    "site_visit_scheduled",
    "budget_discussed",
    "human_handoff",
    "out_of_scope",
    "resting",
    "cold_nurture",
    "closed_won",
    "closed_lost",
]

# Hardcoded keyword triggers
PRICING_KEYWORDS = ["how much", "pricing", "quote", "estimate", "what is the price", "what's the price", "cost of", "price for", "price range", "cost range", "pricey", "expensive", "costly", "too much", "over budget", "out of budget", "cheaper", "discount", "cost?"] 
VISIT_KEYWORDS = ["visit", "come to studio", "can i come", "visit your studio", "visit the studio", "book a visit", "schedule a visit", "come and see", "visit you", "see your studio", "store visit"]
BUY_KEYWORDS = [
    "hire you", "commission", "get started", "move forward with", "engage your services",
    "want to proceed", "ready to start", "let's begin", "start the project", "begin the project",
    "send a proposal", "get a proposal", "request a proposal", "design proposal",
    "help me out", "can you help", "need help with", "want to buy", "interested in buying",
    "how do i buy", "where can i buy", "place an order", "buy from you", "order from you",
    "how to purchase", "i want to order", "i'd like to order", "i would like to order",
    "i'm interested", "im interested", "would love to buy", "want to get", "looking to buy",
    "how can i get", "where do i get", "purchase from you", "get your lights", "get your lamps",
]
STOP_KEYWORDS = ["stop", "unsubscribe", "dont message", "do not message", "don't message"]
LATER_KEYWORDS = ["not now", "later", "maybe later", "some other time", "not today"]
# Expanded to catch misspellings, shorthand, and alternative phrasing
CATALOG_KEYWORDS = [
    "catalog", "catalogs", "catalogue", "catalogues", "collection", "collections",
    "brochure", "brochures", "lookbook", "lookbooks",
    "pdf", "e brochure", "e-brochure",
    "album", "details", "articles", "product list", "menu", "link",
    "price list", "pricelist", "price-list",
    "catelog", "cataloge", "catlogue", "catlog",  # common misspellings
]
MORE_CATALOG_KEYWORDS = [
    "different", "another", "more", "next", "other catalog", "other catalogs",
    "something else", "send others", "show others",
    "complete catalogue", "complete catalog", "all catalog", "all catalogs",
    "all catalogue", "all catalogues", "full catalog", "full catalogue",
]
CUSTOM_OPPORTUNITY_KEYWORDS = ["architect", "designer", "20 lights", "30 lights", "50 lights", "hotel", "restaurant", "hospitality project", "commercial project", "bulk", "project lighting"]

# Out-of-scope inquiries that should not be treated as sales leads
OUT_OF_SCOPE_KEYWORDS = [
    "internship", "intern", "job", "career", "hiring", "position", "vacancy", "employment",
    "collaboration", "partnership", "partner with you", "collab",
    "influencer", "influencer marketing", "ugc", "content creator", "brand ambassador",
    "exhibition", "exhibit", "showcase", "display my work", "rent space", "rent your space",
    "sell my", "distributor", "franchise", "wholesale", "reseller", "dealer",
    "vendor", "supplier", "supply", "sourcing", "procurement",
    "media enquiry", "press", "interview", "feature", "magazine", "blog post",
    "donation", "sponsor", "csr", "social responsibility",
]

OUT_OF_SCOPE_RESPONSE = (
    "Thank you for reaching out. This channel is specifically for bespoke lighting design inquiries. "
    "For careers, internships, or partnerships, please write to hello@oorjaa.com. "
    "If you're looking for lighting for a project, I'd be happy to help — just let me know about your space."
)

# Explicit image request keywords — images ONLY send when user uses these
EXPLICIT_IMAGE_REQUEST_KEYWORDS = [
    "reference", "references", "image", "images", "inspiration",
    "photo", "photos", "picture", "pictures", "pic", "pics",
    "example", "examples", "visual idea", "visual ideas", "design reference",
    "mood board", "moodboard", "moodboards", "sample design", "sample designs",
    "concept", "concepts", "look and feel", "aesthetic reference",
    "style reference", "can i see", "show me some option", "show me some options",
    "show me designs", "send me images", "send me photos", "send me pictures",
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

# Material intent triggers — catalogs routed by material after these
MATERIAL_INTENT_KEYWORDS = [
    "what materials do you use", "materials", "what is this made of",
    "what material is this", "material details", "tell me about the material",
    "finish", "finishes", "texture", "textures", "fibre", "banana fibre",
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
]
INSTALLATION_TIMELINE_KEYWORDS = [
    "install", "installation", "how long", "delivery time", "lead time",
    "when can", "how soon", "timeline", "time frame", "timeframe",
    "turnaround", "how quickly", "how fast", "arrive", "delivered",
]

# Persona detection
LUXURY_KEYWORDS = ["villa", "architect", "designer", "bespoke", "one-of-a-kind", "one of a kind", "custom", "tailor-made", "luxury", "premium", "high-end"]
PRICE_SENSITIVE_KEYWORDS = ["budget", "affordable", "cheaper", "compare", "expensive", "cost", "price", "how much", "discount", "offer"]
ARCHITECT_KEYWORDS = ["architect", "interior designer", "project", "client", "presentation", "mood board", "moodboard", "spec", "specification", "lighting plan", "rfp", "tender"]

# Handoff messages by persona and trigger
HANDOFF_MESSAGES = {
    "pricing": {
        "luxury": "I completely understand wanting to understand the investment. With bespoke pieces, the value is often in the detailing and longevity. I'll have our Oorjaa Design Concierge connect with you and walk you through what feels right for your space.",
        "price_sensitive": "I hear you. With design-led pieces, the difference is often in the detailing and longevity. That said, we can explore directions that align better with your comfort. I'll have our Oorjaa Design Concierge connect and walk you through options.",
        "architect": "I understand — pricing needs to align with the overall project scope. I'll have our Oorjaa Design Concierge connect with you and share a tailored estimate based on your specifications.",
        "default": "Every project is unique, so we prepare custom estimates based on scope, materials, and timeline. Someone from the studio will reach out to you directly on this number to understand your needs and share a tailored proposal.",
    },
    "visit": {
        "luxury": "The studio is in HSR Layout, Bangalore — open Tuesday through Saturday by appointment. For projects outside Bangalore, we also do video consultations through your architect. I'll have our Oorjaa Design Concierge reach out to find a time that works.",
        "price_sensitive": "The studio is in HSR Layout, Bangalore — open Tuesday through Saturday by appointment. For projects outside Bangalore, we also do video consultations. Someone from the team will reach out to you directly on this number to find a time that works.",
        "architect": "The studio is in HSR Layout, Bangalore — open Tuesday through Saturday by appointment. We also do site surveys and video consultations. I'll have our Oorjaa Design Concierge coordinate with you directly.",
        "default": "The studio is in HSR Layout, Bangalore — open Tuesday through Saturday by appointment. For projects outside Bangalore, we also do video consultations and site surveys through your architect. Someone from the team will reach out to you directly on this number to find a time that works.",
    },
    "project": {
        "luxury": "Wonderful. This sounds like something we can tailor beautifully for your space. I'll have our Oorjaa Design Concierge reach out to you right away to guide you through the next steps.",
        "price_sensitive": "Wonderful. I'll have our Oorjaa Design Concierge reach out to you directly on this number to guide you through the next steps — understanding your space, timeline, and vision.",
        "architect": "Wonderful. I'll have our Oorjaa Design Concierge reach out to align on direction before we get into specifics. They can coordinate with your design team directly.",
        "default": "Wonderful. Someone from the Oorjaa team will reach out to you directly on this number to guide you through the next steps — understanding your space, timeline, and vision.",
    },
    "custom": {
        "luxury": "This sounds like a larger requirement, which is exciting. Our Design Concierge team specializes in projects like this. I'll arrange for them to connect with you and take this forward seamlessly.",
        "price_sensitive": "This sounds like a larger requirement. Our Design Concierge team specializes in projects like this. I'll arrange for them to connect with you and share directions that align with your scope.",
        "architect": "This sounds like a significant project. Our Design Concierge team works closely with architects and designers. I'll arrange for them to connect with you and align on the lighting direction.",
        "default": "This sounds like a larger requirement, which is exciting. Our Design Concierge team specializes in projects like this. I'll arrange for them to connect with you and take this forward seamlessly.",
    },
}

def _contains_any(text: str, keywords: list[str]) -> bool:
    lowered = text.lower()
    return any(kw in lowered for kw in keywords)


def _is_out_of_scope(text: str) -> bool:
    """Detect out-of-scope inquiries (internships, partnerships, exhibitions, etc.)."""
    return _contains_any(text, OUT_OF_SCOPE_KEYWORDS)


def _is_opt_out_request(text: str) -> bool:
    """Detect genuine opt-out requests without false positives.

    'stop' is a common English verb, so we only treat it as an opt-out
    when it's the sole word or followed by messaging-related words.
    Phrases like 'dont message' trigger via substring match.
    """
    import re
    lowered = text.lower().strip()
    # Phrases that clearly indicate opt-out intent
    phrases = ["unsubscribe", "dont message", "do not message", "don't message"]
    if any(ph in lowered for ph in phrases):
        return True
    # 'stop' only when it's the only word, or followed by messaging/contact words
    stop_contexts = ["messaging", "contacting", "sending", "texting", "calling", "emailing"]
    # Sole word: just "stop" or "stop."
    if re.fullmatch(r"\bstop\b[.!]?", lowered):
        return True
    # 'stop' followed by messaging context
    if re.search(r"\bstop\s+(" + "|".join(stop_contexts) + r")", lowered):
        return True
    return False


def _has_new_template_field(context: dict, detected_type, detected_space, detected_location, detected_styles, detected_materials, detected_fixture=None) -> bool:
    """Return True if any template field was newly discovered this turn."""
    had_type = context.get("detected_project_type")
    had_space = context.get("detected_space_type")
    had_location = context.get("detected_location")
    had_styles = set(context.get("detected_styles", []))
    had_materials = set(context.get("detected_materials", []))
    had_fixture = context.get("detected_fixture_type")

    new_type = bool(detected_type and not had_type)
    new_space = bool(detected_space and not had_space)
    new_location = bool(detected_location and not had_location)
    new_styles = bool(detected_styles and not had_styles.issuperset(set(detected_styles)))
    new_materials = bool(detected_materials and not had_materials.issuperset(set(detected_materials)))
    new_fixture = bool(detected_fixture and not had_fixture)

    return new_type or new_space or new_location or new_styles or new_materials or new_fixture


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def infer_stage(llm_response: str, current_stage: str) -> str:
    """Infer conversation stage from LLM response."""
    lowered = llm_response.lower()
    stage = current_stage

    if current_stage == "welcomed":
        if any(k in lowered for k in ["room", "space", "project", "home", "office", "hotel", "restaurant", "build", "renovat"]):
            stage = "discovering_project"

    if current_stage in ("welcomed", "discovering_project"):
        if any(k in lowered for k in ["dimension", "height", "size", "square", "feet", "meter", "natural light", "existing"]):
            stage = "space_assessment"

    if current_stage in ("discovering_project", "space_assessment"):
        if any(k in lowered for k in ["material", "paper", "fiber", "bark", "cork", "lantana", "concrete", "lokta", "style", "direction", "aesthetic"]):
            stage = "design_exploration"

    if current_stage in ("space_assessment", "design_exploration"):
        if any(k in lowered for k in ["project", "portfolio", "example", "past work", "we did", "installation", "residence", "restaurant", "hotel"]):
            stage = "portfolio_shown"

    if current_stage in ("portfolio_shown", "design_exploration", "space_assessment"):
        if any(k in lowered for k in ["proposal", "design concept", "plan", "quote", "formal", "document"]):
            stage = "proposal_requested"

    if current_stage in ("proposal_requested", "portfolio_shown", "space_assessment"):
        if any(k in lowered for k in ["visit", "site", "come see", "consultation", "video call", "survey"]):
            stage = "site_visit_scheduled"

    if any(k in lowered for k in ["custom", "bespoke", "made to order", "unique", "one-off", "tailor"]):
        stage = "design_exploration"

    return stage


def detect_persona(text: str, current_persona: str | None = None) -> str:
    """Detect client persona from message text."""
    if current_persona:
        return current_persona
    lowered = text.lower()
    if any(kw in lowered for kw in ARCHITECT_KEYWORDS):
        return "architect"
    if any(kw in lowered for kw in LUXURY_KEYWORDS):
        return "luxury"
    if any(kw in lowered for kw in PRICE_SENSITIVE_KEYWORDS):
        return "price_sensitive"
    return "default"


def _load_store_locations() -> list[dict]:
    """Parse store_locations.txt into structured location list."""
    locations = []
    try:
        with open("store_locations.txt", "r", encoding="utf-8") as f:
            lines = [l.strip() for l in f.readlines()]
    except Exception:
        return locations

    i = 0
    while i < len(lines):
        if lines[i] == "":
            i += 1
            continue
        # Header line: "City - Area:" or "City:"
        header = lines[i]
        city_name = header.split(":")[0].strip()
        address_lines = []
        i += 1
        while i < len(lines) and lines[i] != "":
            address_lines.append(lines[i])
            i += 1
        locations.append({
            "city_label": city_name,
            "address": " ".join(address_lines),
        })
        i += 1
    return locations


def _build_visit_message(persona: str, user_location: str | None = None) -> str:
    """Build a dynamic visit message from store_locations.txt, highlighting user's city."""
    locations = _load_store_locations()
    if not locations:
        return (
            "You're welcome to visit any of our stores — walk in any time between 10 AM and 9 PM, "
            "7 days a week. Our Oorjaa Design Concierge will also reach out to you directly on this number "
            "to coordinate a convenient time and share exact directions."
        )

    # Build location list
    loc_lines = []
    matched_locs = []
    user_loc_lower = (user_location or "").lower()
    for loc in locations:
        city_label = loc["city_label"]
        address = loc["address"]
        loc_lines.append(f"• {city_label}: {address}")
        # Check if user's city matches the location label (e.g. "Bangalore" matches "Bangalore - Indiranagar")
        if user_loc_lower and user_loc_lower in city_label.lower().replace("-", " "):
            matched_locs.append(city_label)

    locations_text = "\n".join(loc_lines)

    base = (
        f"You're welcome to walk into any of our stores any time between 10 AM and 9 PM, 7 days a week.\n\n"
        f"Our locations:\n{locations_text}\n\n"
    )

    if matched_locs:
        if len(matched_locs) == 1:
            base += (
                f"Since you're in {user_location}, the {matched_locs[0]} store would be closest. "
                f"Our Oorjaa Design Concierge will reach out to you directly on this number to coordinate "
                f"a convenient time and share exact directions."
            )
        else:
            stores = ", ".join(matched_locs)
            base += (
                f"Since you're in {user_location}, we have {len(matched_locs)} stores nearby: {stores}. "
                f"Our Oorjaa Design Concierge will reach out to you directly on this number to coordinate "
                f"a convenient time and share exact directions."
            )
    else:
        base += (
            "Our Oorjaa Design Concierge will reach out to you directly on this number to coordinate "
            "a convenient time, share exact directions, and let you know which location works best for your visit."
        )

    # Persona-specific tweaks
    if persona == "luxury":
        base += " They can also arrange a private viewing if you prefer."
    elif persona == "architect":
        base += " They'll be happy to walk you through our process and discuss how we can align with your design vision."

    return base


def get_handoff_message(trigger: str, persona: str, user_location: str | None = None) -> str:
    """Get persona-specific handoff message."""
    if trigger == "visit":
        return _build_visit_message(persona, user_location)
    return HANDOFF_MESSAGES.get(trigger, {}).get(persona, HANDOFF_MESSAGES.get(trigger, {}).get("default", ""))


def _do_hard_handoff(state: dict, context: dict, conversation_id: int, now: datetime, reason: str, persona: str) -> dict:
    """Execute a firm human handoff, update state, sync to Pipedrive, return response."""
    old_stage = state["stage"]
    new_stage = "human_handoff"
    context["handoff_reason"] = reason
    context["outbound_turn_count"] = context.get("outbound_turn_count", 0) + 1
    if not context.get("fep_window_start"):
        context["fep_window_start"] = now.isoformat()
    context["last_contact"] = now.isoformat()
    db.update_conversation(state["phone"], stage=new_stage, context=context)
    db.log_event(conversation_id, "stage_change", old_stage, new_stage, {"reason": reason, "persona": persona})
    sync_to_pipedrive(conversation_id, state["phone"], db.get_customer_profile(conversation_id) or {}, context, reason)
    return {
        "response": get_handoff_message("project", persona),
        "action": "escalate_human",
    }


def _select_proactive_catalogs(context: dict, user_text: str, base_url: str) -> tuple[list[dict], list[dict]]:
    """Select up to 2 matching catalogs for proactive offering.
    Builds search query from conversation context (styles, materials, space) rather than
    just the current user message, to avoid sending unrelated catalogs on generic replies.
    Returns (catalogs_to_send, documents).
    """
    # Build a rich search query from accumulated conversation context
    search_terms = []
    if user_text:
        search_terms.append(user_text)
    for key in ("detected_styles", "detected_materials", "detected_project_type", "detected_space_type"):
        val = context.get(key)
        if val:
            if isinstance(val, list):
                search_terms.extend(val)
            else:
                search_terms.append(str(val))
    search_query = " ".join(search_terms)
    matched_catalogs = media_manager.search_catalogs(search_query, limit=10) if search_terms else []
    # Only fall back to all catalogs if we have no prior context at all (very early turns)
    if not matched_catalogs and not any(context.get(k) for k in ("detected_styles", "detected_materials", "detected_project_type")):
        matched_catalogs = media_manager.get_catalogs()
    already_sent = set(context.get("catalogs_sent", []))
    catalogs_to_send = []
    for c in matched_catalogs:
        if len(catalogs_to_send) >= 2:
            break
        if c["id"] not in already_sent:
            catalogs_to_send.append(c)
    documents = []
    for c in catalogs_to_send:
        pdf_url = media_manager.get_catalog_pdf_url(c["id"], base_url) if base_url else None
        if pdf_url:
            documents.append({
                "url": pdf_url,
                "filename": f"{c['title']}.pdf",
                "caption": f"{c['title']} — Oorjaa collection catalog",
            })
    return catalogs_to_send, documents


def _route_catalogs_by_material(user_text: str) -> list[dict]:
    """Route catalogs by material intent.

    Returns a list of catalog dicts matched to the material the user asked about.
    Cement/faux cement → Wabi Sabi, Oxide, Fibre Fables (top 2)
    Cork → Uncork
    Lantana → Lantana
    """
    lowered = user_text.lower()
    # Semantic mapping: banana fabric → banana fibre
    if "banana fabric" in lowered:
        lowered = lowered.replace("banana fabric", "banana fibre")

    # Cement / faux cement
    if "cement" in lowered or "faux cement" in lowered or "concrete" in lowered:
        targets = ["wabi-sabi", "oxide", "fibre fables"]
        matched = []
        for c in media_manager.get_catalogs():
            core = media_manager._catalog_core_name(c.get("title", ""))
            if any(t in core for t in targets):
                matched.append(c)
        # Return top 2 (WhatsApp send limit practical cap)
        return matched[:2]

    # Cork
    if "cork" in lowered:
        for c in media_manager.get_catalogs():
            core = media_manager._catalog_core_name(c.get("title", ""))
            if core == "uncork":
                return [c]

    # Lantana
    if "lantana" in lowered:
        for c in media_manager.get_catalogs():
            core = media_manager._catalog_core_name(c.get("title", ""))
            if core == "lantana":
                return [c]

    return []


def process_message(state: dict, user_text: str, base_url: str = "", image_path: str | None = None) -> dict:
    """Process an inbound message and return response + action."""
    now = _utcnow()
    conversation_id = state["id"]
    context = state.get("context") or {}

    # Ensure WhatsApp user name is available in context for downstream use (Pipedrive, etc.)
    if state.get("name") and not context.get("name"):
        context["name"] = state["name"]
        db.update_conversation(state["phone"], context=context)

    # 1. Check opt-out — auto-clear if user re-engages with a non-opt-out message
    if state.get("opt_out"):
        if _is_opt_out_request(user_text):
            return {"response": None, "action": "ignored"}
        # User messaged again after opting out — treat as re-engagement
        state["opt_out"] = 0
        db.update_conversation(state["phone"], opt_out=0)
        db.log_event(conversation_id, "opt_out_cleared", None, None, {"reason": "user_reengaged", "message": user_text[:100]})

    # 2. Check do-not-disturb
    dnd = state.get("do_not_disturb_until")
    if dnd:
        try:
            dnd_dt = datetime.fromisoformat(dnd)
            if now < dnd_dt:
                return {"response": None, "action": "deferred"}
        except Exception:
            pass

    # 2b. Out-of-scope filter — internships, partnerships, exhibitions, etc.
    # If already out_of_scope and user sends another out-of-scope message, stay there.
    # If already out_of_scope and user sends a real inquiry, allow normal processing.
    is_ooo = _is_out_of_scope(user_text)
    if is_ooo and state["stage"] != "out_of_scope":
        old_stage = state["stage"]
        new_stage = "out_of_scope"
        context["out_of_scope"] = True
        context["out_of_scope_reason"] = user_text[:200]
        db.update_conversation(state["phone"], stage=new_stage, context=context)
        db.log_event(conversation_id, "stage_change", old_stage, new_stage, {"reason": "out_of_scope", "message": user_text[:200]})
        # Sync to Pipedrive as Cold lead so the team can see it but isn't alerted
        sync_to_pipedrive(conversation_id, state["phone"], db.get_customer_profile(conversation_id) or {}, context, "out_of_scope")
        return {
            "response": OUT_OF_SCOPE_RESPONSE,
            "action": "out_of_scope",
        }
    if is_ooo and state["stage"] == "out_of_scope":
        # Already out_of_scope — send decline again but don't create duplicate events
        return {
            "response": OUT_OF_SCOPE_RESPONSE,
            "action": "out_of_scope",
        }

    # Track if this is the first bot response for early Pipedrive sync
    is_first_contact = context.get("outbound_turn_count", 0) == 0

    # Detect/update persona
    current_persona = context.get("client_persona")
    new_persona = detect_persona(user_text, current_persona)
    if new_persona != current_persona:
        context["client_persona"] = new_persona

    # Detect and persist project type, space type, location, style, materials, fixture type across turns
    detected_type = media_manager.detect_project_type(user_text)
    detected_space = media_manager.detect_space_type(user_text)
    detected_location = media_manager.detect_location(user_text)
    detected_styles = media_manager.detect_style_preferences(user_text)
    detected_materials = media_manager.detect_material_preferences(user_text)
    detected_fixture = media_manager.detect_fixture_type(user_text)

    # If user mentions outdoor keywords (deck, pool, patio, etc.), prioritize outdoor space type
    outdoor_keywords = media_manager.detect_outdoor_keywords(user_text)
    if outdoor_keywords and detected_space not in ("Outdoor", "Terrace", "Courtyard", "Balcony"):
        detected_space = "Outdoor"

    # Check if any template field is NEW this turn (triggers image send)
    new_field_discovered = _has_new_template_field(
        context, detected_type, detected_space, detected_location, detected_styles, detected_materials, detected_fixture
    )

    if detected_type:
        context["detected_project_type"] = detected_type
    if detected_space:
        context["detected_space_type"] = detected_space
    if detected_location:
        context["detected_location"] = detected_location
    if detected_styles:
        existing_styles = set(context.get("detected_styles", []))
        existing_styles.update(detected_styles)
        context["detected_styles"] = sorted(existing_styles)
    if detected_materials:
        existing_mats = set(context.get("detected_materials", []))
        existing_mats.update(detected_materials)
        context["detected_materials"] = sorted(existing_mats)
    if detected_fixture:
        context["detected_fixture_type"] = detected_fixture
    # Save immediately so build_conversation_context() sees it on reload
    if any([detected_type, detected_space, detected_location, detected_styles, detected_materials, detected_fixture]):
        db.update_conversation(state["phone"], context=context)

    # ------------------------------------------------------------------
    # LEAD SCORING & TEMPERATURE (computed early, used by gates + LLM context)
    # ------------------------------------------------------------------
    from core import lead_scoring
    nudge = None
    filled = 0
    total = len(lead_scoring.REQUIRED_FIELDS)
    call_score = 0
    try:
        existing_profile = db.get_customer_profile(conversation_id) or {}
        filled, total = lead_scoring.get_template_progress(existing_profile, context)
        call_score = lead_scoring.compute_call_readiness(existing_profile, context)
    except Exception as exc:
        logger.warning("Lead scoring error (non-critical): %s", exc)

    outbound_turn_count = context.get("outbound_turn_count", 0)
    is_materials_question = _contains_any(user_text, MATERIAL_INTENT_KEYWORDS)
    has_pricing_timeline = _contains_any(user_text, PRICING_KEYWORDS) or _contains_any(user_text, INSTALLATION_TIMELINE_KEYWORDS)

    lead_temperature = lead_scoring.compute_lead_temperature(
        filled, outbound_turn_count, is_materials_question, has_pricing_timeline
    )
    prev_temperature = context.get("lead_temperature")
    if lead_temperature != prev_temperature:
        context["lead_temperature"] = lead_temperature
        db.update_conversation(state["phone"], context=context)
        db.log_event(
            conversation_id,
            "lead_temperature_change",
            prev_temperature or "none",
            lead_temperature,
            {"filled": filled, "turns": outbound_turn_count, "materials_q": is_materials_question, "pricing_q": has_pricing_timeline},
        )
        logger.info(
            "Lead temperature for %s: %s (filled=%s, turns=%s, materials=%s, pricing=%s)",
            state["phone"], lead_temperature, filled, outbound_turn_count, is_materials_question, has_pricing_timeline
        )
        # Sync to Pipedrive whenever temperature changes
        sync_to_pipedrive(conversation_id, state["phone"], db.get_customer_profile(conversation_id) or {}, context, "temperature_change")
    # ------------------------------------------------------------------

    # If conversation was in human_handoff, stay there unless user explicitly
    # signals they want to restart exploration. Pricing/visit/buy messages
    # after handoff get a brief handoff reinforcement, not a template restart.
    if state["stage"] in ("human_handoff", "site_visit_scheduled"):
        explicit_reengagement = ["i want to explore more", "explore more", "new project", "another project", "start over", "different direction", "other options", "something else"]
        if _contains_any(user_text, explicit_reengagement):
            old_stage = state["stage"]
            new_stage = "portfolio_shown"
            state["stage"] = new_stage
            db.update_conversation(state["phone"], stage=new_stage, context=context)
            db.log_event(conversation_id, "stage_change", old_stage, new_stage, {"reason": "user explicitly re-engaged after handoff"})
        elif _contains_any(user_text, PRICING_KEYWORDS):
            sync_to_pipedrive(conversation_id, state["phone"], db.get_customer_profile(conversation_id) or {}, context, "pricing_reescalation")
            return {"response": get_handoff_message("pricing", new_persona), "action": "escalate_human"}
        elif _contains_any(user_text, VISIT_KEYWORDS):
            sync_to_pipedrive(conversation_id, state["phone"], db.get_customer_profile(conversation_id) or {}, context, "visit_reescalation")
            return {"response": get_handoff_message("visit", new_persona, user_location=context.get("detected_location")), "action": "escalate_human"}
        elif _contains_any(user_text, BUY_KEYWORDS):
            sync_to_pipedrive(conversation_id, state["phone"], db.get_customer_profile(conversation_id) or {}, context, "project_reescalation")
            return {"response": get_handoff_message("project", new_persona), "action": "escalate_human"}
        # For all other messages after handoff, stay in current handoff stage.
        # The LLM will handle it as a brief reply (no template restart).

    # 3. HARD HANDOFF GATES — definitive, bypass LLM
    outbound_turn_count = context.get("outbound_turn_count", 0)

    # Gate 1: 4+ template fields filled AND 4+ outbound turns → firm handoff
    if filled >= 4 and outbound_turn_count >= 4 and state["stage"] not in ("human_handoff", "site_visit_scheduled", "resting", "out_of_scope"):
        logger.info("Hard handoff (4+ fields) for %s — filled=%s", state["phone"], filled)
        return _do_hard_handoff(state, context, conversation_id, now, "template_complete", new_persona)

    # Gate 2: 5+ outbound turns → firm handoff
    if outbound_turn_count >= 5 and state["stage"] not in ("human_handoff", "site_visit_scheduled", "resting", "out_of_scope"):
        logger.info("Hard handoff (max turns) for %s — turns=%s", state["phone"], outbound_turn_count)
        return _do_hard_handoff(state, context, conversation_id, now, "max_turns", new_persona)

    # Gate 3: 4+ fields + pricing/installation/timeline → firm handoff
    if filled >= 4 and state["stage"] not in ("human_handoff", "site_visit_scheduled", "resting", "out_of_scope"):
        if _contains_any(user_text, PRICING_KEYWORDS) or _contains_any(user_text, INSTALLATION_TIMELINE_KEYWORDS):
            logger.info("Hard handoff (4+ fields + pricing/timeline) for %s", state["phone"])
            return _do_hard_handoff(state, context, conversation_id, now, "pricing_or_timeline", new_persona)

    # Keep existing visit/buy escalations (score-based, softer)
    if _contains_any(user_text, VISIT_KEYWORDS) and call_score >= 30:
        old_stage = state["stage"]
        new_stage = "site_visit_scheduled"
        context["visit_requested"] = True
        context["handoff_reason"] = "visit"
        db.update_conversation(state["phone"], stage=new_stage, context=context)
        db.log_event(conversation_id, "stage_change", old_stage, new_stage, {"reason": "site visit or consultation request", "persona": new_persona})
        sync_to_pipedrive(conversation_id, state["phone"], {}, context, "visit")
        return {
            "response": get_handoff_message("visit", new_persona, user_location=context.get("detected_location")),
            "action": "escalate_human",
        }

    if _contains_any(user_text, BUY_KEYWORDS) and call_score >= 45:
        old_stage = state["stage"]
        new_stage = "human_handoff"
        context["handoff_reason"] = "project"
        db.update_conversation(state["phone"], stage=new_stage, context=context)
        db.log_event(conversation_id, "stage_change", old_stage, new_stage, {"reason": "project inquiry", "persona": new_persona})
        sync_to_pipedrive(conversation_id, state["phone"], {}, context, "project")
        return {
            "response": get_handoff_message("project", new_persona),
            "action": "escalate_human",
        }

    # Custom opportunity signals enrich context but do NOT auto-handoff.
    # The LLM will show relevant portfolio and guide naturally toward a call.
    if _contains_any(user_text, CUSTOM_OPPORTUNITY_KEYWORDS):
        context["custom_opportunity"] = True
        context["high_intent_signals"] = context.get("high_intent_signals", []) + ["custom_opportunity_keyword"]

    if _is_opt_out_request(user_text):
        db.update_conversation(state["phone"], opt_out=True)
        db.log_event(conversation_id, "opt_out", str(state.get("opt_out")), "True", {})
        return {
            "response": "No problem at all. You won't hear from us again. If you ever want to reconnect, we're here.",
            "action": "opt_out",
        }

    if _contains_any(user_text, LATER_KEYWORDS):
        old_stage = state["stage"]
        new_stage = "resting"
        dnd_until = (now + timedelta(days=30)).isoformat()
        db.update_conversation(state["phone"], stage=new_stage, do_not_disturb_until=dnd_until, context=context)
        db.log_event(conversation_id, "stage_change", old_stage, new_stage, {"reason": "user requested later"})
        return {
            "response": "No rush at all. Take your time. I'll be here whenever you're ready.",
            "action": "rest",
        }

    # Catalog request handling — send up to 2 matching PDF documents
    if _contains_any(user_text, CATALOG_KEYWORDS):
        matched_catalogs = media_manager.search_catalogs(user_text, limit=10)
        # Fallback: if search returns nothing, pick from all catalogs
        if not matched_catalogs:
            matched_catalogs = media_manager.get_catalogs()

        # Detect explicitly named catalogs (user asked for specific ones by name)
        explicitly_named = media_manager.extract_catalog_mentions(user_text)
        named_ids = {c["id"] for c in explicitly_named}

        # Check if user is asking for "different/another/more"
        asking_for_more = _contains_any(user_text, MORE_CATALOG_KEYWORDS)

        already_sent = set(context.get("catalogs_sent", []))
        catalogs_to_send = []

        # First pass: include explicitly named catalogs (even if already sent)
        for c in explicitly_named:
            if c not in catalogs_to_send:
                catalogs_to_send.append(c)
            if len(catalogs_to_send) >= 2:
                break

        # Second pass: fill remaining slots with unshown matches
        for c in matched_catalogs:
            if len(catalogs_to_send) >= 2:
                break
            if c["id"] in named_ids:
                continue
            if c["id"] not in already_sent:
                catalogs_to_send.append(c)

        # If asking for more/different but nothing new found, try any unsent catalog
        if asking_for_more and len(catalogs_to_send) == 0:
            for c in media_manager.get_catalogs():
                if len(catalogs_to_send) >= 2:
                    break
                if c["id"] not in already_sent:
                    catalogs_to_send.append(c)

        if catalogs_to_send:
            documents = []
            images = []
            sent_ids = []
            for catalog in catalogs_to_send:
                pdf_url = media_manager.get_catalog_pdf_url(catalog["id"], base_url) if base_url else None
                thumb_url = media_manager.get_catalog_image_url(catalog["id"])
                if pdf_url:
                    documents.append({
                        "url": pdf_url,
                        "filename": f"{catalog['title']}.pdf",
                        "caption": f"{catalog['title']} — Oorjaa collection catalog",
                    })
                elif thumb_url:
                    images.append({"url": thumb_url, "caption": f"{catalog['title']} — Oorjaa collection catalog"})
                sent_ids.append(catalog["id"])
            context["catalogs_sent"] = context.get("catalogs_sent", []) + sent_ids
            context["last_contact"] = now.isoformat()
            db.update_conversation(state["phone"], context=context)
            db.log_event(conversation_id, "catalog_sent", "", ", ".join(sent_ids), {"titles": [c["title"] for c in catalogs_to_send]})

            if len(catalogs_to_send) == 2:
                text = (
                    f"Here are our {catalogs_to_send[0]['title']} and {catalogs_to_send[1]['title']}. "
                    "If you'd like to see specific projects or have questions, just ask."
                )
            else:
                text = (
                    f"Here's our {catalogs_to_send[0]['title']}. "
                    "If you'd like to see specific projects or have questions, just ask."
                )

            # Sync to Pipedrive on every turn, including catalog sends
            sync_to_pipedrive(conversation_id, state["phone"], db.get_customer_profile(conversation_id) or {}, context, "catalog_sent")

            if documents:
                result = {
                    "response": text,
                    "action": "send_document",
                    "documents": documents,
                }
                if images:
                    result["images"] = images
                return result
            # Fallback to thumbnails if PDF proxy isn't available
            return {
                "response": text,
                "action": "send_images",
                "images": images,
            }

    # ------------------------------------------------------------------
    # MATERIAL-INTENT CATALOG ROUTING (replaces proactive catalog offering)
    # ------------------------------------------------------------------
    catalog_hint = None
    documents = []
    catalog_offered = context.get("catalog_offered", False)

    # Route catalogs by material intent ONLY — no broad-spectrum proactive offering
    if is_materials_question and outbound_turn_count > 0 and state["stage"] not in ("human_handoff", "site_visit_scheduled", "resting", "out_of_scope"):
        routed = _route_catalogs_by_material(user_text)
        already_sent = set(context.get("catalogs_sent", []))
        catalogs_to_send = []
        for c in routed:
            if len(catalogs_to_send) >= 2:
                break
            if c["id"] not in already_sent:
                catalogs_to_send.append(c)

        # Fallback to semantic search only if no specific material route matched
        if not catalogs_to_send and not catalog_offered:
            catalogs_to_send, docs = _select_proactive_catalogs(context, user_text, base_url)
            if catalogs_to_send:
                documents = docs

        if catalogs_to_send:
            titles = " and ".join([c["title"] for c in catalogs_to_send])
            catalog_hint = (
                f"The user asked about materials/styles. Give a concise 1-paragraph answer. "
                f"Mention that the {titles} catalog(s) go deeper into this — PDFs are attached. "
                f"Ask the next missing template question. "
                f"Do NOT say someone will reach out. Continue the conversation naturally."
            )
            # Build documents if not already built by fallback
            if not documents:
                for c in catalogs_to_send:
                    pdf_url = media_manager.get_catalog_pdf_url(c["id"], base_url) if base_url else None
                    if pdf_url:
                        documents.append({
                            "url": pdf_url,
                            "filename": f"{c['title']}.pdf",
                            "caption": f"{c['title']} — Oorjaa collection catalog",
                        })
            context["catalog_offered"] = True
            context["catalogs_sent"] = context.get("catalogs_sent", []) + [c["id"] for c in catalogs_to_send]
            logger.info("Material-routed catalogs for %s: %s", state["phone"], [c["title"] for c in catalogs_to_send])
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # FAST-PATH: explicit photo / reference / example requests
    # Skip LLM entirely and serve matching project images directly.
    # ------------------------------------------------------------------
    is_explicit_content_request = (
        _contains_any(user_text, EXPLICIT_IMAGE_REQUEST_KEYWORDS)
        and not _contains_any(user_text, VISIT_KEYWORDS)
        and not _contains_any(user_text, PRICING_KEYWORDS)
        and state["stage"] not in ("human_handoff", "site_visit_scheduled", "resting", "out_of_scope")
    )

    if is_explicit_content_request and base_url and not documents:
        # Build search query from everything we know
        detected_styles_fp = context.get("detected_styles", [])
        detected_materials_fp = context.get("detected_materials", [])
        search_query_fp = " ".join(filter(None, [
            user_text,
            context.get("detected_fixture_type", ""),
            context.get("detected_project_type", ""),
            context.get("detected_location", ""),
            context.get("detected_space_type", ""),
            " ".join(detected_styles_fp),
            " ".join(detected_materials_fp),
        ]))

        preferred_type_fp = context.get("detected_project_type") or media_manager.detect_project_type(user_text)

        # Find matching projects
        matched_projects = media_manager.search_projects(search_query_fp, limit=10, preferred_type=preferred_type_fp) if search_query_fp.strip() else []
        if not matched_projects and preferred_type_fp:
            matched_projects = media_manager.get_projects_by_type(preferred_type_fp, limit=10)
        if not matched_projects:
            # Zero context fallback: send diverse popular projects
            matched_projects = media_manager.get_portfolio()

        # Get previously shown images
        raw_shown_fp = context.get("last_projects_shown", {})
        if isinstance(raw_shown_fp, list):
            already_shown_fp = {pid: [] for pid in raw_shown_fp}
        else:
            already_shown_fp = raw_shown_fp if raw_shown_fp else {}

        image_data_fp = []
        to_send_fp = []
        to_send_ids_fp = set()
        max_images_fp = 2

        for p in matched_projects:
            if len(to_send_fp) >= max_images_fp:
                break
            if p["id"] in to_send_ids_fp:
                continue
            shown = already_shown_fp.get(p["id"], [])
            next_img = media_manager.get_next_project_image(p["id"], base_url, shown)
            if next_img:
                img_url, _ = next_img
                image_data_fp.append({
                    "url": img_url,
                    "caption": f"{p['title']} — {p.get('type', '')} project in {p.get('location', '')}",
                })
                to_send_fp.append(p)
                to_send_ids_fp.add(p["id"])
                already_shown_fp.setdefault(p["id"], [])
                if img_url not in already_shown_fp[p["id"]]:
                    already_shown_fp[p["id"]].append(img_url)

        if image_data_fp:
            # Build brief, non-qualifying response text
            space_desc = context.get("detected_space_type", "")
            style_desc = ", ".join(context.get("detected_styles", [])[:2])
            if space_desc and style_desc:
                text_fp = f"Here are a few references for {style_desc} {space_desc.lower()} lighting. Let me know if any direction stands out."
            elif space_desc:
                text_fp = f"Here are a few references for {space_desc.lower()} lighting. Let me know if any direction stands out."
            else:
                text_fp = "Here are a few references from our portfolio. Let me know if any direction stands out."

            # Update context (mirrors post-LLM updates)
            context["contact_count"] = context.get("contact_count", 0) + 1
            context["outbound_turn_count"] = context.get("outbound_turn_count", 0) + 1
            if not context.get("fep_window_start"):
                context["fep_window_start"] = now.isoformat()
            context["last_contact"] = now.isoformat()
            context["last_projects_shown"] = already_shown_fp
            if to_send_fp:
                context["last_mentioned_projects"] = [p["id"] for p in to_send_fp]
            db.update_conversation(state["phone"], context=context)
            db.log_event(conversation_id, "image_sent", "", ", ".join([p["id"] for p in to_send_fp]), {"titles": [p["title"] for p in to_send_fp]})

            return {
                "response": text_fp,
                "action": "send_images",
                "images": image_data_fp,
            }
    # ------------------------------------------------------------------

    # 4. LLM-generated response
    try:
        cleaned_response, actions = llm_engine.generate(
            conversation_id, user_text, temperature=0.7, stage=state["stage"], nudge=None, catalog_hint=catalog_hint, image_path=image_path
        )
    except Exception as exc:
        logger.error("LLM generation failed: %s", exc)

        # Strengthened fallback: no project images, direct handoff with context
        cleaned_response = (
            "I'm having a little trouble connecting right now. "
            "Let me have our Oorjaa Design Concierge reach out to you directly on this number — "
            "they'll be able to guide you through this properly."
        )
        actions = {"action": "escalate_human", "reason": "llm_error"}

    # Extract projects the AI just mentioned
    mentioned = media_manager.extract_project_mentions(cleaned_response)

    # Determine if user explicitly asked for images (needed before catalog auto-send)
    is_explicit_image_request = _contains_any(user_text, EXPLICIT_IMAGE_REQUEST_KEYWORDS)

    # ------------------------------------------------------------------
    # CATALOG DETECTION: if LLM mentioned a catalog, auto-send PDF
    # ONLY auto-send when no catalogs were already queued (proactive nudge
    # or explicit request). Prevents text-image disconnect where LLM deviates
    # from the catalog_hint and mentions different catalogs than selected.
    # SKIP auto-send if the user explicitly asked for images/photos — we don't
    # want to send a catalog when the user requested visual references.
    # ------------------------------------------------------------------
    if not documents and not is_explicit_image_request:
        llm_mentioned_catalogs = media_manager.extract_catalog_mentions(cleaned_response)
        already_sent = set(context.get("catalogs_sent", []))
        for c in llm_mentioned_catalogs:
            if c["id"] in already_sent:
                continue
            pdf_url = media_manager.get_catalog_pdf_url(c["id"], base_url) if base_url else None
            if pdf_url:
                documents.append({
                    "url": pdf_url,
                    "filename": f"{c['title']}.pdf",
                    "caption": f"{c['title']} — Oorjaa collection catalog",
                })
                already_sent.add(c["id"])
                context["catalogs_sent"] = context.get("catalogs_sent", []) + [c["id"]]
                logger.info("Auto-sent catalog PDF for %s after LLM mention: %s", state["phone"], c["title"])
        if llm_mentioned_catalogs:
            context["catalog_offered"] = True
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # MEMORY ENGINE: extract preferences + detect project interactions
    # ------------------------------------------------------------------
    from core import memory_engine
    try:
        existing_profile = db.get_customer_profile(conversation_id) or {}
        delta = memory_engine.extract_preferences(user_text, existing_profile)
        if delta:
            new_profile = memory_engine.merge_profile(existing_profile, delta)
            memory_engine.save_profile(conversation_id, new_profile)
            logger.info("Updated customer profile for %s: %s", state["phone"], list(delta.keys()))

        # Fast-path email detection
        email = memory_engine._extract_email(user_text)
        if email:
            existing_profile = db.get_customer_profile(conversation_id) or {}
            if not existing_profile.get("email"):
                existing_profile["email"] = email
                memory_engine.save_profile(conversation_id, existing_profile)
                logger.info("Email captured for %s: %s", state["phone"], email)

        # Detect like/dislike for mentioned projects
        interactions = memory_engine.detect_project_interactions(user_text, mentioned)
        for inter in interactions:
            memory_engine.log_interaction(
                conversation_id, inter["project_id"], inter["interaction_type"], inter["context"]
            )
            # Also update profile liked/disliked lists
            existing_profile = db.get_customer_profile(conversation_id) or {}
            if inter["interaction_type"] == "liked" and inter["project_id"] not in existing_profile.get("projects_liked", []):
                existing_profile.setdefault("projects_liked", []).append(inter["project_id"])
                memory_engine.save_profile(conversation_id, existing_profile)
            elif inter["interaction_type"] == "disliked" and inter["project_id"] not in existing_profile.get("projects_disliked", []):
                existing_profile.setdefault("projects_disliked", []).append(inter["project_id"])
                memory_engine.save_profile(conversation_id, existing_profile)

        # Check for session idle and generate summary
        last_contact = context.get("last_contact")
        if last_contact:
            try:
                last_dt = datetime.fromisoformat(last_contact)
                if now - last_dt > timedelta(hours=24):
                    # Session was idle — summarize previous session messages
                    since = (last_dt - timedelta(hours=1)).isoformat()
                    session_messages = db.get_messages_since(conversation_id, since)
                    if len(session_messages) >= 3:
                        memory_engine.save_summary(conversation_id, session_messages)
                        logger.info("Saved session summary for %s", state["phone"])
            except Exception as exc:
                logger.warning("Session summary check failed: %s", exc)
    except Exception as exc:
        logger.warning("Memory engine error (non-critical): %s", exc)
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # IMAGE SENDING: aligned with LLM mentions + explicit user requests
    # ------------------------------------------------------------------
    image_data = []
    to_send = []

    # Determine max images: normally 1, but allow 2 if user explicitly asks for more
    asking_for_more_projects = _contains_any(user_text, [
        "different project", "different projects",
        "another project", "another projects", "another one",
        "next project", "next projects", "next one",
        "other project", "other projects", "something else",
        "more pictures", "more images", "more photos", "more project", "more projects",
        "other pictures", "other images",
    ])
    max_images = 3 if asking_for_more_projects else 2

    # Gate: images ONLY on explicit request keywords, never proactive.
    # Don't stack images on top of catalogs in the same turn.
    # Never treat visit or pricing requests as image requests.
    outbound_turn_count = context.get("outbound_turn_count", 0)
    has_catalogs_this_turn = bool(documents)
    allow_images = (
        base_url
        and not has_catalogs_this_turn          # Don't stack with catalogs
        and is_explicit_image_request           # ONLY when user explicitly asks
        and not _contains_any(user_text, VISIT_KEYWORDS)   # Visit requests are not image requests
        and not _contains_any(user_text, PRICING_KEYWORDS) # Pricing questions are not image requests
    )

    # Backward-compat: last_projects_shown may be a list of project IDs (old)
    # or a dict {project_id: [shown_image_urls]} (new).
    raw_shown = context.get("last_projects_shown", {})
    if isinstance(raw_shown, list):
        # Migrate old format: treat each project as having its primary image shown
        already_shown = {pid: [] for pid in raw_shown}
    else:
        already_shown = raw_shown if raw_shown else {}

    def _get_shown_images_for_project(project_id: str) -> list[str]:
        return already_shown.get(project_id, [])

    def _add_shown_image(project_id: str, url: str) -> None:
        already_shown.setdefault(project_id, [])
        if url not in already_shown[project_id]:
            already_shown[project_id].append(url)

    def _project_matches_context(p: dict) -> bool:
        """Filter out irrelevant projects (e.g. commercial for residential query).
        
        Always allow projects that match the explicitly requested fixture type,
        even if the broad project type differs (e.g. wall lamps tagged Hospitality
        for a Residential bedroom query).
        """
        detected_fixture = context.get("detected_fixture_type", "").lower()
        proj_fixture = p.get("fixture_type", "").lower()
        if detected_fixture and proj_fixture:
            # Normalize: 'wall lamp' matches 'wall installation' etc.
            if detected_fixture.replace(" ", "") in proj_fixture.replace(" ", "") or proj_fixture.replace(" ", "") in detected_fixture.replace(" ", ""):
                return True
            # Broader match: 'wall' matches both 'wall lamp' and 'wall installation'
            if "wall" in detected_fixture and "wall" in proj_fixture:
                return True
            if "floor" in detected_fixture and "floor" in proj_fixture:
                return True
            if "ceiling" in detected_fixture and "ceiling" in proj_fixture:
                return True
            if "hanging" in detected_fixture and "hanging" in proj_fixture:
                return True

        detected_type = context.get("detected_project_type", "").lower()
        if not detected_type:
            return True
        proj_type = p.get("type", "").lower()
        # Allow same type or broad categories that overlap
        if detected_type == proj_type:
            return True
        if detected_type in ("residential", "home") and proj_type in ("residential", "hospitality"):
            return True
        if detected_type in ("commercial", "office", "retail") and proj_type in ("commercial", "retail", "hospitality"):
            return True
        if detected_type in ("hospitality", "restaurant", "hotel") and proj_type in ("hospitality", "commercial", "retail"):
            return True
        return False

    # 1. LLM-mentioned projects → auto-send images ONLY when user explicitly requested them.
    #    This aligns the visual with what the LLM describes in its response.
    #    We still track mentions for memory/interaction logging.

    # 2. Explicit user requests → send up to max_images relevant images
    explicitly_named_projects = media_manager.extract_project_mentions(user_text)
    named_project_ids = {p["id"] for p in explicitly_named_projects}

    # Detect if user is asking for a specifically named project that doesn't exist
    # e.g., "show me the Starlit courtyard" — named request with no match
    def _is_specific_named_request(text: str) -> bool:
        lowered = text.lower()
        triggers = ["show me the", "send me the", "where is the", "what about the", "pls show me the", "please show me the"]
        # Generic terms that indicate a broad request, not a specific named project
        generic_terms = [
            "living room", "dining room", "bedroom", "kitchen", "bathroom", "staircase",
            "corridor", "passage", "lobby", "foyer", "office", "restaurant", "bar",
            "lounge", "spa", "hotel", "retail", "store", "mall", "showroom", "airport",
            "terminal", "outdoor", "indoor", "courtyard", "terrace", "deck", "balcony",
            "garden", "landscape", "catalog", "collection", "pdf", "brochure", "options",
            "ideas", "examples", "references", "images", "photos", "pictures",
        ]
        for trigger in triggers:
            idx = lowered.find(trigger)
            if idx != -1:
                remainder = lowered[idx + len(trigger):].strip()
                # If remainder starts with a generic term, it's a broad request
                if any(remainder.startswith(g) for g in generic_terms):
                    continue
                return True
        return False

    specific_named_request = (
        not explicitly_named_projects
        and _is_specific_named_request(user_text)
    )

    explicit_photo_request = (
        base_url
        and allow_images
        and (is_explicit_image_request or asking_for_more_projects or explicitly_named_projects)
        and not specific_named_request
    )

    if explicit_photo_request:
        # Sanitize profile preferences: remove any that match project/catalog names
        forbidden_names = set()
        for p in media_manager.get_portfolio():
            forbidden_names.add(p.get("title", "").lower().strip())
        for c in media_manager.get_catalogs():
            forbidden_names.add(c.get("title", "").lower().strip())

        detected_styles = [s for s in context.get("detected_styles", []) if s.lower().strip() not in forbidden_names]
        detected_materials = [m for m in context.get("detected_materials", []) if m.lower().strip() not in forbidden_names]

        # Include outdoor keywords from user text to improve spatial relevance
        outdoor_terms = " ".join(media_manager.detect_outdoor_keywords(user_text))

        search_query = " ".join(filter(None, [
            user_text,
            context.get("detected_fixture_type", ""),
            context.get("detected_project_type", ""),
            context.get("detected_location", ""),
            context.get("detected_space_type", ""),
            " ".join(detected_styles),
            " ".join(detected_materials),
            outdoor_terms,
        ]))

        preferred_type = context.get("detected_project_type") or media_manager.detect_project_type(user_text)

        to_send_ids = {x["id"] for x in to_send}

        # NEW: First priority — projects the LLM mentioned in its response.
        # This makes sent images match the projects the LLM actually describes.
        if is_explicit_image_request and mentioned:
            for p in mentioned:
                if len(to_send) >= max_images:
                    break
                if p["id"] in to_send_ids:
                    continue
                if not _project_matches_context(p):
                    continue
                shown = _get_shown_images_for_project(p["id"])
                next_img = media_manager.get_next_project_image(p["id"], base_url, shown)
                if next_img:
                    img_url, _ = next_img
                    image_data.append({
                        "url": img_url,
                        "caption": f"{p['title']} — {p.get('type', '')} project in {p.get('location', '')}",
                    })
                    to_send.append(p)
                    to_send_ids.add(p["id"])
                    _add_shown_image(p["id"], img_url)

        # Second: explicitly named projects by user (up to max_images)
        #        For named requests, cycle to the next unshown image even if already shown.
        for p in explicitly_named_projects:
            if len(to_send) >= max_images:
                break
            if p["id"] in to_send_ids:
                continue
            shown = _get_shown_images_for_project(p["id"])
            next_img = media_manager.get_next_project_image(p["id"], base_url, shown)
            if next_img:
                img_url, _ = next_img
                image_data.append({
                    "url": img_url,
                    "caption": f"{p['title']} — {p.get('type', '')} project in {p.get('location', '')}",
                })
                to_send.append(p)
                to_send_ids.add(p["id"])
                _add_shown_image(p["id"], img_url)

        # Third: search for matching projects (fill remaining slots up to max_images)
        if len(to_send) < max_images and search_query:
            matched = media_manager.search_projects(search_query, limit=10, preferred_type=preferred_type)
            if not matched and preferred_type:
                matched = media_manager.get_projects_by_type(preferred_type, limit=10)

            for p in matched:
                if len(to_send) >= max_images:
                    break
                if p["id"] in named_project_ids or p["id"] in to_send_ids:
                    continue
                shown = _get_shown_images_for_project(p["id"])
                next_img = media_manager.get_next_project_image(p["id"], base_url, shown)
                if next_img:
                    img_url, _ = next_img
                    image_data.append({
                        "url": img_url,
                        "caption": f"{p['title']} — {p.get('type', '')} project in {p.get('location', '')}",
                    })
                    to_send.append(p)
                    to_send_ids.add(p["id"])
                    _add_shown_image(p["id"], img_url)

        # If nothing found, try broader search using context only (drop user text)
        if len(to_send) == 0:
            fallback_query = " ".join(filter(None, [
                context.get("detected_fixture_type", ""),
                context.get("detected_project_type", ""),
                context.get("detected_location", ""),
                context.get("detected_space_type", ""),
            ]))
            if fallback_query:
                matched = media_manager.search_projects(fallback_query, limit=10, preferred_type=preferred_type)
            if not matched and preferred_type:
                matched = media_manager.get_projects_by_type(preferred_type, limit=10)
            if not matched:
                matched = media_manager.get_portfolio()
            for p in matched:
                if len(to_send) >= max_images:
                    break
                if p["id"] in named_project_ids or p["id"] in to_send_ids:
                    continue
                shown = _get_shown_images_for_project(p["id"])
                next_img = media_manager.get_next_project_image(p["id"], base_url, shown)
                if next_img:
                    img_url, _ = next_img
                    image_data.append({
                        "url": img_url,
                        "caption": f"{p['title']} — {p.get('type', '')} project in {p.get('location', '')}",
                    })
                    to_send.append(p)
                    to_send_ids.add(p["id"])
                    _add_shown_image(p["id"], img_url)
    # ------------------------------------------------------------------

    # 6. Infer new stage
    new_stage = infer_stage(cleaned_response, state["stage"])
    if actions.get("action") == "escalate_human":
        new_stage = "human_handoff"

    # Update context counters and project tracking
    context["contact_count"] = context.get("contact_count", 0) + 1
    context["outbound_turn_count"] = context.get("outbound_turn_count", 0) + 1
    if not context.get("fep_window_start"):
        context["fep_window_start"] = now.isoformat()
    context["last_contact"] = now.isoformat()
    if mentioned:
        context["last_mentioned_projects"] = [p["id"] for p in mentioned]
    context["last_projects_shown"] = already_shown

    old_stage = state["stage"]
    if new_stage != old_stage:
        db.update_conversation(state["phone"], stage=new_stage, context=context)
        db.log_event(conversation_id, "stage_change", old_stage, new_stage, {"action": actions.get("action")})
    else:
        db.update_conversation(state["phone"], context=context)

    result: dict = {"response": cleaned_response, "action": actions.get("action", "llm_text")}
    if image_data:
        result = {"response": cleaned_response, "action": "send_images", "images": image_data}
    if documents:
        result["documents"] = documents
        # If no images, action becomes send_document; if images also present,
        # app.py sends documents first then images (documents accompany any action)
        if not image_data:
            result["action"] = "send_document"

    # Sync to Pipedrive on EVERY turn: creates lead on first contact, updates on all subsequent turns
    existing_profile = db.get_customer_profile(conversation_id) or {}
    trigger = actions.get("reason", "llm_escalation") if result.get("action") == "escalate_human" else ("first_contact" if is_first_contact else "conversation_update")
    sync_to_pipedrive(conversation_id, state["phone"], existing_profile, context, trigger)

    return result


def send_resting_touch() -> int:
    """Query candidates for resting touch. Actual sending is stubbed."""
    now_iso = _utcnow().isoformat()
    candidates = db.get_active_conversations()
    sent = 0
    for conv in candidates:
        if conv.get("stage") != "resting":
            continue
        dnd = conv.get("do_not_disturb_until")
        if dnd and dnd > now_iso:
            continue
        last_contact = (conv.get("context") or {}).get("last_contact")
        if last_contact:
            try:
                last_dt = datetime.fromisoformat(last_contact)
                if _utcnow() - last_dt < timedelta(days=30):
                    continue
            except Exception:
                pass
        db.log_event(
            conv["id"],
            "resting_touch",
            "resting",
            "resting",
            {"note": "stub: media sending not implemented in core-only mode"},
        )
        sent += 1
    return sent


def send_window_closing_nudge() -> int:
    """Find conversations at ~70h FEP window, send email capture if warm/nurture."""
    now = _utcnow()
    sent = 0
    try:
        candidates = db.get_active_conversations()
        for conv in candidates:
            ctx = conv.get("context") or {}
            fep_start = ctx.get("fep_window_start")
            if not fep_start:
                continue
            try:
                fep_dt = datetime.fromisoformat(fep_start)
                hours_elapsed = (now - fep_dt).total_seconds() / 3600
            except Exception:
                continue
            # Only trigger between 70 and 72 hours
            if not (70 <= hours_elapsed < 72):
                continue
            if ctx.get("window_nudge_sent"):
                continue
            if ctx.get("lead_temperature") not in ("warm", "nurture"):
                continue
            if conv.get("stage") in ("human_handoff", "site_visit_scheduled", "resting", "cold_nurture", "closed_won", "closed_lost", "out_of_scope"):
                continue
            if conv.get("opt_out"):
                continue
            # Check email not captured
            profile = db.get_customer_profile(conv["id"]) or {}
            if profile.get("email"):
                continue

            phone = conv["phone"]
            text = (
                "Quick one before you go — what's the best email for us to "
                "share our latest designs and offers with you?"
            )
            try:
                whatsapp_api.send_text_message(phone, text)
                db.add_message(conv["id"], "outbound", text, content_type="text")
                ctx["window_nudge_sent"] = True
                db.update_conversation(phone, context=ctx)
                db.log_event(
                    conv["id"],
                    "window_closing_nudge_sent",
                    "",
                    "",
                    {"lead_temperature": ctx.get("lead_temperature"), "hours_elapsed": round(hours_elapsed, 2)},
                )
                logger.info("Window closing nudge sent to %s (%.1fh elapsed)", phone, hours_elapsed)
                sent += 1
            except Exception as exc:
                logger.error("Failed to send window nudge to %s: %s", phone, exc)
    except Exception as exc:
        logger.error("Window closing nudge job failed: %s", exc)
    return sent


def send_email_capture_push() -> int:
    """Send the curated email capture message to leads at ~24-36h FEP.

    Reads message text from email.txt in cwd. Only sends once per lead.
    """
    now = _utcnow()
    sent = 0
    try:
        with open("email.txt", "r", encoding="utf-8") as f:
            push_text = f.read().strip()
    except Exception:
        logger.error("email.txt not found — cannot send email capture push")
        return 0

    try:
        candidates = db.get_active_conversations()
        for conv in candidates:
            ctx = conv.get("context") or {}
            fep_start = ctx.get("fep_window_start")
            if not fep_start:
                continue
            try:
                fep_dt = datetime.fromisoformat(fep_start)
                hours_elapsed = (now - fep_dt).total_seconds() / 3600
            except Exception:
                continue
            # Trigger between 24 and 36 hours
            if not (24 <= hours_elapsed < 36):
                continue
            if ctx.get("email_push_sent"):
                continue
            if conv.get("stage") in ("human_handoff", "site_visit_scheduled", "resting", "cold_nurture", "closed_won", "closed_lost", "out_of_scope"):
                continue
            if conv.get("opt_out"):
                continue
            profile = db.get_customer_profile(conv["id"]) or {}
            if profile.get("email"):
                continue

            phone = conv["phone"]
            try:
                whatsapp_api.send_text_message(phone, push_text)
                db.add_message(conv["id"], "outbound", push_text, content_type="text")
                ctx["email_push_sent"] = True
                db.update_conversation(phone, context=ctx)
                db.log_event(
                    conv["id"],
                    "email_capture_push_sent",
                    "",
                    "",
                    {"hours_elapsed": round(hours_elapsed, 2)},
                )
                logger.info("Email capture push sent to %s (%.1fh elapsed)", phone, hours_elapsed)
                sent += 1
            except Exception as exc:
                logger.error("Failed to send email push to %s: %s", phone, exc)
    except Exception as exc:
        logger.error("Email capture push job failed: %s", exc)
    return sent


def transition_cold_nurture() -> int:
    """Move conversations past 72h FEP + no recent reply to cold_nurture."""
    now = _utcnow()
    transitioned = 0
    try:
        candidates = db.get_active_conversations()
        for conv in candidates:
            ctx = conv.get("context") or {}
            fep_start = ctx.get("fep_window_start")
            if not fep_start:
                continue
            try:
                fep_dt = datetime.fromisoformat(fep_start)
                hours_elapsed = (now - fep_dt).total_seconds() / 3600
            except Exception:
                continue
            # Only conversations past 72h
            if hours_elapsed < 72:
                continue
            if conv.get("stage") in ("cold_nurture", "human_handoff", "site_visit_scheduled", "resting", "closed_won", "closed_lost", "out_of_scope"):
                continue
            # Check last inbound message > 24h old
            recent = db.get_recent_messages(conv["id"], limit=5)
            last_inbound = None
            for msg in recent:
                if msg["direction"] == "inbound":
                    last_inbound = msg["timestamp"]
                    break
            if last_inbound:
                try:
                    if isinstance(last_inbound, str):
                        last_dt = datetime.fromisoformat(last_inbound)
                    else:
                        last_dt = last_inbound
                    if last_dt.tzinfo is None:
                        last_dt = last_dt.replace(tzinfo=timezone.utc)
                    if now - last_dt < timedelta(hours=24):
                        continue
                except Exception:
                    pass

            old_stage = conv["stage"]
            new_stage = "cold_nurture"
            db.update_conversation(conv["phone"], stage=new_stage, context=ctx)
            db.log_event(
                conv["id"],
                "stage_change",
                old_stage,
                new_stage,
                {"reason": "fep_window_expired", "hours_elapsed": round(hours_elapsed, 2)},
            )
            logger.info(
                "Transitioned %s to cold_nurture (%.1fh since FEP start)",
                conv["phone"], hours_elapsed
            )
            transitioned += 1
    except Exception as exc:
        logger.error("Cold nurture transition job failed: %s", exc)
    return transitioned


def sync_to_pipedrive(conversation_id: int, phone: str, profile: dict, context: dict, trigger: str) -> None:
    """Create or update a Pipedrive deal when a lead is escalated to human."""
    # Ensure stage is available for label computation (stage lives on the conversation record, not context)
    conv = db.get_or_create_conversation(phone)
    context = dict(context)
    context["stage"] = conv["stage"]
    lead = pipedrive_client.sync_deal(conversation_id, phone, profile, context, trigger)
    if lead and lead.get("id"):
        # Store lead ID in context so future syncs update the same lead instead of creating duplicates
        context["pipedrive_lead_id"] = lead["id"]
        # Store actual Pipedrive label for dashboard display
        label_ids = lead.get("label_ids", [])
        from core.pipedrive_client import LEAD_LABEL_HOT, LEAD_LABEL_WARM, LEAD_LABEL_COLD
        if LEAD_LABEL_HOT in label_ids:
            context["pipedrive_label"] = "Hot"
        elif LEAD_LABEL_WARM in label_ids:
            context["pipedrive_label"] = "Warm"
        elif LEAD_LABEL_COLD in label_ids:
            context["pipedrive_label"] = "Cold"
        db.update_conversation(phone, context=context)
