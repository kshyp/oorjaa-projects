#!/usr/bin/env python3
"""
Add spatial context tags to projects using Claude vision API.

Adds:
- setting: "indoor" | "outdoor" | "mixed" | "unknown"
- spatial_tags: list of spaces shown (courtyard, terrace, deck, balcony, garden,
  landscape, verandah, atrium, foyer, living room, dining room, bedroom, lobby,
  restaurant, bar, spa, hotel, office, retail, corridor, staircase, etc.)

Usage:
    source /home/azureuser/oorjaa-concierge/venv/bin/activate
    python scripts/enrich_spatial.py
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
CHECKPOINT_PATH = Path("scripts/.enrich_spatial_checkpoint.json")
MODEL = "claude-sonnet-4-6"
MAX_TOKENS = 300
TEMPERATURE = 0.2
DELAY_SECONDS = 2.0
MAX_RETRIES = 3

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

PROMPT_TEMPLATE = """You are analyzing a photograph of an Oorjaa lighting installation.

Project: {title} | Type: {type} | Space: {space} | Location: {location}

Look at the image and determine:
1. Is the installation INDOOR, OUTDOOR, or MIXED (e.g., covered verandah, indoor-outdoor transition)?
2. What specific spaces or areas are visible? You MUST pick from this EXACT list only — do not invent new terms:
   courtyard, terrace, deck, balcony, garden, landscape, verandah, patio, poolside, atrium, foyer, lobby, living room, dining room, bedroom, kitchen, bathroom, staircase, corridor, passage, restaurant, bar, lounge, spa, hotel, office, retail, store, mall, showroom, airport, terminal, event, banquet, pavilion, outdoor.

Respond with ONLY a JSON object in this exact format:
{{
  "setting": "indoor|outdoor|mixed",
  "spatial_tags": ["tag1", "tag2"]
}}

Rules:
- setting must be exactly one of: indoor, outdoor, mixed
- spatial_tags: list EXACTLY 1-3 most relevant spaces from the allowed list above
- Use only the allowed spatial terms. Do NOT create new ones.
- Be accurate. Only tag what is actually visible in the image."""


def load_api_key() -> str:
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


def extract_json(text: str) -> dict | None:
    m = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            pass
    return None


def tag_project(client: Anthropic, project: dict) -> dict | None:
    drive_id = project.get("drive_file_id")
    if not drive_id:
        logger.warning("Project %s has no drive_file_id", project.get("title"))
        return None

    img_data = download_image(drive_id)
    if not img_data:
        logger.error("Failed to download image for %s", project.get("title"))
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
                time.sleep(2 ** attempt)
    return None


def main():
    api_key = load_api_key()
    client = Anthropic(api_key=api_key)

    projects = load_projects()
    completed_ids = load_checkpoint()
    logger.info("Loaded %s projects, %s already spatially tagged", len(projects), len(completed_ids))

    todo = [p for p in projects if p.get("id") not in completed_ids]
    if not todo:
        logger.info("All projects already spatially tagged. Nothing to do.")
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
            project["setting"] = result.get("setting", "unknown")
            project["spatial_tags"] = result.get("spatial_tags", [])
            # Also add spatial tags to the main tags list for search
            existing_tags = set(project.get("tags", []))
            for tag in project["spatial_tags"]:
                existing_tags.add(tag.lower().replace(" ", "-"))
            existing_tags.add(project["setting"].lower().replace(" ", "-"))
            project["tags"] = sorted(existing_tags)

            completed_ids.add(pid)
            success_count += 1
            logger.info("  -> setting=%s spatial_tags=%s", project["setting"], project["spatial_tags"])
        else:
            fail_count += 1
            logger.error("  -> FAILED: %s", title)

        if idx % 5 == 0 or idx == len(todo):
            save_checkpoint(completed_ids)
            save_projects(projects)
            logger.info("Checkpoint saved: %s/%s done", len(completed_ids), len(projects))

        if idx < len(todo):
            time.sleep(DELAY_SECONDS)

    logger.info("=" * 50)
    logger.info("Done! Success: %s, Failed: %s, Total: %s", success_count, fail_count, len(projects))


if __name__ == "__main__":
    main()
