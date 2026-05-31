#!/usr/bin/env python3
"""
Auto-enrich project tags using Claude vision API.

Analyzes each project image and generates:
- materials: list of visible/suggested materials
- styles: aesthetic styles
- lighting_types: types of lighting fixtures
- mood: lighting mood/atmosphere
- colors: dominant colors
- catalogs: which Oorjaa collections this resembles
- description: one-sentence description

Usage:
    source venv/bin/activate
    python scripts/enrich_tags.py

Resumes automatically from checkpoint if interrupted.
"""

import base64
import json
import logging
import os
import re
import sys
import time
from pathlib import Path

import requests
from anthropic import Anthropic

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
PROJECTS_PATH = Path("static/oorjaa/projects.json")
CHECKPOINT_PATH = Path("scripts/.enrich_checkpoint.json")
MODEL = "claude-sonnet-4-6"
MAX_TOKENS = 500
TEMPERATURE = 0.3
DELAY_SECONDS = 2.5  # Rate limit buffer between API calls
MAX_RETRIES = 3
BATCH_SIZE = 94  # Process all at once, checkpoint saves progress

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Prompt template
# ---------------------------------------------------------------------------
PROMPT_TEMPLATE = """You are an expert lighting design curator analyzing an Oorjaa lighting installation.

Oorjaa (Bangalore) creates bespoke lighting from sustainable materials: banana bark, lokta paper, lantana weed, cork, concrete dust, water hyacinth, handmade paper, shibori-dyed fibre.

Their collections:
- Shades of Green — organic, sustainable, natural
- Fibre Fables — fibre, textile, woven
- Lantana — invasive weed transformed into craft
- Oxide — concrete, industrial, raw
- Paper — lokta, shibori, delicate
- RAW — raw, earthy, natural
- Uncork — cork, warm, textured
- Wabi Sabi — imperfect, japanese, minimal
- Wild — organic, freeform
- Latest — contemporary, current

Project details:
- Title: {title}
- Type: {type}
- Space: {space}
- Location: {location}

Analyze the image carefully. Respond with ONLY a JSON object in this exact format:
{{
  "materials": ["material1", "material2", "material3"],
  "styles": ["style1", "style2"],
  "lighting_types": ["type1", "type2"],
  "mood": ["mood1", "mood2"],
  "colors": ["color1", "color2"],
  "catalogs": ["catalog1"],
  "description": "One evocative sentence describing the piece, its material, and its light."
}}

Rules:
- Materials: pick 2-4 most likely from Oorjaa's known materials + conventional ones (metal, glass, wood, ceramic)
- Styles: pick 2-3 aesthetic descriptors (organic, industrial, minimal, sculptural, contemporary, rustic, etc.)
- Lighting types: classify the fixture type (pendant, chandelier, wall sconce, floor lamp, table lamp, ceiling flush, installation, cluster, track, etc.)
- Mood: how the light feels (warm, dramatic, ambient, intimate, serene, bold, etc.)
- Colors: dominant material/light colors (warm white, amber, natural beige, black, brass, etc.)
- Catalogs: which 1-3 Oorjaa collections this piece most resembles
- Be specific and accurate. Only include what you can infer from the image."""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def load_api_key() -> str:
    """Read ANTHROPIC_API_KEY from .env."""
    env_path = Path(".env")
    if not env_path.exists():
        logger.error(".env file not found")
        sys.exit(1)
    with env_path.open("r", encoding="utf-8") as f:
        for line in f:
            if line.startswith("ANTHROPIC_API_KEY="):
                return line.strip().split("=", 1)[1].strip().strip('"').strip("'")
    logger.error("ANTHROPIC_API_KEY not found in .env")
    sys.exit(1)


def load_projects() -> list[dict]:
    with PROJECTS_PATH.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("projects", [])


def save_projects(projects: list[dict]) -> None:
    with PROJECTS_PATH.open("r", encoding="utf-8") as f:
        data = json.load(f)
    data["projects"] = projects
    with PROJECTS_PATH.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    logger.info("Saved %s projects to %s", len(projects), PROJECTS_PATH)


