#!/usr/bin/env python3
"""
Targeted enrichment for new/updated projects from Archive.zip.
Processes only projects with empty or minimal tags.
"""

import json
import logging
import os
import time
from pathlib import Path

from anthropic import Anthropic

from enrich_tags import (
    PROMPT_TEMPLATE,
    MAX_RETRIES,
    MAX_TOKENS,
    TEMPERATURE,
    DELAY_SECONDS,
    MODEL,
    extract_json,
    fetch_image,
    load_api_key,
)

PROJECTS_PATH = Path("static/oorjaa/projects.json")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)


def load_projects():
    with open(PROJECTS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_projects(data):
    with open(PROJECTS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def tag_project(client, project):
    image_url = project.get("image_url") or project.get("drive_file_id")
    if not image_url:
        logger.warning("Project %s has no image", project.get("title"))
        return None

    img_data = fetch_image(image_url)
    if not img_data:
        logger.error("Failed to fetch image for %s", project.get("title"))
        return None

    image_bytes, media_type = img_data
    import base64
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
            result = extract_json(message.content[0].text)
            if result:
                return result
            logger.warning("No JSON found in response for %s", project.get("title"))
        except Exception as exc:
            logger.warning("Tagging attempt %s failed for %s: %s", attempt, project.get("title"), exc)
        if attempt < MAX_RETRIES:
            time.sleep(1)
    return None


def main():
    api_key = load_api_key()
    client = Anthropic(api_key=api_key)

    data = load_projects()
    projects = data["projects"]

    # Find projects needing enrichment (empty or minimal tags)
    todo = [p for p in projects if not p.get("tags") or len(p.get("tags", [])) < 3]
    logger.info("Found %s projects needing enrichment", len(todo))

    if not todo:
        logger.info("Nothing to do.")
        return

    success = 0
    fail = 0

    for idx, project in enumerate(todo, 1):
        title = project.get("title", "unknown")
        logger.info("[%s/%s] Tagging: %s", idx, len(todo), title)

        result = tag_project(client, project)
        if result:
            project["materials"] = result.get("materials", [])
            project["styles"] = result.get("styles", [])
            project["lighting_types"] = result.get("lighting_types", [])
            project["mood"] = result.get("mood", [])
            project["colors"] = result.get("colors", [])
            project["catalogs"] = result.get("catalogs", [])
            project["description"] = result.get("description", "")
            project["setting"] = result.get("setting", "indoor")
            project["spatial_tags"] = result.get("spatial_tags", [])
            # Merge tags
            base_tags = [project["id"], project.get("type", "").lower(), project.get("location", "").lower().replace(" ", "-")]
            base_tags = [t for t in base_tags if t]
            new_tags = result.get("tags", [])
            project["tags"] = list(dict.fromkeys(base_tags + new_tags))
            success += 1
            logger.info("Tagged %s: %s tags", title, len(project["tags"]))
        else:
            fail += 1
            logger.error("Failed to tag %s", title)

        save_projects(data)
        time.sleep(DELAY_SECONDS)

    logger.info("Done. Success: %s, Failed: %s", success, fail)


if __name__ == "__main__":
    main()
