#!/usr/bin/env python3
"""Remove obsolete custom fields from Pipedrive deals.

Usage:
    source /home/azureuser/oorjaa-concierge/venv/bin/activate
    python scripts/remove_pipedrive_fields.py
"""

import os
import sys
from pathlib import Path

import requests

API_TOKEN = None
BASE_URL = "https://api.pipedrive.com/v1"

# Fields to remove
FIELDS_TO_REMOVE = ["Projects Liked", "Projects Disliked"]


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


def api_delete(endpoint):
    url = f"{BASE_URL}{endpoint}"
    resp = requests.delete(url, params={"api_token": API_TOKEN}, timeout=30)
    return resp.json()


def main():
    load_token()
    print("\n=== REMOVING FIELDS ===\n")

    # Fetch all deal fields
    fields = api_get("/dealFields")
    if not fields.get("success"):
        print(f"ERROR fetching fields: {fields.get('error')}")
        sys.exit(1)

    existing = {f["name"]: f for f in (fields.get("data") or [])}

    for name in FIELDS_TO_REMOVE:
        if name not in existing:
            print(f"  SKIPPED: '{name}' not found (may already be removed)")
            continue

        field_id = existing[name]["id"]
        result = api_delete(f"/dealFields/{field_id}")
        if result.get("success"):
            print(f"  DELETED: '{name}' (id={field_id})")
        else:
            err = result.get("error", "")
            if "Forbidden" in str(err) or "Access denied" in str(err):
                print(f"  PERMISSION DENIED: Cannot delete '{name}' — ask a Pipedrive admin to remove it manually")
            else:
                print(f"  ERROR deleting '{name}': {err}")

    print("\n=== DONE ===")
    print("If any fields could not be deleted due to permissions, ask an admin to remove them:")
    print("  Settings → Data fields → Deal fields → Find the field → Delete")


if __name__ == "__main__":
    main()
