"""Local media and project portfolio manager for Oorjaa Projects concierge."""

import json
import logging
import os
import re

logger = logging.getLogger(__name__)

PROJECTS_PATH = "static/oorjaa/projects.json"
CATALOGS_PATH = "static/oorjaa/catalogs.json"
MEDIA_DIR = "static/oorjaa"

_PROJECTS = None
_PROJECTS_BY_ID = None
_PROJECTS_BY_TYPE = None
_PROJECTS_BY_SPACE = None
_PROJECTS_BY_STYLE = None
_PROJECTS_BY_FIXTURE_TYPE = None

_CATALOGS = None
_CATALOGS_BY_ID = None
_CATALOGS_BY_TAG = None

# Known fixture type phrases for extraction from titles (more specific first)
_FIXTURE_TYPES = [
    "wall installation", "wall lamp",
    "hanging pendants", "hanging pendant",
    "floor installation", "floor lamp",
    "ceiling installation", "high ceiling",
]


def _extract_fixture_type(title: str) -> str | None:
    """Extract fixture type from project title, e.g. 'Wall Lamp', 'Hanging Pendants'."""
    lowered = title.lower()
    for pat in _FIXTURE_TYPES:
        if pat in lowered:
            return pat.title()
    return None


def _load_projects():
    global _PROJECTS, _PROJECTS_BY_ID, _PROJECTS_BY_TYPE, _PROJECTS_BY_SPACE, _PROJECTS_BY_STYLE, _PROJECTS_BY_FIXTURE_TYPE
    if _PROJECTS is not None:
        return _PROJECTS
    with open(PROJECTS_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    _PROJECTS = data.get("projects", [])
    _PROJECTS_BY_ID = {p["id"]: p for p in _PROJECTS}
    _PROJECTS_BY_TYPE = {}
    _PROJECTS_BY_SPACE = {}
    _PROJECTS_BY_STYLE = {}
    _PROJECTS_BY_FIXTURE_TYPE = {}
    for p in _PROJECTS:
        t = p.get("type", "Unknown")
        _PROJECTS_BY_TYPE.setdefault(t, []).append(p)
        s = p.get("space", "Unknown")
        _PROJECTS_BY_SPACE.setdefault(s, []).append(p)
        # Backward-compat: derive single style from styles list
        styles = p.get("styles", [])
        st = p.get("style", "")
        if not st and styles:
            st = styles[0]
        if not st:
            st = "Unknown"
        p["style"] = st  # ensure present for downstream code
        _PROJECTS_BY_STYLE.setdefault(st, []).append(p)
        # Extract fixture type from title
        ft = _extract_fixture_type(p.get("title", ""))
        if ft:
            p["fixture_type"] = ft
            _PROJECTS_BY_FIXTURE_TYPE.setdefault(ft, []).append(p)
    logger.info("Loaded %s projects from portfolio (%s fixture types)", len(_PROJECTS), len(_PROJECTS_BY_FIXTURE_TYPE))
    return _PROJECTS


def get_portfolio():
    return _load_projects()


# Common stop words that shouldn't count as meaningful search terms
_SEARCH_STOP_WORDS = {
    "the", "and", "for", "are", "but", "not", "you", "all", "can",
    "had", "her", "was", "one", "our", "out", "day", "get", "has",
    "him", "his", "how", "its", "may", "new", "now", "old", "see",
    "two", "who", "boy", "did", "she", "use", "her", "way", "many",
    "oil", "sit", "set", "run", "eat", "far", "sea", "eye", "ago",
    "off", "too", "any", "say", "man", "try", "ask", "end", "why",
    "let", "put", "say", "she", "try", "way", "own", "say", "too",
    "old", "tell", "very", "when", "come", "here", "just", "like",
    "long", "make", "over", "such", "take", "than", "them", "well",
    "were", "will", "with", "about", "after", "back", "other", "many",
    "then", "them", "these", "so", "some", "time", "very", "what",
    "know", "take", "people", "into", "year", "your", "good", "want",
    "because", "could", "would", "should", "have", "been", "from",
    "they", "know", "want", "been", "good", "much", "some", "time",
    "very", "when", "come", "here", "just", "like", "long", "make",
    "over", "such", "take", "than", "them", "well", "were", "will",
    "with", "more", "look", "also", "its", "only", "than", "its",
    "more", "have", "from", "they", "know", "will", "would", "there",
    "their", "what", "said", "each", "which", "she", "do", "how",
    "if", "up", "out", "many", "then", "them", "these", "so", "some",
    "her", "would", "make", "like", "into", "him", "has", "two",
    "way", "no", "could", "my", "than", "first", "water", "been",
    "call", "who", "its", "now", "find", "long", "down", "day",
    "did", "get", "made", "may", "part", "over", "say", "she",
    "try", "way", "own", "say", "too", "old", "tell", "very",
    "when", "come", "here", "just", "like", "long", "make", "over",
    "such", "take", "than", "them", "well", "were", "will", "with",
    "about", "after", "back", "other", "many", "then", "them",
    "these", "so", "some", "time", "very", "what", "know", "take",
    "people", "into", "year", "your", "good", "want", "because",
    "could", "would", "should", "have", "been", "from", "they",
    "your", "you",
    "hi", "hello", "hey", "want", "wanted", "know", "more", "about",
}


# Spatial synonym map: fixture placement / location terms
_SPATIAL_SYNONYMS = {
    "wall": ["wall-lamp", "wall-sconce", "wall-installation"],
    "floor": ["floor-lamp", "floor-light"],
    "ceiling": ["ceiling-installation", "flush-mount", "hanging-pendant"],
    "hanging": ["hanging-pendant", "pendant", "chandelier"],
    "table": ["table-lamp", "desk-lamp"],
    "deck": ["terrace", "verandah", "outdoor", "patio", "balcony"],
    "pool": ["outdoor", "terrace", "courtyard", "patio", "poolside", "verandah"],
    "poolside": ["outdoor", "terrace", "courtyard", "patio", "pool"],
    "patio": ["outdoor", "terrace", "courtyard", "verandah", "deck"],
    "pergola": ["outdoor", "terrace", "garden", "courtyard"],
    "alfresco": ["outdoor", "terrace", "courtyard", "patio"],
    "verandah": ["outdoor", "terrace", "courtyard", "patio", "deck"],
    "garden": ["outdoor", "terrace", "courtyard", "patio", "landscape"],
    "courtyard": ["outdoor", "terrace", "verandah", "garden", "patio"],
    "terrace": ["outdoor", "balcony", "courtyard", "verandah", "patio", "deck"],
    "balcony": ["terrace", "outdoor", "verandah"],
}

# Lighting fixture synonyms: map generic terms to specific fixture types
_LIGHTING_SYNONYMS = {
    "light": ["lamp", "sconce", "fixture", "installation", "pendant", "chandelier"],
    "lights": ["lamp", "sconce", "fixture", "installation", "pendant", "chandelier"],
}


def search_projects(query: str, limit: int = 5, preferred_type: str | None = None) -> list[dict]:
    """Search projects by title, type, space, style, materials, tags, description.

    If preferred_type is provided (e.g. 'Residential'), projects of that type are
    boosted so they appear first even if the query is vague.
    """
    portfolio = _load_projects()
    query_lower = query.lower().strip()

    # Empty or meaningless query → no results
    if not query_lower or query_lower in {"hi", "hello", "hey", "hi!", "hello!", "hey!"}:
        return []

    # Detect spatial and lighting terms in query
    query_words = [w.strip(".,;:!?-_'\"") for w in query_lower.split()]
    spatial_terms = set()
    lighting_terms = set()
    for word in query_words:
        if word in _SPATIAL_SYNONYMS:
            spatial_terms.add(word)
            spatial_terms.update(_SPATIAL_SYNONYMS[word])
        if word in _LIGHTING_SYNONYMS:
            lighting_terms.add(word)
            lighting_terms.update(_LIGHTING_SYNONYMS[word])

    # Expansion terms for generic synonym matching
    expansion_terms = list(spatial_terms | lighting_terms)

    # Is this a compound spatial+lighting query? (e.g., "wall light", "ceiling lamp")
    has_spatial = any(w in query_words for w in list(_SPATIAL_SYNONYMS.keys()))
    has_lighting = any(w in query_words for w in list(_LIGHTING_SYNONYMS.keys()))
    is_compound_query = has_spatial and has_lighting

    scores = []

    for p in portfolio:
        score = 0
        proj_type = p.get("type", "").lower()
        setting = p.get("setting", "").lower()
        spatial_tags = [t.lower() for t in p.get("spatial_tags", [])]
        tags = [t.lower() for t in p.get("tags", [])]
        title = p.get("title", "").lower()
        fields = [
            title,
            p.get("type", "").lower(),
            p.get("space", "").lower(),
            p.get("style", "").lower(),
            " ".join(p.get("materials", [])).lower(),
            " ".join(tags),
            p.get("description", "").lower(),
        ]
        text = " ".join(fields)

        # Boost preferred type
        if preferred_type and proj_type == preferred_type.lower():
            score += 15

        # Boost outdoor setting
        if any(w in query_lower for w in ("outdoor", "deck", "pool", "patio", "terrace", "courtyard", "garden", "verandah", "balcony", "pergola")):
            if setting in ("outdoor", "mixed"):
                score += 12
            for st in spatial_tags:
                if st in ("outdoor", "terrace", "courtyard", "garden", "verandah", "balcony", "patio", "deck", "poolside"):
                    score += 8

        # ── Compound spatial+lighting matching ──
        # When user says "wall light", projects with wall+lamp/sconce tags win
        if is_compound_query:
            project_has_spatial = False
            project_has_lighting = False
            for tag in tags:
                for sp in spatial_terms:
                    if sp in tag:
                        project_has_spatial = True
                for lt in lighting_terms:
                    if lt in tag:
                        project_has_lighting = True
            if project_has_spatial and project_has_lighting:
                score += 25  # Strong bonus for matching both concepts
            elif project_has_spatial:
                score += 10
            elif project_has_lighting:
                score += 5

        # Exact match in title
        if query_lower in title:
            score += 10
        # Match in type
        if query_lower in p.get("type", "").lower():
            score += 8
        # Match in space
        if query_lower in p.get("space", "").lower():
            score += 8
        # Match in style
        if query_lower in p.get("style", "").lower():
            score += 6
        # Match in materials
        for mat in p.get("materials", []):
            if query_lower in mat.lower():
                score += 5
        # Match in tags (full query)
        for tag in p.get("tags", []):
            if query_lower in tag.lower():
                score += 5
        # Synonym expansion in tags (reduced boost)
        for syn in expansion_terms:
            for tag in p.get("tags", []):
                if syn in tag.lower():
                    score += 2
        # Fixture type match (strong boost — user explicitly asked for a fixture type)
        fixture_type = p.get("fixture_type", "").lower()
        if fixture_type:
            if query_lower in fixture_type:
                score += 20
            for word in query_words:
                if word in fixture_type and word not in _SEARCH_STOP_WORDS:
                    score += 12
            # Synonym match against fixture type
            for syn in expansion_terms:
                if syn in fixture_type:
                    score += 8

        # Partial word match
        for word in query_words:
            if len(word) > 2 and word not in _SEARCH_STOP_WORDS and word in text:
                score += 2

        if score >= 2:
            scores.append((score, p))

    scores.sort(key=lambda x: -x[0])
    return [p for _, p in scores[:limit]]


def get_projects_by_type(project_type: str, limit: int = 5) -> list[dict]:
    """Get projects by exact project_type match."""
    portfolio = _load_projects()
    matches = [p for p in portfolio if p.get("type", "").lower() == project_type.lower()]
    return matches[:limit]


def get_projects_by_space(space: str, limit: int = 5) -> list[dict]:
    """Get projects by exact space match."""
    portfolio = _load_projects()
    matches = [p for p in portfolio if p.get("space", "").lower() == space.lower()]
    return matches[:limit]


def get_projects_by_fixture_type(fixture_type: str, limit: int = 5) -> list[dict]:
    """Get projects by fixture type (e.g. 'Wall Lamp', 'Hanging Pendants')."""
    _load_projects()
    matches = _PROJECTS_BY_FIXTURE_TYPE.get(fixture_type.title(), [])
    return matches[:limit]


def detect_fixture_type(text: str) -> str | None:
    """Detect lighting fixture type from user message, e.g. 'wall light' → 'Wall Lamp'."""
    lowered = text.lower()
    # Direct fixture type mentions
    if "wall" in lowered and ("lamp" in lowered or "light" in lowered or "sconce" in lowered or "fixture" in lowered):
        return "Wall Lamp"
    if "wall" in lowered and ("installation" in lowered or "mount" in lowered):
        return "Wall Installation"
    if "hanging" in lowered and ("pendant" in lowered or "light" in lowered or "lamp" in lowered):
        if "pendants" in lowered:
            return "Hanging Pendants"
        return "Hanging Pendant"
    if "pendant" in lowered and "chandelier" not in lowered:
        if "pendants" in lowered:
            return "Hanging Pendants"
        return "Hanging Pendant"
    if "chandelier" in lowered:
        return "Hanging Pendant"
    if "floor" in lowered and ("lamp" in lowered or "light" in lowered):
        return "Floor Lamp"
    if "floor" in lowered and ("installation" in lowered or "pillar" in lowered or "standing" in lowered):
        return "Floor Installation"
    if "ceiling" in lowered and ("installation" in lowered or "flush" in lowered or "mount" in lowered):
        return "Ceiling Installation"
    if "high ceiling" in lowered or "tall ceiling" in lowered or "double height" in lowered:
        return "High Ceiling"
    if "ceiling" in lowered and "light" in lowered:
        return "Ceiling Installation"
    return None


def get_projects_by_style(style: str, limit: int = 5) -> list[dict]:
    """Get projects by exact style match."""
    portfolio = _load_projects()
    matches = [p for p in portfolio if p.get("style", "").lower() == style.lower()]
    return matches[:limit]


def get_project_by_id(project_id: str) -> dict | None:
    """Get a single project by id."""
    _load_projects()
    return _PROJECTS_BY_ID.get(project_id)


def _load_catalogs():
    global _CATALOGS, _CATALOGS_BY_ID, _CATALOGS_BY_TAG
    if _CATALOGS is not None:
        return _CATALOGS
    try:
        with open(CATALOGS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        data = {"catalogs": []}
    _CATALOGS = data.get("catalogs", [])
    _CATALOGS_BY_ID = {c["id"]: c for c in _CATALOGS}
    _CATALOGS_BY_TAG = {}
    for c in _CATALOGS:
        for tag in c.get("tags", []):
            _CATALOGS_BY_TAG.setdefault(tag.lower(), []).append(c)
    logger.info("Loaded %s catalogs", len(_CATALOGS))
    return _CATALOGS


def get_catalogs():
    return _load_catalogs()


def search_catalogs(query: str, limit: int = 3) -> list[dict]:
    """Search catalogs by title or tags."""
    _load_catalogs()
    query_lower = query.lower()
    query_words = [w for w in query_lower.split() if len(w) > 2]
    # Common semantic mappings
    semantic_map = {
        "modern": ["contemporary", "current", "new", "minimal"],
        "refined": ["wabi sabi", "minimal", "paper"],
        "warm": ["cork", "raw", "organic"],
        "natural": ["organic", "green", "lantana", "raw"],
        "organic": ["green", "lantana", "raw", "wild"],
        "earthy": ["raw", "oxide", "concrete"],
        "industrial": ["oxide", "concrete", "raw"],
        "textile": ["fibre", "fables", "paper"],
        "woven": ["fibre", "fables"],
        "sustainable": ["green", "organic", "lantana", "cork"],
        "eco": ["green", "organic", "raw", "wild"],
        "green": ["organic", "sustainable", "natural", "lantana"],
        "japanese": ["wabi sabi", "paper", "shibori"],
        "minimal": ["wabi sabi", "paper", "oxide"],
        "minimalist": ["wabi sabi", "paper", "oxide"],
        "rustic": ["raw", "wild", "organic"],
        "craft": ["fibre", "fables", "paper", "handmade"],
        "handmade": ["paper", "fibre", "fables"],
        "luxury": ["wabi sabi", "oxide", "paper"],
        "elegant": ["wabi sabi", "paper", "oxide"],
    }
    # Spelling variants and plurals
    word_variants = {
        "catalogs": ["catalog", "catalogue"],
        "catalogues": ["catalog", "catalogue"],
        "catalog": ["catalogue"],
        "catalogue": ["catalog"],
        "collections": ["collection"],
    }
    # Expand query words with variants
    expanded_words = set(query_words)
    for word in query_words:
        if word in word_variants:
            expanded_words.update(word_variants[word])

    scores = []
    for c in _CATALOGS:
        score = 0
        title_lower = c.get("title", "").lower()
        tags_lower = [t.lower() for t in c.get("tags", [])]

        # Full query in title
        if query_lower in title_lower:
            score += 10

        # Word-to-word matching (both directions) with variants
        for word in expanded_words:
            # Query word in title
            if word in title_lower:
                score += 4
            # Title word in query
            for title_word in title_lower.split():
                if len(title_word) > 2 and title_word in word:
                    score += 3
            # Query word in tags
            for tag in tags_lower:
                if word in tag:
                    score += 5
                if tag in word:
                    score += 4

        # Semantic mappings
        for word in expanded_words:
            if word in semantic_map:
                for related in semantic_map[word]:
                    for tag in tags_lower:
                        if related in tag:
                            score += 3
                    if related in title_lower:
                        score += 2

        if score > 0:
            scores.append((score, c))
    scores.sort(key=lambda x: -x[0])
    return [c for _, c in scores[:limit]]


def get_catalog_by_id(catalog_id: str) -> dict | None:
    _load_catalogs()
    return _CATALOGS_BY_ID.get(catalog_id)


def get_catalog_image_url(catalog_id: str) -> str | None:
    """Return direct Google Drive thumbnail URL for a catalog PDF."""
    catalog = get_catalog_by_id(catalog_id)
    if not catalog:
        return None
    file_id = catalog.get("drive_file_id")
    if not file_id:
        return None
    return f"https://lh3.googleusercontent.com/d/{file_id}"


def get_catalog_pdf_url(catalog_id: str, base_url: str) -> str | None:
    """Return proxied PDF URL for a catalog (hides API key)."""
    catalog = get_catalog_by_id(catalog_id)
    if not catalog:
        return None
    file_id = catalog.get("drive_file_id")
    if not file_id:
        return None
    return f"{base_url}/media/pdf/{file_id}"


def find_matching_catalog(profile: dict, limit: int = 1) -> list[dict]:
    """Find catalogs that best match customer's style and material preferences.

    Scores each catalog by overlap with profile['style_preferences'] and
    profile['material_preferences']. Returns top matches.
    """
    _load_catalogs()
    user_styles = set(s.lower().strip() for s in profile.get("style_preferences", []) if s and str(s).strip())
    user_materials = set(m.lower().strip() for m in profile.get("material_preferences", []) if m and str(m).strip())

    if not user_styles and not user_materials:
        return []

    scored = []
    for c in _CATALOGS:
        score = 0
        cat_styles = set(s.lower().strip() for s in c.get("styles", []))
        cat_materials = set(m.lower().strip() for m in c.get("materials", []))

        # Style overlap
        for us in user_styles:
            for cs in cat_styles:
                if us in cs or cs in us:
                    score += 3
        # Material overlap
        for um in user_materials:
            for cm in cat_materials:
                if um in cm or cm in um:
                    score += 2
        # Tag overlap (broader match)
        cat_tags = set(t.lower().strip() for t in c.get("tags", []))
        for us in user_styles:
            for ct in cat_tags:
                if us in ct or ct in us:
                    score += 1
        for um in user_materials:
            for ct in cat_tags:
                if um in ct or ct in um:
                    score += 1

        if score > 0:
            scored.append((score, c))

    scored.sort(key=lambda x: -x[0])
    return [c for _, c in scored[:limit]]


def get_project_image_url(project_id: str, base_url: str = "") -> str | None:
    """Return public URL for a project image.

    Shopify CDN URLs are returned as-is. Local /media/ paths get base_url
    prepended so WhatsApp Cloud API can fetch them publicly.
    """
    project = get_project_by_id(project_id)
    if not project:
        return None
    image_url = project.get("image_url")
    if not image_url:
        return None
    if image_url.startswith("/media/") and base_url:
        return f"{base_url}{image_url}"
    return image_url


def get_local_image_url(project_id: str, base_url: str) -> str | None:
    """Backwards-compatible alias for get_project_image_url."""
    return get_project_image_url(project_id, base_url)


def get_all_project_images(project_id: str, base_url: str = "") -> list[str]:
    """Return all public image URLs for a project."""
    project = get_project_by_id(project_id)
    if not project:
        return []
    images = project.get("images") or []
    if not images:
        primary = project.get("image_url")
        if primary:
            images = [primary]
    result = []
    for url in images:
        if url.startswith("/media/") and base_url:
            result.append(f"{base_url}{url}")
        else:
            result.append(url)
    return result


def get_next_project_image(project_id: str, base_url: str, shown_images: list[str]) -> tuple[str, int] | None:
    """Return the next unshown image URL and its index for a project.

    shown_images: list of image URLs already displayed to the user.
    Returns (url, index) or None if all images have been shown.
    """
    all_images = get_all_project_images(project_id, base_url)
    if not all_images:
        return None
    for idx, url in enumerate(all_images):
        if url not in shown_images:
            return url, idx
    return None


def detect_project_type(query: str) -> str | None:
    """Detect project type interest from user query."""
    query_lower = query.lower()
    type_keywords = {
        "residential": "Residential",
        "home": "Residential",
        "house": "Residential",
        "residence": "Residential",
        "residency": "Residential",
        "apartment": "Residential",
        "flat": "Residential",
        "villa": "Residential",
        "renovation": "Residential",
        "my space": "Residential",
        "living room": "Residential",
        "bedroom": "Residential",
        "dining room": "Residential",
        "staircase": "Residential",
        "passage": "Residential",
        "balcony": "Residential",
        "terrace": "Residential",
        "courtyard": "Residential",
        "study": "Residential",
        "pooja": "Residential",
        "bathroom": "Residential",
        "walk-in": "Residential",
        "commercial": "Commercial",
        "office": "Commercial",
        "workspace": "Commercial",
        "corporate": "Commercial",
        "coworking": "Commercial",
        "airport": "Commercial",
        "terminal": "Commercial",
        "atrium": "Commercial",
        "clinic": "Commercial",
        "wellness": "Commercial",
        "event": "Commercial",
        "theatre": "Commercial",
        "auditorium": "Commercial",
        "reception": "Commercial",
        "conference": "Commercial",
        "meeting": "Commercial",
        "foyer": "Commercial",
        "entry": "Commercial",
        "retail": "Retail",
        "store": "Retail",
        "shop": "Retail",
        "mall": "Retail",
        "showroom": "Retail",
        "hospitality": "Hospitality",
        "hotel": "Hospitality",
        "restaurant": "Hospitality",
        "cafe": "Hospitality",
        "spa": "Hospitality",
        "resort": "Hospitality",
        "banquet": "Hospitality",
        "bar": "Hospitality",
        "lounge": "Hospitality",
        "landscape": "Landscape",
        "outdoor": "Landscape",
        "garden": "Landscape",
        "deck": "Landscape",
        "pool": "Landscape",
        "poolside": "Landscape",
        "patio": "Landscape",
        "pergola": "Landscape",
    }
    for kw, ptype in type_keywords.items():
        if kw in query_lower:
            return ptype
    return None


def detect_space_type(query: str) -> str | None:
    """Detect space type interest from user query."""
    query_lower = query.lower()
    space_keywords = {
        "living room": "Living Room",
        "living": "Living Room",
        "dining room": "Dining Room",
        "dining": "Dining Room",
        "bedroom": "Bedroom",
        "kitchen": "Kitchen",
        "lobby": "Lobby",
        "reception": "Reception",
        "foyer": "Foyer",
        "airport": "Airport",
        "terminal": "Terminal",
        "atrium": "Atrium",
        "corridor": "Corridor",
        "passage": "Passage",
        "staircase": "Staircase",
        "restaurant": "Restaurant",
        "bar": "Bar",
        "lounge": "Lounge",
        "banquet": "Banquet Hall",
        "office": "Office",
        "conference": "Conference Room",
        "meeting": "Meeting Room",
        "retail floor": "Retail Floor",
        "store": "Retail Floor",
        "showroom": "Showroom",
        "mall": "Mall",
        "spa": "Spa",
        "clinic": "Clinic",
        "wellness": "Wellness",
        "outdoor": "Outdoor",
        "garden": "Outdoor",
        "pavilion": "Outdoor",
        "terrace": "Terrace",
        "balcony": "Balcony",
        "courtyard": "Courtyard",
        "deck": "Outdoor",
        "pool": "Outdoor",
        "poolside": "Outdoor",
        "patio": "Outdoor",
        "pergola": "Outdoor",
    }
    for kw, space in space_keywords.items():
        if kw in query_lower:
            return space
    return None


def detect_outdoor_keywords(query: str) -> list[str]:
    """Detect outdoor-related keywords from user query."""
    query_lower = query.lower()
    outdoor_keywords = [
        "outdoor", "garden", "pavilion", "terrace", "balcony", "courtyard",
        "deck", "pool", "poolside", "patio", "pergola", "verandah", "alfresco"
    ]
    return [kw for kw in outdoor_keywords if kw in query_lower]


# Style keywords for preference detection
_STYLE_KEYWORDS = {
    "industrial": "industrial",
    "minimal": "minimal",
    "minimalist": "minimal",
    "organic": "organic",
    "warm": "warm",
    "dramatic": "dramatic",
    "sculptural": "sculptural",
    "contemporary": "contemporary",
    "modern": "contemporary",
    "wabi sabi": "wabi sabi",
    "wabi-sabi": "wabi sabi",
    "rustic": "rustic",
    "earthy": "earthy",
    "elegant": "elegant",
    "luxury": "luxury",
    "luxurious": "luxury",
    "bold": "bold",
    "subtle": "subtle",
    "ethereal": "ethereal",
    "delicate": "delicate",
    "raw": "raw",
    "textured": "textured",
    "freeform": "freeform",
    "asymmetrical": "asymmetrical",
}

# Material keywords for preference detection
_MATERIAL_KEYWORDS = {
    "paper": "paper",
    "handmade paper": "paper",
    "lokta paper": "paper",
    "shibori paper": "paper",
    "metal": "metal",
    "brass": "metal",
    "steel": "metal",
    "copper": "metal",
    "cork": "cork",
    "fibre": "fibre",
    "fiber": "fibre",
    "natural fibre": "fibre",
    "natural": "natural",
    "banana bark": "banana bark",
    "bark": "banana bark",
    "wood": "wood",
    "concrete": "concrete",
    "ceramic": "ceramic",
    "glass": "glass",
    "stone": "stone",
    "marble": "stone",
    "granite": "stone",
    "terrazzo": "terrazzo",
    "rattan": "rattan",
    "vine": "vine",
    "textile": "textile",
    "fabric": "textile",
}


def detect_style_preferences(query: str) -> list[str]:
    """Detect style preferences from user query."""
    query_lower = query.lower()
    found = set()
    for kw, style in _STYLE_KEYWORDS.items():
        if kw in query_lower:
            found.add(style)
    return sorted(found)


def detect_material_preferences(query: str) -> list[str]:
    """Detect material preferences from user query."""
    query_lower = query.lower()
    found = set()
    # Check multi-word first
    for kw, mat in _MATERIAL_KEYWORDS.items():
        if " " in kw and kw in query_lower:
            found.add(mat)
    # Then single word
    for kw, mat in _MATERIAL_KEYWORDS.items():
        if " " not in kw and kw in query_lower:
            found.add(mat)
    return sorted(found)


# Common Indian and international cities for location detection
_CITY_KEYWORDS = {
    "bangalore": "Bangalore",
    "bengaluru": "Bangalore",
    "blr": "Bangalore",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "gurgaon": "Gurgaon",
    "gurugram": "Gurgaon",
    "noida": "Noida",
    "hyderabad": "Hyderabad",
    "chennai": "Chennai",
    "madras": "Chennai",
    "pune": "Pune",
    "kolkata": "Kolkata",
    "calcutta": "Kolkata",
    "jaipur": "Jaipur",
    "goa": "Goa",
    "cochin": "Kochi",
    "kochi": "Kochi",
    "ahmedabad": "Ahmedabad",
    "chandigarh": "Chandigarh",
    "indore": "Indore",
    "lucknow": "Lucknow",
    "coimbatore": "Coimbatore",
    "bhubaneswar": "Bhubaneswar",
    "nagpur": "Nagpur",
    "surat": "Surat",
    "vizag": "Visakhapatnam",
    "visakhapatnam": "Visakhapatnam",
    "trivandrum": "Thiruvananthapuram",
    "kerala": "Kerala",
    "tamil nadu": "Tamil Nadu",
    "karnataka": "Karnataka",
    "maharashtra": "Maharashtra",
    "telangana": "Telangana",
    "andhra pradesh": "Andhra Pradesh",
    "gujarat": "Gujarat",
    "rajasthan": "Rajasthan",
    "punjab": "Punjab",
    "haryana": "Haryana",
    "west bengal": "West Bengal",
    "ooty": "Ooty",
    "coonoor": "Coonoor",
    "pondicherry": "Pondicherry",
    "pondy": "Pondicherry",
    "udaipur": "Udaipur",
    "jodhpur": "Jodhpur",
    "mysore": "Mysore",
    "mysuru": "Mysore",
}


def detect_location(query: str) -> str | None:
    """Detect city/region from user query."""
    query_lower = query.lower()
    for kw, city in _CITY_KEYWORDS.items():
        if kw in query_lower:
            return city
    return None


# When a specific space has few exact matches, suggest related spaces that share key characteristics
# Mapped to actual space names present in the portfolio
RELATED_SPACES = {
    "Airport": ["Lobby", "Hotel", "Lounge"],
    "Lobby": ["Airport", "Hotel", "Lounge"],
    "Hotel": ["Restaurant", "Spa", "Lounge", "Lobby"],
    "Spa": ["Hotel", "Restaurant", "Lounge"],
    "Lounge": ["Hotel", "Spa", "Restaurant", "Lobby"],
    "Restaurant": ["Hotel", "Spa", "Lounge"],
    "Residence": ["Villa", "Hotel", "Spa"],
    "Villa": ["Residence", "Hotel", "Spa"],
    "Office": ["Lobby", "Lounge"],
    "Retail Floor": ["Lobby", "Hotel", "Restaurant"],
}


def build_lightweight_catalog(context: dict | None = None) -> str:
    """Return a lightweight comma-separated list of project names.

    Used sparingly — only when the user explicitly asks for examples or
    when the conversation stage is portfolio_shown. Does NOT include
    descriptions, materials, or instructions to mention them.
    """
    portfolio = _load_projects()
    if not portfolio:
        return ""

    # If we know the user's type preference, show matching names first
    preferred_type = context.get("detected_project_type") if context else None
    names = []
    if preferred_type:
        for p in portfolio:
            if p.get("type", "").lower() == preferred_type.lower():
                names.append(p["title"])
        # Fill remaining with other projects
        for p in portfolio:
            if p["title"] not in names:
                names.append(p["title"])
    else:
        names = [p["title"] for p in portfolio]

    # Cap to ~30 names so the list isn't overwhelming
    names = names[:30]
    return f"\n## Available Projects\n{', '.join(names)}\n(Only mention a project if genuinely relevant. If you mention one by name, its image will be sent automatically.)"


# Backwards-compat alias
def build_project_context(conversation_stage: str, user_message: str, context: dict | None = None, customer_profile: dict | None = None) -> str:
    """Deprecated: returns lightweight catalog instead of bloated description block."""
    return build_lightweight_catalog(context)


def extract_project_mentions(text: str) -> list[dict]:
    """Scan AI response text for project mentions and return matched projects."""
    import re

    portfolio = _load_projects()
    text_lower = text.lower()

    # Defensive: never treat catalog names as project mentions
    catalog_names = {c.get("title", "").lower() for c in _load_catalogs()}

    occupied = []  # list of (start, end) tuples

    def is_occupied(start: int, end: int) -> bool:
        for os, oe in occupied:
            if not (end <= os or start >= oe):
                return True
        return False

    def occupy(start: int, end: int) -> None:
        occupied.append((start, end))

    def is_catalog_name(matched_text: str) -> bool:
        return matched_text.strip().lower() in catalog_names

    candidates = []

    # --- Pass 1: Exact full-title matches ---
    for p in portfolio:
        title = p.get("title", "").lower()
        if not title:
            continue
        # Single-word titles need word boundaries to avoid substring false matches
        if len(title.split()) == 1:
            for m in re.finditer(r"\b" + re.escape(title) + r"\b", text_lower):
                if not is_occupied(m.start(), m.end()) and not is_catalog_name(m.group(0)):
                    occupy(m.start(), m.end())
                    candidates.append((p, 100))
                    break
        else:
            for m in re.finditer(re.escape(title), text_lower):
                if not is_occupied(m.start(), m.end()) and not is_catalog_name(m.group(0)):
                    occupy(m.start(), m.end())
                    candidates.append((p, 100))
                    break

    # --- Pass 2: Short-name prefix matching ---
    import string
    for p in portfolio:
        # Strip trailing punctuation so "mee," becomes "mee" and matches LLM text.
        # Strip _ so "SMG _ final" becomes "SMG final" and matches LLM text.
        # Strip - so standalone hyphens are removed (e.g., "Mumbai - Residential").
        # Strip em-dash and en-dash so "Foo — Wall Lamp" becomes "Foo Wall Lamp".
        # Keep & since it's part of titles (e.g., "Nasi & Mee").
        words = [w.strip(".,;:!?-_–—") for w in p.get("title", "").lower().split()[:4]]
        # Filter out empty strings and standalone punctuation marks
        words = [w for w in words if w and not all(c in ".:;:!?-_&–—" for c in w)]
        if len(words) == 1:
            word = words[0]
            if len(word) >= 3:
                for m in re.finditer(r"\b" + re.escape(word) + r"\b", text_lower):
                    if not is_occupied(m.start(), m.end()) and not is_catalog_name(m.group(0)):
                        occupy(m.start(), m.end())
                        candidates.append((p, 11))
                        break
            continue
        # Multi-word titles: try prefixes from longest to shortest,
        # including single-word fallback for the first word (e.g. "Foo" from
        # "Foo — Wall Lamp").  This catches LLM text like "consider Koko or Foo"
        # where only the first word appears.
        _COMMON_FIRST_WORDS = {"the", "a", "an", "this", "that", "our", "my", "your"}
        for length in range(len(words), 0, -1):
            prefix_words = words[:length]
            if len(" ".join(prefix_words)) < 3:
                continue
            # Skip single-word fallback for very common first words to avoid
            # false positives like "The Hangover" also matching "The Kind".
            if length == 1 and prefix_words[0] in _COMMON_FIRST_WORDS:
                continue
            # Build a regex that matches words with optional punctuation between them
            # e.g. "cowrks[^a-z0-9]*rmz[^a-z0-9]*infinity" matches "Cowrks, RMZ Infinity"
            pattern = r"\b" + r"[^a-z0-9]*".join(re.escape(w) for w in prefix_words) + r"\b"
            for m in re.finditer(pattern, text_lower):
                if not is_occupied(m.start(), m.end()) and not is_catalog_name(m.group(0)):
                    occupy(m.start(), m.end())
                    candidates.append((p, 10 + length))
                    break
            else:
                continue
            break

    # Deduplicate by id, keeping highest-quality match
    best_by_id = {}
    for p, quality in candidates:
        pid = p["id"]
        if pid not in best_by_id or quality > best_by_id[pid][1]:
            best_by_id[pid] = (p, quality)

    return [p for p, _ in best_by_id.values()]


def _catalog_core_name(title: str) -> str:
    """Extract the core catalog name from a filename-style title.

    Strips suffixes like '-min', '(1)', 'Catalogue - Feb 2023', etc.
    Examples:
      'Wild Catalogue 2024-min' → 'wild'
      'Shades of Green by Oorjaa - Product catalog (1)' → 'shades of green'
      'Uncork Catalogue - Feb 2023' → 'uncork'
      'RAW-Catalogue' → 'raw'
      'Latest_Catalogue_-min (1)(1)' → 'latest'
    """
    lowered = title.lower().strip()
    # Remove common suffix patterns
    patterns = [
        r'\s*catalogue\s+.*$',
        r'\s*catalog\s+.*$',
        r'\s+catalogue\s*$',  # trailing " catalogue" with nothing after
        r'\s+catalog\s*$',      # trailing " catalog" with nothing after
        r'\s*by oorjaa.*$',
        r'\s*-?\s*product\s+.*$',
        r'\s+updated on.*$',
        r'[_\-]min.*$',
        r'[_\-]catalogue.*$',
        r'[_\-]catalog.*$',
        r'\s*\(\d+\).*',
        r'\s+[-–]\s+.*$',
    ]
    for pat in patterns:
        lowered = re.sub(pat, '', lowered)
    # Strip leading/trailing non-word chars (underscores, dashes, spaces)
    lowered = re.sub(r'^[\s_\-]+', '', lowered)
    lowered = re.sub(r'[\s_\-]+$', '', lowered)
    return lowered.strip()


def extract_catalog_mentions(text: str) -> list[dict]:
    """Scan text for catalog mentions and return matched catalogs."""
    import re

    _load_catalogs()
    text_lower = text.lower()

    occupied = []  # list of (start, end) tuples

    def is_occupied(start: int, end: int) -> bool:
        for os, oe in occupied:
            if not (end <= os or start >= oe):
                return True
        return False

    def occupy(start: int, end: int) -> None:
        occupied.append((start, end))

    candidates = []

    for c in _CATALOGS:
        title = c.get("title", "").lower()
        if not title:
            continue
        # Full title match
        for m in re.finditer(re.escape(title), text_lower):
            if not is_occupied(m.start(), m.end()):
                occupy(m.start(), m.end())
                candidates.append(c)
                break
        else:
            # Core name match (handles LLM dropping suffixes like '-min')
            core = _catalog_core_name(title)
            if core and core != title:
                # For short core names (1-2 words), require catalog-indicating context nearby
                # to avoid false positives like "handmade paper" matching Paper catalog
                core_words = core.split()
                if len(core_words) <= 2:
                    # Look for core name within 30 chars of "catalog", "catalogue", "collection", "pdf"
                    catalog_context = re.search(
                        r'(?:catalog(?:ue)?|collection|pdf|brochure).{0,30}\b' + re.escape(core) + r'\b|\b' + re.escape(core) + r'\b.{0,30}(?:catalog(?:ue)?|collection|pdf|brochure)',
                        text_lower
                    )
                    if catalog_context:
                        occupy(catalog_context.start(), catalog_context.end())
                        candidates.append(c)
                else:
                    for m in re.finditer(r'\b' + re.escape(core) + r'\b', text_lower):
                        if not is_occupied(m.start(), m.end()):
                            occupy(m.start(), m.end())
                            candidates.append(c)
                            break

    # Deduplicate by id
    seen = set()
    result = []
    for c in candidates:
        cid = c["id"]
        if cid not in seen:
            seen.add(cid)
            result.append(c)
    return result
