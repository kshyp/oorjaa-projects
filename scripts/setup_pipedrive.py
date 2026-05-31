#!/usr/bin/env python3
"""
One-click Pipedrive setup for the Oorjaa WhatsApp concierge.

Creates:
- WhatsApp Leads pipeline
- Stages (New Lead → Closed Won/Lost)
- Custom deal fields for preference capture
- Prints all IDs needed for .env config

Usage:
    source venv/bin/activate
    python scripts/setup_pipedrive.py

Requires PIPEDRIVE_API_TOKEN in .env
"""

import json
import os
import sys
from pathlib import Path

import requests

API_TOKEN = None
BASE_URL = "https://api.pipedrive.com/v1"


def load_token():
    global API_TOKEN
    env_path = Path(".env")
    if not env_path.exists():
        print("ERROR: .env file not found")
        sys.exit(1)
    with env_path.open("r", encoding="utf-8") as f:
        for line in f:
            if line.startswith("PIPEDRIVE_API_TOKEN="):
                API_TOKEN = line.strip().split("=", 1)[1].strip().strip('"').strip("'")
                break
    if not API_TOKEN:
        print("ERROR: PIPEDRIVE_API_TOKEN not found in .env")
        sys.exit(1)
    print(f"API token loaded: {API_TOKEN[:12]}...")


def api_get(endpoint, params=None):
    url = f"{BASE_URL}{endpoint}"
    p = params or {}
    p["api_token"] = API_TOKEN
    resp = requests.get(url, params=p, timeout=30)
    return resp.json()


def api_post(endpoint, data):
    url = f"{BASE_URL}{endpoint}"
    resp = requests.post(url, params={"api_token": API_TOKEN}, json=data, timeout=30)
    return resp.json()


def find_or_create_pipeline():
    """Find existing 'WhatsApp Leads' pipeline or create it.
    If creation fails due to permissions, prompt for manual creation."""
    pipelines = api_get("/pipelines")
    for p in pipelines.get("data", []):
        if p["name"] == "WhatsApp Leads":
            print(f"Found existing pipeline: {p['name']} (id={p['id']})")
            return p["id"]

    result = api_post("/pipelines", {"name": "WhatsApp Leads", "active": True, "deal_probability": True})
    if result.get("success"):
        pid = result["data"]["id"]
        print(f"Created pipeline: WhatsApp Leads (id={pid})")
        return pid

    # Permission error — ask user to create manually or provide admin token
    error = result.get("error", "")
    if "Forbidden" in str(error) or "Access denied" in str(error) or result.get("status_code") == 403:
        print("\n" + "=" * 60)
        print("PERMISSION ERROR: This API token cannot create pipelines.")
        print("=" * 60)
        print("\nOptions:")
        print("1. Ask Oorjaa for an ADMIN user's API token")
        print("2. Ask Oorjaa to create a pipeline called 'WhatsApp Leads' manually")
        print("   (Settings → Pipelines → Add pipeline)")
        print("   Then run this script again with the pipeline ID")
        print("\nExisting pipelines you can use:")
        for p in pipelines.get("data", []):
            print(f"   - {p['name']} (id={p['id']})")
        print("\nEnter an existing pipeline ID to use, or press Ctrl+C to exit:")
        try:
            pid = int(input("Pipeline ID: ").strip())
            return pid
        except (ValueError, KeyboardInterrupt, EOFError):
            print("Exiting. Please re-run with a valid pipeline ID or admin token.")
            sys.exit(1)
    else:
        print(f"ERROR creating pipeline: {result}")
        sys.exit(1)


def find_or_create_stages(pipeline_id):
    """Create stages in the pipeline. Skip if they already exist."""
    existing = api_get("/stages", {"pipeline_id": pipeline_id})
    existing_names = {s["name"]: s["id"] for s in (existing.get("data") or [])}

    stage_definitions = [
        ("New Lead", 10),
        ("Qualified Lead", 20),
        ("Warm Lead", 30),
        # Note: "Design Consultation Scheduled" and "Proposal Sent" are not created
        # by this script. The sales team can create them manually in Pipedrive if needed.

    ]

    stage_ids = {}
    permission_error_shown = False
    for name, order in stage_definitions:
        if name in existing_names:
            stage_ids[name] = existing_names[name]
            print(f"  Found stage: {name} (id={existing_names[name]})")
            continue

        result = api_post("/stages", {
            "name": name,
            "pipeline_id": pipeline_id,
            "order_nr": order,
        })
        if result.get("success"):
            sid = result["data"]["id"]
            stage_ids[name] = sid
            print(f"  Created stage: {name} (id={sid})")
        else:
            err = result.get("error", "")
            if ("Forbidden" in str(err) or "Access denied" in str(err)) and not permission_error_shown:
                print(f"  SKIPPED: Cannot create stages (permission denied).")
                print(f"           Ask an admin to create stage '{name}' in pipeline {pipeline_id}")
                permission_error_shown = True
            else:
                print(f"  ERROR creating stage '{name}': {err}")

    return stage_ids


