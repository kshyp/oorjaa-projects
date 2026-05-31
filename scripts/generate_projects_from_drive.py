#!/usr/bin/env python3
"""Generate a new projects.json from Google Drive image filenames.

Extracts metadata from filenames and creates anonymous or semi-anonymous
project entries. Commercial venue names from filenames are preserved;
private residences are anonymized to fixture+space+location descriptors.
"""

import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import requests

# ---------------------------------------------------------------------------
# Google Drive folders
# ---------------------------------------------------------------------------
FOLDERS = {
    "Hanging pendants": "14ESuh6qAzFD8i72tWXC9ulw5KLAeWks9",
    "Ceiling installation": "1rFE6tHy9jKYM3WS0SXCtz75aQiLkS6-k",
    "Wall lamp": "1nmcB4dol4p3ywq0o13sSUWhILTQFBF6z",
    "Floor lamp": "1YLcasVMdOKoR7dj9zvuVJYN8LppZlfdP",
    "High Ceiling": "1WRpvTTINsBNazCAKMygxZmmvsvR3gMuD",
}

# ---------------------------------------------------------------------------
# Reference data for parsing
# ---------------------------------------------------------------------------

KNOWN_SPACES = {
    "restaurant", "residence", "corporate", "boutique", "cafe",
    "hospitality", "wellness spa", "airport t2", "airport",
}

KNOWN_LOCATIONS = {
    "bangalore", "bengaluru", "blr", "mumbai", "bombay", "delhi", "new delhi",
    "hyderabad", "chennai", "madras", "pune", "goa", "ahmedabad",
    "amritsar", "calicut", "sri lanka", "netherlands", "dubai",
    "alibaug", "viluyana", "banngalore", "banglaore", "bellandur",
    "convent road", "park square", "andheri", "kolkata", "park street",
    "colombo", "delhi", "mumbai", "bombay", "pune", "hyderabad",
    "chennai", "bangalore", "goa", "ahmedabad", "amritsar", "calicut",
}

LOCATION_SYNONYMS = {
    "bengaluru": "Bangalore",
    "blr": "Bangalore",
    "banglaore": "Bangalore",
    "banngalore": "Bangalore",
    "bombay": "Mumbai",
    "madras": "Chennai",
    "new delhi": "Delhi",
}

MATERIAL_KEYWORDS = {
    "paper", "fibre", "fiber", "cement", "fabric", "rope", "bark",
    "mesh", "hyacinth", "wood", "metal", "tassel", "tassle", "tassels",
    "tassles",
}

# ---------------------------------------------------------------------------
# Taxonomy mappings (inferred from existing catalogs.json + projects.json)
# ---------------------------------------------------------------------------

MATERIAL_TO_STYLES = {
    "banana fibre paper": ["organic", "sculptural", "contemporary", "warm"],
    "banana fibre": ["organic", "sculptural", "contemporary", "warm"],
    "lantana": ["organic", "sustainable", "wild", "natural"],
    "faux cement": ["industrial", "raw", "minimalist", "contemporary"],
    "faux cement and metal mesh": ["industrial", "raw", "minimalist", "textured"],
    "fabric tassels": ["textile", "bohemian", "warm", "organic"],
    "fabric tassles": ["textile", "bohemian", "warm", "organic"],
    "zen fabric": ["minimal", "serene", "textile", "organic"],
    "lokta paper": ["organic", "handmade", "warm", "natural"],
    "banana bark": ["organic", "earthy", "natural", "sustainable"],
    "banana rope": ["organic", "textural", "natural", "coastal"],
    "banana rope fibre": ["organic", "textural", "natural", "coastal"],
    "water hyacinth": ["organic", "sustainable", "earthy", "natural"],
    "metal mesh": ["industrial", "contemporary", "textured"],
}

