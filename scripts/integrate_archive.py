#!/usr/bin/env python3
"""
Integrate Archive.zip images into the Oorjaa project catalog.
Maps folders to projects, picks best images, updates projects.json.
"""

import json
import os
import re
import shutil
from pathlib import Path

PROJECTS_PATH = Path("static/oorjaa/projects.json")
SOURCE_BASE = Path("static/oorjaa/new_projects/Projects")
if not SOURCE_BASE.exists():
    SOURCE_BASE = Path("static/oorjaa/new_projects/Projects 3")
DEST_BASE = Path("static/oorjaa/projects")

# Explicit folder-to-project ID mappings (based on actual projects.json IDs)
EXPLICIT_MAPPINGS = {
    "airport green bells edited": "green-bells",
    "cummins": "cummins",
    "fias lounge bangalore": "fias-lounge-bangalore",
    "bombay brasserie": "bombay-brasserie",
    "burma burma": "burma-burma",
    "go native sadhashivanagar": "go-native-sadhashivanagar",
    "hangover hsr layout": "hangover-hsr-layout",
    "koko 2.0": "koko-2-0",
    "nandos park square": "nandos-park-square",
    "nasi & mee, manyata tech park": "nasi-and-mee-bangalore",
    "yazu": "yazu",
    "informatica": "informatica",
    "kara mekong pune": "kara-mekong-pune",
    "matinee entertainment, hyderabad": "matinee-entertainment",
    "mekong, hyderabad": "mekong-hyderabad",
    "mumbai - residential": "mumbai-residential",
    "nbl atrium andhra pradesh": "nbl-atrium-andhra-pradesh",
    "netherlands restaurant": "netherlands-restaurant",
    "rmz coworks infinity": "cowrks-rmz-infinity-bangalore-1",
    "reliance": "reliance",
    "reliance jio": "reliance-jio",
    "golden residence": "golden-residence",
    "palms residence": "palms-residence",
    "portuguese villa, goa installation": "portuguese-villa-goa-1",
    "private residence, ahmedabad": "private-residence-ahmedabad",
    "private residence indore": "private-residence-indore",
    "rafflesia villa": "rafflesia-villa",
    "sahjanand niwas ed (akshay selukar)": "sahjanand-niwas-ed-akshay-selukar",
    "stella installation": "stella-installation",
    "stunning homes": "stunning-homes",
    "veneer store necklace light": "veneer-store-necklace-light",
    "waterline-fireside investment": "waterline-fireside-investment",
    "dsr, hyderabad": "dsr-hyderabad",
    "gensler (corporate hyderabad)": "gensler-corporate-hyderabad",
    "gong - mumbai": "gong-mumbai",
    "jxtapose - residential hyderabad": "jxtapose-residential-hyderabad",
    "sombra bar": "sombra-bar",
    "wellness spa, calicut": "wellness-spa-calicut",
    "visista vista": "visista-vista",
    "anjali mehta ( residence blr)": "anjali-mehta-residence-blr",
    "deepthi_s house": "deepthi_s-house",
}


