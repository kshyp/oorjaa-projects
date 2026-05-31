"""Lightweight semantic search for the Oorjaa portfolio using TF-IDF.

No external embedding API needed. Pre-computes TF-IDF vectors for all 94 projects
and does cosine-similarity search in-memory. Combined with keyword scoring and
customer-preference boosting for a hybrid ranking.
"""

import logging

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from core import media_manager

logger = logging.getLogger(__name__)

# Cache
_VECTORIZER: TfidfVectorizer | None = None
_PROJECT_MATRIX: np.ndarray | None = None
_PROJECT_IDS: list[str] | None = None
_PROJECT_LIST: list[dict] | None = None


def _build_corpus_text(project: dict) -> str:
    """Build a single text blob from all project fields for TF-IDF."""
    parts = [
        project.get("title", ""),
        project.get("type", ""),
        project.get("space", ""),
        project.get("style", ""),
        project.get("description", ""),
        " ".join(project.get("materials", [])),
        " ".join(project.get("tags", [])),
        project.get("location", ""),
    ]
    return " ".join(p for p in parts if p)


def _ensure_index() -> tuple[TfidfVectorizer, np.ndarray, list[str], list[dict]]:
    """Lazy-load and cache the TF-IDF index."""
    global _VECTORIZER, _PROJECT_MATRIX, _PROJECT_IDS, _PROJECT_LIST

    if _VECTORIZER is not None:
        return _VECTORIZER, _PROJECT_MATRIX, _PROJECT_IDS, _PROJECT_LIST

    projects = media_manager.get_portfolio()
    corpus = [_build_corpus_text(p) for p in projects]
    ids = [p["id"] for p in projects]

    vectorizer = TfidfVectorizer(
        lowercase=True,
        stop_words="english",
        ngram_range=(1, 2),
        max_features=2000,
    )
    matrix = vectorizer.fit_transform(corpus)

    _VECTORIZER = vectorizer
    _PROJECT_MATRIX = matrix
    _PROJECT_IDS = ids
    _PROJECT_LIST = projects

    logger.info("Built TF-IDF index for %s projects", len(projects))
    return vectorizer, matrix, ids, projects


def semantic_search(query: str, top_k: int = 10) -> list[tuple[str, float]]:
    """Find projects most semantically similar to the query text.

    Returns list of (project_id, similarity_score) sorted by score descending.
    """
    vectorizer, matrix, ids, _ = _ensure_index()
    query_vec = vectorizer.transform([query])
    similarities = cosine_similarity(query_vec, matrix).flatten()

    # Get top-k indices
    top_indices = np.argsort(similarities)[::-1][:top_k]
    results = []
    for idx in top_indices:
        score = float(similarities[idx])
        if score > 0:
            results.append((ids[idx], score))
    return results


def hybrid_search(
    query: str,
    limit: int = 10,
    preferred_type: str | None = None,
    customer_profile: dict | None = None,
) -> list[dict]:
    """Hybrid search: keyword scoring + semantic similarity + preference boosting.

    Returns a ranked list of project dicts with a '_search_score' field.
    """
    # 1. Keyword-based scores (existing logic)
    keyword_results = media_manager.search_projects(query, limit=50, preferred_type=preferred_type)
    keyword_scores = {p["id"]: 15 + idx for idx, p in enumerate(keyword_results)}  # base score desc

    # 2. Semantic scores
    semantic_results = semantic_search(query, top_k=50)
    semantic_scores = {}
    for pid, sim in semantic_results:
        # Normalize similarity to 0-20 scale
        semantic_scores[pid] = sim * 20

    # 3. Preference boosts
    profile = customer_profile or {}
    preference_boosts = {}
    style_prefs = [s.lower() for s in profile.get("style_preferences", [])]
    material_prefs = [m.lower() for m in profile.get("material_preferences", [])]
    style_avoids = [s.lower() for s in profile.get("style_avoids", [])]
    material_avoids = [m.lower() for m in profile.get("material_avoids", [])]
    projects_liked = profile.get("projects_liked", [])

    _, _, _, all_projects = _ensure_index()
    for p in all_projects:
        pid = p["id"]
        boost = 0

        # Style preference boost
        p_style = p.get("style", "").lower()
        p_tags = [t.lower() for t in p.get("tags", [])]
        p_materials = [m.lower() for m in p.get("materials", [])]

        for sp in style_prefs:
            if sp in p_style or any(sp in t for t in p_tags):
                boost += 8
        for sa in style_avoids:
            if sa in p_style or any(sa in t for t in p_tags):
                boost -= 5

        # Material preference boost
        for mp in material_prefs:
            if mp in p_materials or any(mp in t for t in p_tags):
                boost += 6
        for ma in material_avoids:
            if ma in p_materials or any(ma in t for t in p_tags):
                boost -= 4

        # Liked projects boost (tags overlap)
        if pid in projects_liked:
            boost += 10

        if boost != 0:
            preference_boosts[pid] = boost

    # 4. Combine scores
    all_pids = set(keyword_scores) | set(semantic_scores) | set(preference_boosts)
    combined = []
    for pid in all_pids:
        p = media_manager.get_project_by_id(pid)
        if not p:
            continue

        # STRICT TYPE FILTER: if preferred_type is known, penalize non-matching types heavily
        if preferred_type and p.get("type", "").lower() != preferred_type.lower():
            # Skip entirely unless it has very high semantic similarity (>0.5)
            sem_score = semantic_scores.get(pid, 0)
            if sem_score < 10:
                continue
            # Otherwise apply a heavy penalty
            keyword_scores[pid] = keyword_scores.get(pid, 0) - 20

        score = (
            keyword_scores.get(pid, 0)
            + semantic_scores.get(pid, 0)
            + preference_boosts.get(pid, 0)
        )
        if score > 0:
            p_copy = dict(p)
            p_copy["_search_score"] = round(score, 2)
            combined.append(p_copy)

    combined.sort(key=lambda x: -x["_search_score"])
    return combined[:limit]