MATERIAL_TO_COLORS = {
    "banana fibre paper": ["natural beige", "warm white", "amber"],
    "banana fibre": ["natural beige", "warm white", "amber"],
    "lantana": ["natural brown", "earthy green", "warm amber"],
    "faux cement": ["grey", "raw concrete", "cool white"],
    "faux cement and metal mesh": ["grey", "metallic silver", "cool white"],
    "fabric tassels": ["cream", "soft pink", "warm white"],
    "fabric tassles": ["cream", "soft pink", "warm white"],
    "zen fabric": ["natural linen", "soft grey", "warm white"],
    "lokta paper": ["natural white", "warm cream", "soft gold"],
    "banana bark": ["natural brown", "earthy tan", "warm amber"],
    "banana rope": ["natural tan", "beige", "warm white"],
    "banana rope fibre": ["natural tan", "beige", "warm white"],
    "water hyacinth": ["natural green", "earthy brown", "warm beige"],
    "metal mesh": ["metallic grey", "silver", "industrial black"],
}

MATERIAL_TO_CATALOGS = {
    "banana fibre paper": ["Fibre Fables", "Paper"],
    "banana fibre": ["Fibre Fables", "Paper"],
    "lantana": ["Lantana", "Wild", "Shades of Green"],
    "faux cement": ["Oxide", "RAW"],
    "faux cement and metal mesh": ["Oxide", "RAW"],
    "fabric tassels": ["Fibre Fables", "Wabi Sabi"],
    "fabric tassles": ["Fibre Fables", "Wabi Sabi"],
    "zen fabric": ["Fibre Fables", "Wabi Sabi"],
    "lokta paper": ["Paper", "Wabi Sabi"],
    "banana bark": ["Shades of Green", "RAW"],
    "banana rope": ["Fibre Fables", "Wild"],
    "banana rope fibre": ["Fibre Fables", "Wild"],
    "water hyacinth": ["Shades of Green", "Wild"],
    "metal mesh": ["Oxide", "RAW"],
}

FIXTURE_TO_LIGHTING_TYPES = {
    "hanging pendant": ["pendant", "chandelier", "hanging pendant"],
    "hanging pendants": ["pendant", "chandelier", "hanging pendant"],
    "ceiling installation": ["ceiling installation", "chandelier", "flush mount"],
    "wall lamp": ["wall sconce", "wall lamp", "wall installation"],
    "wall installation": ["wall sconce", "wall installation", "wall lamp"],
    "floor lamp": ["floor lamp", "arc floor lamp", "standing lamp"],
    "floor installation": ["floor lamp", "floor installation", "standing lamp"],
    "partition": ["partition light", "screen light", "room divider"],
    "high ceiling": ["high ceiling pendant", "chandelier", "statement pendant"],
}

SPACE_TO_TYPE = {
    "restaurant": "Hospitality",
    "cafe": "Hospitality",
    "bar": "Hospitality",
    "lounge": "Hospitality",
    "spa": "Hospitality",
    "hotel": "Hospitality",
    "hospitality": "Hospitality",
    "wellness spa": "Hospitality",
    "corporate": "Commercial",
    "office": "Commercial",
    "airport t2": "Commercial",
    "airport": "Commercial",
    "residence": "Residential",
    "home": "Residential",
    "villa": "Residential",
    "boutique": "Retail",
    "retail": "Retail",
    "store": "Retail",
}

SPACE_TO_MOOD = {
    "restaurant": ["warm", "intimate", "ambient", "inviting"],
    "cafe": ["warm", "casual", "inviting", "cozy"],
    "bar": ["dramatic", "moody", "warm", "sophisticated"],
    "lounge": ["relaxed", "sophisticated", "warm", "ambient"],
    "spa": ["calm", "serene", "soft", "tranquil"],
    "wellness spa": ["calm", "serene", "soft", "tranquil"],
    "hotel": ["luxurious", "welcoming", "warm", "elegant"],
    "hospitality": ["welcoming", "warm", "inviting"],
    "corporate": ["professional", "clean", "modern", "focused"],
    "office": ["professional", "clean", "modern", "focused"],
    "airport t2": ["grand", "modern", "welcoming", "spacious"],
    "residence": ["warm", "personal", "intimate", "comfortable"],
    "home": ["warm", "personal", "intimate", "comfortable"],
    "villa": ["luxurious", "warm", "spacious", "elegant"],
    "boutique": ["stylish", "curated", "warm", "distinctive"],
    "retail": ["bright", "engaging", "modern", "inviting"],
}


