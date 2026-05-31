#!/usr/bin/env python3
"""Scrape project images and metadata from https://www.oorjaa.in/blogs/projects

Maps blog posts to existing project metadata via fuzzy title matching.
Outputs static/oorjaa/projects_blog.json
"""

import json
import re
import time
import urllib.request
from difflib import SequenceMatcher
from urllib.parse import urljoin, urlparse

BASE_URL = "https://www.oorjaa.in"
BLOG_LIST_URL = "https://www.oorjaa.in/blogs/projects"
EXISTING_PROJECTS_PATH = "static/oorjaa/projects.json"
OUTPUT_PATH = "static/oorjaa/projects_blog.json"


def fetch(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; OorjaaBot/1.0)"
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8")


def extract_article_urls(listing_html: str) -> list[str]:
    """Extract unique article paths from a listing page."""
    urls = set()
    for match in re.finditer(r'href="(/blogs/projects/[^"]+)"', listing_html):
        path = match.group(1)
        # Skip pagination, tags, and non-article paths
        if "page=" in path or "tagged/" in path:
            continue
        # Ensure it's an article (no trailing slash ambiguity)
        urls.add(path)
    return sorted(urls)


def extract_meta(html: str, property_name: str) -> str | None:
    """Extract content from a <meta property=...> tag."""
    pattern = re.compile(
        r'<meta\s+property="' + re.escape(property_name) + r'"\s+content="([^"]*)"',
        re.IGNORECASE,
    )
    m = pattern.search(html)
    return m.group(1).strip() if m else None


def extract_title(html: str) -> str | None:
    """Extract title from <h1 class="h1"> or og:title."""
    h1_match = re.search(r'<h1\s+class="h1"[^>]*>(.*?)</h1>', html, re.IGNORECASE | re.DOTALL)
    if h1_match:
        title = re.sub(r"<.*?>", "", h1_match.group(1)).strip()
        if title:
            return title
    return extract_meta(html, "og:title")


def extract_featured_image(html: str) -> str | None:
    """Extract featured image from og:image (prefer secure_url)."""
    secure = extract_meta(html, "og:image:secure_url")
    if secure:
        return secure
    return extract_meta(html, "og:image")


def extract_article_images(html: str) -> list[str]:
    """Extract all Shopify CDN image URLs from the page, excluding logos/flags."""
    # Look for Shopify CDN image URLs
    found = re.findall(
        r'https?://(?:cdn\.shopify\.com|www\.oorjaa\.in/cdn/shop)[^"\'\s]+\.(?:jpg|jpeg|png|webp)',
        html,
        re.IGNORECASE,
    )
    # Normalize and deduplicate
    seen = set()
    clean = []
    for url in found:
        url = url.strip()
        # Skip logo, flags, favicon
        lower = url.lower()
        if any(b in lower for b in ["favicon", "logo", "flags.png", "OORJAA_REGISTERED_LOGO"]):
            continue
        # Normalize to https
        if url.startswith("http://"):
            url = "https://" + url[7:]
        if url not in seen:
            seen.add(url)
            clean.append(url)
    return clean


def extract_tags(html: str) -> list[str]:
    """Extract article tags from /blogs/projects/tagged/... links."""
    tags = set()
    for match in re.finditer(
        r'href="/blogs/projects/tagged/([^"]+)"[^>]*>([^<]+)</a>', html
    ):
        tag_text = match.group(2).strip()
        if tag_text and tag_text.lower() != "projects":
            tags.add(tag_text)
    return sorted(tags)


def slugify(title: str) -> str:
    """Create a URL-friendly slug from title."""
    s = title.lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = s.strip("-")
    return s


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


def find_best_match(title: str, existing_projects: list[dict]) -> tuple[dict | None, float]:
    """Fuzzy-match blog title to existing project. Return best match + score."""
    best = None
    best_score = 0.0
    for proj in existing_projects:
        score = similarity(title, proj.get("title", ""))
        # Also check against some tag-derived aliases if useful
        if score > best_score:
            best_score = score
            best = proj
    return best, best_score


