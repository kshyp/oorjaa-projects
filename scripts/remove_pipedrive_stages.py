#!/usr/bin/env python3
"""Remove obsolete stages from the WhatsApp Leads pipeline.

Usage:
    source /home/azureuser/oorjaa-concierge/venv/bin/activate
    python scripts/remove_pipedrive_stages.py
"""

import os
import sys
from pathlib import Path

import requests

API_TOKEN = None
BASE_URL = "https://api.pipedrive.com/v1"

STAGES_TO_REMOVE = ["Design Consultation Scheduled", "Proposal Sent"]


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


def find_pipeline():
    pipelines = api_get("/pipelines")
    for p in pipelines.get("data", []):
        if p["name"] == "WhatsApp Leads":
            return p["id"]
    print("ERROR: 'WhatsApp Leads' pipeline not found")
    sys.exit(1)


def main():
    load_token()
    print("\n=== REMOVING STAGES ===\n")

    pipeline_id = find_pipeline()
    print(f"Found pipeline: WhatsApp Leads (id={pipeline_id})")
    print()

    stages = api_get("/stages", {"pipeline_id": pipeline_id})
    existing = {s["name"]: s for s in (stages.get("data") or [])}

    for name in STAGES_TO_REMOVE:
        if name not in existing:
            print(f"  SKIPPED: '{name}' not found (may already be removed)")
            continue

        stage_id = existing[name]["id"]
        print(f"  Deleting '{name}' (id={stage_id})...")
        result = api_delete(f"/stages/{stage_id}")
        if result.get("success"):
            print(f"  DELETED: '{name}' (id={stage_id})")
        else:
            err = result.get("error", "")
            if "Forbidden" in str(err) or "Access denied" in str(err):
                print(f"  PERMISSION DENIED: Cannot delete '{name}' — ask a Pipedrive admin")
            else:
                print(f"  ERROR deleting '{name}': {err}")

    print("\n=== DONE ===")
    print("\nRemaining stages in 'WhatsApp Leads' pipeline:")
    stages = api_get("/stages", {"pipeline_id": pipeline_id})
    for s in sorted(stages.get("data", []), key=lambda x: x.get("order_nr", 0)):
        print(f"  - {s['name']} (id={s['id']})")


if __name__ == "__main__":
    main()