def load_checkpoint() -> set[str]:
    if not CHECKPOINT_PATH.exists():
        return set()
    with CHECKPOINT_PATH.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return set(data.get("completed_ids", []))


def save_checkpoint(completed_ids: set[str]) -> None:
    CHECKPOINT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with CHECKPOINT_PATH.open("w", encoding="utf-8") as f:
        json.dump({"completed_ids": sorted(completed_ids)}, f, indent=2)


def download_image(drive_file_id: str) -> tuple[bytes, str] | None:
    """Download image from Google Drive direct link. Returns (bytes, media_type)."""
    url = f"https://lh3.googleusercontent.com/d/{drive_file_id}"
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.get(url, timeout=30)
            if resp.status_code == 200:
                ct = resp.headers.get("Content-Type", "image/jpeg")
                if "jpeg" in ct or "jpg" in ct:
                    media_type = "image/jpeg"
                elif "png" in ct:
                    media_type = "image/png"
                elif "webp" in ct:
                    media_type = "image/webp"
                else:
                    media_type = "image/jpeg"
                return resp.content, media_type
            logger.warning("Download attempt %s failed: HTTP %s for %s", attempt, resp.status_code, drive_file_id)
        except Exception as exc:
            logger.warning("Download attempt %s failed: %s for %s", attempt, exc, drive_file_id)
        if attempt < MAX_RETRIES:
            time.sleep(1)
    return None


from PIL import Image as PILImage
import io


def resize_image(data: bytes, max_size: int = 3800000, max_dimension: int = 2048) -> bytes:
    """Resize image if it exceeds max_size bytes. Returns JPEG bytes."""
    if len(data) <= max_size:
        return data
    img = PILImage.open(io.BytesIO(data))
    # Convert to RGB if necessary
    if img.mode in ("RGBA", "P"):
        img = img.convert("RGB")
    # Resize if too large
    width, height = img.size
    if max(width, height) > max_dimension:
        ratio = max_dimension / max(width, height)
        new_size = (int(width * ratio), int(height * ratio))
        img = img.resize(new_size, PILImage.LANCZOS)
    # Save with decreasing quality until under max_size
    for quality in (90, 85, 80, 75, 70):
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality, optimize=True)
        result = buf.getvalue()
        if len(result) <= max_size:
            return result
    # If still too large, downscale more aggressively
    ratio = 0.8
    while len(data) > max_size and max(width, height) > 512:
        width, height = int(width * ratio), int(height * ratio)
        img = img.resize((width, height), PILImage.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=70, optimize=True)
        data = buf.getvalue()
    return data


def fetch_image(image_url: str) -> tuple[bytes, str] | None:
    """Fetch image from URL or local path. Returns (bytes, media_type)."""
    if not image_url:
        return None
    
    # Local file path
    if image_url.startswith("/media/") or image_url.startswith("./") or not image_url.startswith("http"):
        # Resolve /media/ paths to static/oorjaa/ regardless of absolute appearance
        if image_url.startswith("/media/"):
            local_path = Path("static/oorjaa") / image_url.replace("/media/", "", 1)
        else:
            local_path = Path(image_url)
            if not local_path.is_absolute():
                local_path = Path("static/oorjaa") / image_url.replace("/media/", "", 1)
        if local_path.exists():
            with open(local_path, "rb") as f:
                data = f.read()
            data = resize_image(data)
            ext = local_path.suffix.lower()
            if ext == ".png":
                return data, "image/png"
            else:
                return data, "image/jpeg"
        logger.warning("Local image not found: %s", local_path)
        return None
    
    # Remote URL
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.get(image_url, timeout=30)
            if resp.status_code == 200:
                ct = resp.headers.get("Content-Type", "image/jpeg")
                original_data = resp.content
                data = resize_image(original_data)
                # If resized, it's always JPEG; otherwise preserve original type
                if data is not original_data and len(data) != len(original_data):
                    return data, "image/jpeg"
                if "png" in ct:
                    return data, "image/png"
                else:
                    return data, "image/jpeg"
            logger.warning("Download attempt %s failed: HTTP %s for %s", attempt, resp.status_code, image_url)
        except Exception as exc:
            logger.warning("Download attempt %s failed: %s for %s", attempt, exc, image_url)
        if attempt < MAX_RETRIES:
            time.sleep(1)
    return None