def get_access_token() -> str:
    """Read access token from rclone config."""
    config_path = Path.home() / ".config" / "rclone" / "rclone.conf"
    text = config_path.read_text()
    m = re.search(r'access_token":"([^"]+)"', text)
    if not m:
        raise RuntimeError("Could not find access token in rclone config")
    return m.group(1)


def list_drive_files(folder_id: str, token: str) -> list[dict]:
    """List image files in a Google Drive folder."""
    url = (
        f"https://www.googleapis.com/drive/v3/files"
        f"?q='{folder_id}'+in+parents"
        f"&fields=files(name,id,mimeType)"
        f"&pageSize=200"
    )
    r = requests.get(url, headers={"Authorization": f"Bearer {token}"})
    r.raise_for_status()
    files = r.json().get("files", [])
    return [f for f in files if f["mimeType"].startswith("image/")]


def normalize_location(loc: str) -> str:
    """Normalize location names, fixing typos."""
    loc_lower = loc.lower().strip()
    if loc_lower in LOCATION_SYNONYMS:
        return LOCATION_SYNONYMS[loc_lower]
    # Fix common typos
    loc = loc.replace("Banglaore", "Bangalore").replace("Banngalore", "Bangalore")
    loc = loc.replace("inifity", "infinity")
    loc = loc.replace("Lanatana", "Lantana")
    return loc.strip()


def is_known_location(text: str) -> bool:
    return text.lower().strip() in KNOWN_LOCATIONS


def is_known_space(text: str) -> bool:
    return text.lower().strip() in KNOWN_SPACES


def is_material_like(text: str) -> bool:
    """Check if text looks like a material description."""
    lower = text.lower()
    return any(kw in lower for kw in MATERIAL_KEYWORDS)


def parse_filename(name: str, folder_name: str) -> dict:
    """Parse a filename into structured metadata."""
    parts = [p.strip() for p in name.split("_") if p.strip()]
    n = len(parts)

    fixture = parts[0]
    materials = ""
    space = ""
    project = ""
    location = ""

    if n == 3:
        # e.g. Floor lamp_Lantana and Banana Fibre Paper_Gaia Pillar
        materials = parts[1]
        if is_known_space(parts[2]):
            space = parts[2]
        else:
            project = parts[2]
        # Try to infer location from project if it contains a known city
        for loc in KNOWN_LOCATIONS:
            if loc in project.lower():
                location = loc.title()
                # Remove location from project
                project = re.sub(re.escape(loc), "", project, flags=re.IGNORECASE).strip(" ,-")
                break

    elif n == 4:
        # Could be: fixture_material_space_location  OR  fixture_material_space_project
        materials = parts[1]
        if is_known_space(parts[2]):
            space = parts[2]
            if is_known_location(parts[3]):
                location = normalize_location(parts[3])
            else:
                # Could be project or location we don't know
                # Heuristic: if it contains a known city as a substring, split it
                raw = parts[3]
                found_loc = ""
                for loc in sorted(KNOWN_LOCATIONS, key=len, reverse=True):
                    if loc in raw.lower():
                        found_loc = loc.title()
                        raw = re.sub(re.escape(loc), "", raw, flags=re.IGNORECASE).strip(" ,-")
                        break
                if found_loc:
                    location = normalize_location(found_loc)
                    if raw:
                        project = raw
                else:
                    project = raw
        else:
            space = folder_name  # fallback
            project = parts[2]
            location = normalize_location(parts[3]) if is_known_location(parts[3]) else parts[3]

    elif n == 5:
        materials = parts[1]
        if is_known_space(parts[2]):
            space = parts[2]
            project = parts[3]
            location = normalize_location(parts[4])
        else:
            space = folder_name
            project = parts[2]
            location = normalize_location(parts[3] + " " + parts[4])

    elif n == 6:
        # Two cases:
        # 1. materials span 2 parts: Lantana_Banana Fibre Paper → material1 + material2
        # 2. location spans 2 parts: Convent Road_Bangalore
        if is_material_like(parts[2]):
            materials = parts[1] + " " + parts[2]
            if is_known_space(parts[3]):
                space = parts[3]
                project = parts[4]
                location = normalize_location(parts[5])
            else:
                space = folder_name
                project = parts[3]
                location = normalize_location(parts[4] + " " + parts[5])
        else:
            materials = parts[1]
            if is_known_space(parts[2]):
                space = parts[2]
                project = parts[3]
                location = normalize_location(parts[4] + " " + parts[5])
            else:
                space = folder_name
                project = parts[2]
                location = normalize_location(parts[3] + " " + parts[4] + " " + parts[5])

    # Fallbacks
    if not space:
        space = folder_name
    if not location:
        location = "India"

    # Clean up project: if project is empty or just punctuation, clear it
    project = project.strip(" ,-_.")
    if not project or project.lower() in {"unknown", "n/a"}:
        project = ""

    return {
        "fixture": fixture,
        "materials_raw": materials,
        "space": space,
        "project": project,
        "location": location,
    }