def load_projects():
    with open(PROJECTS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_projects(data):
    with open(PROJECTS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def sanitize_filename(name):
    name = name.replace("Copy of ", "").replace("WhatsApp Image ", "WA_")
    name = re.sub(r"[^\w\-.]", "_", name)
    name = re.sub(r"_+", "_", name)
    return name.strip("_")


def get_image_files(folder_path):
    images = []
    for root, dirs, files in os.walk(folder_path):
        for f in files:
            if f.lower().endswith((".jpg", ".jpeg", ".png")):
                images.append(Path(root) / f)
    return sorted(images)


def pick_best_image(images):
    if not images:
        return None
    return max(images, key=lambda p: p.stat().st_size)


def find_existing_project(existing_projects, folder_name):
    folder_key = folder_name.lower().strip()
    
    # Explicit mappings first
    if folder_key in EXPLICIT_MAPPINGS:
        target_id = EXPLICIT_MAPPINGS[folder_key]
        for p in existing_projects:
            if p["id"] == target_id:
                return p
    
    # Similarity fallback
    folder_normalized = folder_key.replace(" ", "").replace("-", "").replace("_", "")
    for p in existing_projects:
        pkey = p["title"].lower().replace(" ", "").replace("-", "").replace("_", "")
        pid = p["id"].lower().replace("-", "").replace("_", "")
        if folder_normalized == pkey or folder_normalized == pid:
            return p
        if folder_normalized in pkey or pkey in folder_normalized:
            return p
        if folder_normalized in pid:
            return p
    return None


def infer_project_type(folder_name):
    lowered = folder_name.lower()
    if any(w in lowered for w in ["restaurant", "bar", "cafe", "dining", "spa", "hotel", "lounge", "resort"]):
        return "Hospitality"
    if any(w in lowered for w in ["residence", "house", "home", "villa", "apartment"]):
        return "Residential"
    if any(w in lowered for w in ["office", "corporate", "coworks", "commercial", "clinic", "store", "boutique", "retail", "salon", "entertainment", "installation"]):
        return "Commercial"
    return "Hospitality"


def infer_space(folder_name, project_type):
    lowered = folder_name.lower()
    if "dining" in lowered or "restaurant" in lowered:
        return "Restaurant"
    if "bar" in lowered:
        return "Bar"
    if "lounge" in lowered:
        return "Lounge"
    if "spa" in lowered:
        return "Spa"
    if "residence" in lowered or "house" in lowered or "home" in lowered or "villa" in lowered:
        return "Residence"
    if "office" in lowered or "corporate" in lowered or "coworks" in lowered:
        return "Office"
    if "store" in lowered or "boutique" in lowered or "retail" in lowered:
        return "Retail"
    if project_type == "Hospitality":
        return "Restaurant"
    if project_type == "Residential":
        return "Residence"
    return "Commercial"


def infer_location(folder_name):
    lowered = folder_name.lower()
    locations = {
        "bangalore": "Bangalore", "bengaluru": "Bangalore",
        "hyderabad": "Hyderabad", "mumbai": "Mumbai",
        "pune": "Pune", "goa": "Goa",
        "ahmedabad": "Ahmedabad", "indore": "Indore",
        "chennai": "Chennai", "delhi": "New Delhi",
        "calicut": "Calicut", "kolkata": "Kolkata",
        "netherlands": "Netherlands", "nandi": "Nandi Hills",
        "mulshi": "Mulshi", "coonoor": "Coonoor",
        "alibaug": "Alibaug", "bandra": "Mumbai",
    }
    for key, loc in locations.items():
        if key in lowered:
            return loc
    return "India"


def generate_id(title):
    base = re.sub(r"[^\w\s-]", "", title.lower())
    base = re.sub(r"[-\s]+", "-", base).strip("-")
    return base


def process_folder(folder_path, existing_projects, new_projects, updated_ids):
    folder_name = folder_path.name
    images = get_image_files(folder_path)
    if not images:
        return
    
    # Special case: U&I subfolder named "Images"
    if folder_name.lower() == "images" and "u&i" in str(folder_path.parent).lower():
        folder_name = "U&I"
    
    existing = find_existing_project(existing_projects, folder_name)
    
    if existing:
        project_id = existing["id"]
        is_new = False
        if project_id in updated_ids:
            return
    else:
        project_id = generate_id(folder_name)
        existing_ids = {p["id"] for p in existing_projects + new_projects}
        base_id = project_id
        counter = 1
        while project_id in existing_ids:
            project_id = f"{base_id}-{counter}"
            counter += 1
        is_new = True
    
    dest_folder = DEST_BASE / project_id
    dest_folder.mkdir(parents=True, exist_ok=True)
    
    primary = pick_best_image(images)
    primary_name = sanitize_filename(primary.name)
    primary_dest = dest_folder / primary_name
    shutil.copy2(primary, primary_dest)
    
    additional = []
    for img in images:
        if img == primary:
            continue
        img_name = sanitize_filename(img.name)
        img_dest = dest_folder / img_name
        shutil.copy2(img, img_dest)
        additional.append(f"/media/projects/{project_id}/{img_name}")
    
    image_url = f"/media/projects/{project_id}/{primary_name}"
    
    if is_new:
        project_type = infer_project_type(folder_name)
        space = infer_space(folder_name, project_type)
        location = infer_location(folder_name)
        
        new_project = {
            "id": project_id,
            "title": folder_name.strip(),
            "type": project_type,
            "space": space,
            "location": location,
            "image_url": image_url,
            "tags": [],
            "materials": [],
            "styles": [],
            "lighting_types": [],
            "mood": [],
            "colors": [],
            "catalogs": [],
            "description": "",
            "setting": "indoor",
            "spatial_tags": [],
        }
        if additional:
            new_project["additional_images"] = additional
        new_projects.append(new_project)
    else:
        for p in existing_projects:
            if p["id"] == project_id:
                p["image_url"] = image_url
                if additional:
                    p["additional_images"] = additional
                break
        updated_ids.add(project_id)


def process_collection_as_individuals(folder_path, existing_projects, new_projects, updated_ids):
    folder_name = folder_path.name
    images = get_image_files(folder_path)
    
    for idx, img in enumerate(images, 1):
        base_title = f"{folder_name} Installation {idx}"
        project_id = generate_id(base_title)
        existing_ids = {p["id"] for p in existing_projects + new_projects}
        counter = 1
        original_id = project_id
        while project_id in existing_ids or project_id in updated_ids:
            project_id = f"{original_id}-{counter}"
            counter += 1
        
        dest_folder = DEST_BASE / project_id
        dest_folder.mkdir(parents=True, exist_ok=True)
        
        img_name = sanitize_filename(img.name)
        img_dest = dest_folder / img_name
        shutil.copy2(img, img_dest)
        
        image_url = f"/media/projects/{project_id}/{img_name}"
        
        project_type = infer_project_type(folder_name)
        space = infer_space(folder_name, project_type)
        location = infer_location(folder_name)
        
        new_project = {
            "id": project_id,
            "title": base_title,
            "type": project_type,
            "space": space,
            "location": location,
            "image_url": image_url,
            "tags": [],
            "materials": [],
            "styles": [],
            "lighting_types": [],
            "mood": [],
            "colors": [],
            "catalogs": [],
            "description": "",
            "setting": "indoor",
            "spatial_tags": [],
        }
        new_projects.append(new_project)


def main():
    data = load_projects()
    existing_projects = data["projects"]
    new_projects = []
    updated_ids = set()
    
    if DEST_BASE.exists():
        shutil.rmtree(DEST_BASE)
    DEST_BASE.mkdir(parents=True, exist_ok=True)
    
    for folder_name in sorted(os.listdir(SOURCE_BASE)):
        folder_path = SOURCE_BASE / folder_name
        if not folder_path.is_dir():
            continue
        
        if folder_name.lower() in ("2025-2026", "extra"):
            process_collection_as_individuals(folder_path, existing_projects, new_projects, updated_ids)
            continue
        
        subfolders = [d for d in folder_path.iterdir() if d.is_dir()]
        
        if subfolders:
            for subfolder in sorted(subfolders):
                process_folder(subfolder, existing_projects, new_projects, updated_ids)
        else:
            process_folder(folder_path, existing_projects, new_projects, updated_ids)
    
    existing_projects.extend(new_projects)
    save_projects(data)
    
    print(f"Updated {len(updated_ids)} existing projects")
    print(f"Added {len(new_projects)} new projects")
    print(f"Total projects: {len(existing_projects)}")
    print()
    print("NEW PROJECTS:")
    for p in new_projects[:30]:
        print(f"  {p['id']}: {p['title']} ({p['type']}, {p['location']})")
    if len(new_projects) > 30:
        print(f"  ... and {len(new_projects) - 30} more")
    print()
    print("UPDATED PROJECTS:")
    for pid in sorted(updated_ids):
        print(f"  {pid}")


if __name__ == "__main__":
    main()