def extract_json(text: str) -> dict | None:
    """Extract JSON object from Claude's response text."""
    # Try code block first
    m = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    # Try bare JSON
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            pass
    return None


def tag_project(client: Anthropic, project: dict) -> dict | None:
    """Analyze a single project image and return enriched tag dict."""
    image_url = project.get("image_url") or project.get("drive_file_id")
    if not image_url:
        logger.warning("Project %s has no image_url or drive_file_id", project.get("title"))
        return None

    # If it's a drive_file_id (no slashes), use old download path
    if "/" not in image_url and "." not in image_url:
        img_data = download_image(image_url)
    else:
        img_data = fetch_image(image_url)
    
    if not img_data:
        logger.error("Failed to fetch image for %s", project.get("title"))
        return None

    image_bytes, media_type = img_data
    b64 = base64.b64encode(image_bytes).decode("utf-8")

    prompt = PROMPT_TEMPLATE.format(
        title=project.get("title", ""),
        type=project.get("type", ""),
        space=project.get("space", ""),
        location=project.get("location", ""),
    )

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            message = client.messages.create(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                temperature=TEMPERATURE,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": media_type,
                                    "data": b64,
                                },
                            },
                            {"type": "text", "text": prompt},
                        ],
                    }
                ],
            )
            text = message.content[0].text
            result = extract_json(text)
            if result:
                return result
            logger.warning("No JSON found in response for %s: %s", project.get("title"), text[:200])
            return None
        except Exception as exc:
            logger.warning("API attempt %s failed for %s: %s", attempt, project.get("title"), exc)
            if attempt < MAX_RETRIES:
                time.sleep(2 ** attempt)  # Exponential backoff
    return None


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    api_key = load_api_key()
    client = Anthropic(api_key=api_key)

    projects = load_projects()
    completed_ids = load_checkpoint()
    logger.info("Loaded %s projects, %s already tagged", len(projects), len(completed_ids))

    # Filter to untagged projects
    todo = [p for p in projects if p.get("id") not in completed_ids]
    if not todo:
        logger.info("All projects already tagged. Nothing to do.")
        return

    logger.info("Tagging %s projects...", len(todo))
    success_count = 0
    fail_count = 0

    for idx, project in enumerate(todo, 1):
        pid = project.get("id", "unknown")
        title = project.get("title", "unknown")
        logger.info("[%s/%s] Tagging: %s", idx, len(todo), title)

        result = tag_project(client, project)
        if result:
            # Merge result into project
            project["materials"] = result.get("materials", [])
            project["styles"] = result.get("styles", [])
            project["lighting_types"] = result.get("lighting_types", [])
            project["mood"] = result.get("mood", [])
            project["colors"] = result.get("colors", [])
            project["catalogs"] = result.get("catalogs", [])
            project["description"] = result.get("description", "")
            # Also append new tags to existing tags list for search
            existing_tags = set(project.get("tags", []))
            for key in ["materials", "styles", "lighting_types", "mood", "colors", "catalogs"]:
                for tag in result.get(key, []):
                    existing_tags.add(tag.lower().replace(" ", "-"))
            project["tags"] = sorted(existing_tags)

            completed_ids.add(pid)
            success_count += 1
            logger.info("  -> materials=%s styles=%s", result.get("materials"), result.get("styles"))
        else:
            fail_count += 1
            logger.error("  -> FAILED: %s", title)

        # Save checkpoint and projects every 5 projects
        if idx % 5 == 0 or idx == len(todo):
            save_checkpoint(completed_ids)
            save_projects(projects)
            logger.info("Checkpoint saved: %s/%s done", len(completed_ids), len(projects))

        # Rate limit delay
        if idx < len(todo):
            time.sleep(DELAY_SECONDS)

    logger.info("=" * 50)
    logger.info("Done! Success: %s, Failed: %s, Total: %s", success_count, fail_count, len(projects))


if __name__ == "__main__":
    main()