def split_materials(materials_raw: str) -> list[str]:
    """Split material string by 'and' and normalize."""
    raw_lower = materials_raw.lower().strip()
    # Check for known combined materials BEFORE splitting by 'and'
    if "faux cement and metal mesh" in raw_lower:
        return ["faux cement and metal mesh"]
    
    parts = [p.strip() for p in materials_raw.split(" and ")]
    result = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        # Normalize case
        p_lower = p.lower()
        if "faux cement" in p_lower:
            result.append("faux cement")
        elif "banana fibre paper" in p_lower:
            result.append("banana fibre paper")
        elif "banana rope fibre" in p_lower:
            result.append("banana rope fibre")
        elif "banana rope" in p_lower:
            result.append("banana rope")
        elif "banana bark" in p_lower:
            result.append("banana bark")
        elif "banana fibre" in p_lower:
            result.append("banana fibre")
        elif "metal mesh" in p_lower:
            result.append("metal mesh")
        elif "fabric tassels" in p_lower or "fabric tassles" in p_lower:
            result.append("fabric tassels")
        elif "lokta paper" in p_lower:
            result.append("lokta paper")
        elif "zen fabric" in p_lower:
            result.append("zen fabric")
        elif "water hyacinth" in p_lower:
            result.append("water hyacinth")
        elif "lantana" in p_lower:
            result.append("lantana")
        else:
            result.append(p_lower)
    return result


def generate_title(parsed: dict) -> str:
    """Generate a project title from parsed metadata."""
    fixture = parsed["fixture"]
    space = parsed["space"]
    project = parsed["project"]
    location = parsed["location"]

    if project:
        # Commercial venue with name
        if location and location.lower() != "india":
            return f"{project} — {fixture}, {location}"
        else:
            return f"{project} — {fixture}"
    else:
        # Anonymous: space + fixture + location
        if location and location.lower() != "india":
            return f"{space} {fixture}, {location}"
        else:
            return f"{space} {fixture}"


def slugify(text: str) -> str:
    """Create a URL-safe ID from text."""
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s-]", "", text)
    text = re.sub(r"[\s-]+", "-", text)
    return text.strip("-")