def main():
    # Load existing projects for metadata inheritance
    with open(EXISTING_PROJECTS_PATH, "r", encoding="utf-8") as f:
        existing_data = json.load(f)
    existing_projects = existing_data.get("projects", [])
    print(f"Loaded {len(existing_projects)} existing projects for metadata inheritance")

    # Collect all article URLs
    all_article_paths = set()
    page = 1
    while True:
        url = f"{BLOG_LIST_URL}?page={page}"
        try:
            html = fetch(url)
        except Exception as exc:
            print(f"Failed to fetch page {page}: {exc}")
            break

        paths = extract_article_urls(html)
        new_paths = set(paths) - all_article_paths
        if not new_paths:
            print(f"No new articles on page {page}, stopping.")
            break

        all_article_paths.update(new_paths)
        print(f"Page {page}: found {len(new_paths)} new articles (total {len(all_article_paths)})")
        page += 1
        time.sleep(0.5)

    # Scrape each article
    blog_projects = []
    matched_count = 0
    unmatched_count = 0

    for path in sorted(all_article_paths):
        article_url = urljoin(BASE_URL, path)
        slug = path.strip("/").split("/")[-1]
        try:
            html = fetch(article_url)
        except Exception as exc:
            print(f"  SKIP {slug}: fetch failed ({exc})")
            continue

        title = extract_title(html)
        if not title:
            print(f"  SKIP {slug}: no title found")
            continue

        featured_image = extract_featured_image(html)
        all_images = extract_article_images(html)
        tags = extract_tags(html)

        # Pick the best image: prefer featured, fallback to largest article image
        image_url = featured_image
        if not image_url and all_images:
            image_url = all_images[0]

        if not image_url:
            print(f"  SKIP {slug}: no image found")
            continue

        # Fuzzy-match to existing project metadata
        match, score = find_best_match(title, existing_projects)

        if match and score >= 0.5:
            # Inherit metadata
            project = {
                "id": slug,
                "title": title,
                "type": match.get("type", ""),
                "space": match.get("space", ""),
                "location": match.get("location", ""),
                "image_url": image_url,
                "tags": list(match.get("tags", [])),
                "materials": list(match.get("materials", [])),
                "styles": list(match.get("styles", [])),
                "lighting_types": list(match.get("lighting_types", [])),
                "mood": list(match.get("mood", [])),
                "colors": list(match.get("colors", [])),
                "catalogs": list(match.get("catalogs", [])),
                "description": match.get("description", ""),
                "blog_url": article_url,
                "all_images": all_images[:5],  # keep a few extras
                "_match_score": round(score, 3),
                "_matched_to": match.get("title", ""),
            }
            matched_count += 1
        else:
            # Minimal metadata for unmatched posts
            project = {
                "id": slug,
                "title": title,
                "type": "",
                "space": "",
                "location": "",
                "image_url": image_url,
                "tags": [t.lower() for t in tags],
                "materials": [],
                "styles": [],
                "lighting_types": [],
                "mood": [],
                "colors": [],
                "catalogs": [],
                "description": "",
                "blog_url": article_url,
                "all_images": all_images[:5],
                "_match_score": round(score, 3) if match else 0,
                "_matched_to": match.get("title", "") if match else "",
            }
            unmatched_count += 1

        blog_projects.append(project)
        print(f"  OK {slug}: '{title}' — image={bool(image_url)}, match_score={project['_match_score']}")
        time.sleep(0.3)

    # Write output
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"projects": blog_projects}, f, indent=2, ensure_ascii=False)

    print(f"\nDone. Wrote {len(blog_projects)} projects to {OUTPUT_PATH}")
    print(f"  Matched (score>=0.5): {matched_count}")
    print(f"  Unmatched: {unmatched_count}")


if __name__ == "__main__":
    main()