def find_or_create_custom_fields():
    """Create custom deal fields. Skip if they already exist."""
    fields = api_get("/dealFields")
    existing = {f["name"]: f for f in (fields.get("data") or [])}

    field_definitions = [
        {"name": "Space Type", "field_type": "varchar", "options": None},
        {"name": "Space Subtype", "field_type": "varchar", "options": None},
        {"name": "Location", "field_type": "varchar", "options": None},
        {"name": "Timeline", "field_type": "varchar", "options": None},
        {"name": "Budget Indication", "field_type": "varchar", "options": None},
        {"name": "Style Preferences", "field_type": "varchar", "options": None},
        {"name": "Material Preferences", "field_type": "varchar", "options": None},
        {"name": "Material Avoids", "field_type": "varchar", "options": None},
        {"name": "Catalogs Sent", "field_type": "varchar", "options": None},
        {"name": "Persona", "field_type": "enum", "options": [
            {"label": "luxury", "color": "green"},
            {"label": "price-sensitive", "color": "red"},
            {"label": "architect", "color": "blue"},
            {"label": "default", "color": "yellow"},
        ]},
        {"name": "Call Readiness Score", "field_type": "double", "options": None},
        {"name": "WhatsApp Phone", "field_type": "phone", "options": None},
        {"name": "Conversation Summary", "field_type": "varchar", "options": None},
        {"name": "Suggested Projects", "field_type": "varchar", "options": None},
    ]

    field_keys = {}
    permission_error_shown = False
    for fd in field_definitions:
        name = fd["name"]
        if name in existing:
            field_keys[name] = existing[name]["key"]
            print(f"  Found field: {name} (key={existing[name]['key']})")
            continue

        payload = {"name": name, "field_type": fd["field_type"]}
        if fd["options"]:
            payload["options"] = fd["options"]

        result = api_post("/dealFields", payload)
        if result.get("success"):
            key = result["data"]["key"]
            field_keys[name] = key
            print(f"  Created field: {name} (key={key})")
        else:
            err = result.get("error", "")
            if ("Forbidden" in str(err) or "Access denied" in str(err)) and not permission_error_shown:
                print(f"  SKIPPED: Cannot create custom fields (permission denied).")
                print(f"           Ask an admin to create field '{name}' or use an admin API token.")
                permission_error_shown = True
            elif "already exists" in str(err).lower() or "name must be unique" in str(err).lower():
                print(f"  SKIPPED: Field '{name}' already exists (may be in another category)")
            else:
                print(f"  ERROR creating field '{name}': {err}")

    return field_keys


def list_users():
    """Print all users so they can pick a default owner."""
    users = api_get("/users")
    print("\n=== PIPEDRIVE USERS ===")
    for u in users.get("data", []):
        print(f"  {u['name']} (id={u['id']}, email={u.get('email', 'N/A')})")
    print("\nPick one User ID as the default deal owner and add it to .env")


def main():
    load_token()
    print("\n=== SETUP STARTED ===\n")

    # 1. Pipeline
    print("1. Pipeline:")
    pipeline_id = find_or_create_pipeline()

    # 2. Stages
    print("\n2. Stages:")
    stage_ids = find_or_create_stages(pipeline_id)

    # 3. Custom fields
    print("\n3. Custom fields:")
    field_keys = find_or_create_custom_fields()

    # 4. Users
    list_users()

    # 5. Print config
    print("\n=== ADD THIS TO YOUR .env ===")
    print(f"PIPEDRIVE_PIPELINE_ID={pipeline_id}")
    print(f"PIPEDRIVE_STAGE_NEW_LEAD={stage_ids.get('New Lead', '')}")
    print(f"PIPEDRIVE_STAGE_QUALIFIED={stage_ids.get('Qualified Lead', '')}")
    print(f"PIPEDRIVE_STAGE_WARM={stage_ids.get('Warm Lead', '')}")
    # Note: Consultation and Proposal stages are managed manually by the sales team.

    print(f"# PIPEDRIVE_DEFAULT_OWNER_ID= <-- pick from user list above")
    print("# Note: Closed Won / Closed Lost stages are managed manually by the sales team")
    print("\n=== CUSTOM FIELD KEYS (for code reference) ===")
    for name, key in field_keys.items():
        print(f"  {name}: {key}")

    print("\n=== DONE ===")
    print("Copy the .env lines above and ask Oorjaa which User ID should own new deals.")


if __name__ == "__main__":
    main()