def build_project(parsed: dict, file_id: str, index: int) -> dict:
    """Build a full project dict from parsed metadata."""
    title = generate_title(parsed)
    project_id = slugify(title)
    if not project_id:
        project_id = f"project-{index}"

    # Ensure uniqueness by appending index if needed (handled later)
    materials = split_materials(parsed["materials_raw"])
    space = parsed["space"]
    location = parsed["location"]
    fixture = parsed["fixture"]

    # Derive type from space
    proj_type = SPACE_TO_TYPE.get(space.lower(), "Commercial")

    # Derive styles, colors, catalogs from materials
    styles = set()
    colors = set()
    catalogs = set()
    for mat in materials:
        for s in MATERIAL_TO_STYLES.get(mat, []):
            styles.add(s)
        for c in MATERIAL_TO_COLORS.get(mat, []):
            colors.add(c)
        for cat in MATERIAL_TO_CATALOGS.get(mat, []):
            catalogs.add(cat)

    if not styles:
        styles = {"contemporary", "organic"}
    if not colors:
        colors = {"warm white", "natural beige"}

    # Derive lighting types from fixture
    lighting_types = FIXTURE_TO_LIGHTING_TYPES.get(fixture.lower(), ["pendant"])

    # Derive mood from space
    mood = SPACE_TO_MOOD.get(space.lower(), ["warm", "inviting"])

    # Build tags
    tags = set()
    tags.add(slugify(fixture))
    for mat in materials:
        tags.add(slugify(mat))
    tags.add(slugify(space))
    tags.add(slugify(location))
    tags.add(slugify(proj_type))
    for s in styles:
        tags.add(slugify(s))
    for lt in lighting_types:
        tags.add(slugify(lt))
    for m in mood:
        tags.add(slugify(m))
    for c in colors:
        tags.add(slugify(c))
    for cat in catalogs:
        tags.add(slugify(cat))
    tags.add("india")

    # Description
    mat_str = ", ".join(materials)
    space_or_project = parsed["project"] if parsed["project"] else space
    style_desc = f"A {list(styles)[0]} design statement" if styles else "A beautifully crafted lighting piece"
    description = (
        f"{fixture} crafted from {mat_str} for {space_or_project} in {location}. "
        f"{style_desc}."
    )

    image_url = f"https://lh3.googleusercontent.com/d/{file_id}"

    return {
        "id": project_id,
        "title": title,
        "type": proj_type,
        "space": space,
        "location": location,
        "image_url": image_url,
        "tags": sorted(tags),
        "materials": materials,
        "styles": sorted(styles),
        "lighting_types": lighting_types,
        "mood": mood,
        "colors": sorted(colors),
        "catalogs": sorted(catalogs),
        "description": description,
        "images": [image_url],
    }


def main():
    token = get_access_token()
    all_files = []
    for folder_name, folder_id in FOLDERS.items():
        files = list_drive_files(folder_id, token)
        for f in files:
            all_files.append({
                "folder": folder_name,
                "name": f["name"],
                "id": f["id"],
            })

    print(f"Found {len(all_files)} image files")

    projects = []
    seen_ids = Counter()
    for idx, f in enumerate(all_files, 1):
        parsed = parse_filename(f["name"], f["folder"])
        proj = build_project(parsed, f["id"], idx)

        # Ensure unique IDs
        base_id = proj["id"]
        seen_ids[base_id] += 1
        if seen_ids[base_id] > 1:
            proj["id"] = f"{base_id}-{seen_ids[base_id]}"

        projects.append(proj)

    # Validation
    assert len(projects) == len(all_files), "Mismatch in project count"
    ids = [p["id"] for p in projects]
    assert len(ids) == len(set(ids)), f"Duplicate IDs found: {[k for k, v in Counter(ids).items() if v > 1]}"

    # Print summary
    print(f"\nGenerated {len(projects)} projects")
    print("\n--- Sample projects ---")
    for p in projects[:10]:
        print(f"  {p['title']}")
        print(f"    id={p['id']}, type={p['type']}, space={p['space']}, location={p['location']}")
        print(f"    materials={p['materials']}, styles={p['styles']}")
        print()

    # Print anonymous vs named breakdown
    named = [p for p in projects if "—" in p["title"] and not p["title"].startswith("Residential") and not p["title"].startswith("Corporate") and not p["title"].startswith("Restaurant")]
    anonymous = [p for p in projects if p not in named]
    print(f"Named projects: {len(named)}")
    print(f"Anonymous projects: {len(anonymous)}")

    # Write output
    output = {"projects": projects}
    output_path = Path("static/oorjaa/projects_new.json")
    output_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"\nWrote {output_path}")


if __name__ == "__main__":
    main()
