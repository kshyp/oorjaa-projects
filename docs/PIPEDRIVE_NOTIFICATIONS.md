# Pipedrive Native Notifications — Implementation Guide

**Principle:** Pipedrive already has built-in real-time notifications. We don't build notification infrastructure — we just create deals correctly so Pipedrive alerts the sales team automatically.

---

## How It Works (Zero Custom Code)

```
Bot creates deal via Pipedrive API
    │
    ▼
Pipedrive detects: new deal in "Qualified Lead" stage
    │
    ├─ In-app notification ──→ Sales rep sees red badge instantly
    ├─ Push notification ────→ Mobile app buzzes
    ├─ Email alert ──────────→ Inbox within seconds
    └─ Slack message ────────→ #new-leads channel (via workflow automation)
```

**No custom notification code. No webhooks from our side. No SMTP. No push server.**

---

## Step 1: Pipedrive Setup (One-Time Admin Config)

### 1.1 Create the Pipeline

**Pipeline name:** `WhatsApp Leads`

**Stages:**

| Stage | ID ( you'll need this) | Purpose |
|-------|------------------------|---------|
| `New Lead` | (get from API) | Entry point — all new WhatsApp conversations |
| `Qualified Lead` | (get from API) | Call-ready handoff from bot |
| `Warm Lead` | (get from API) | Partial qualification — needs nurture |
| `Design Consultation Scheduled` | (get from API) | Sales team booked a call |
| `Proposal Sent` | (get from API) | Formal proposal delivered |


**How to get stage IDs:**
```bash
curl "https://api.pipedrive.com/v1/stages?api_token=YOUR_TOKEN&pipeline_id=YOUR_PIPELINE_ID"
```

### 1.2 Configure User Notifications

**Per sales team member:**

1. Go to **Pipedrive Settings → Notifications**
2. Enable:
   - ✅ "A deal is assigned to me" (email + push)
   - ✅ "A deal I'm following is updated" (email + push)
   - ✅ "A new note is added to a deal I'm following" (email)
3. Install **Pipedrive mobile app** (iOS/Android) for real-time push

**Result:** When the bot creates a deal and assigns it to them, they get notified within seconds — well under the 60-second target.

### 1.3 Enable Workflow Automation (Optional — Slack/Email)

**Pipedrive Settings → Workflow Automation → Add Workflow:**

**Trigger:** `Deal is created` AND `Pipeline = WhatsApp Leads` AND `Stage = Qualified Lead`

**Actions:**
1. `Send email` to `sales-team@oorjaa.com`:
   - Subject: `🔥 New Call-Ready Lead: {deal_title}`
   - Body: `{deal_title} | Score: {call_readiness_score}/100 | Phone: {phone}`
2. `Send Slack message` to `#new-leads`:
   - `New WhatsApp lead: {deal_title} (Score: {score}) — {pipedrive_deal_url}`

**Result:** Team gets Slack + email immediately. No code required.

---

## Step 2: Bot Integration (What We Build)

### 2.1 Deal Creation on Handoff

When `process_message()` triggers `human_handoff`, call Pipedrive:

```python
# core/pipedrive_client.py
import requests
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

PIPEDRIVE_API_TOKEN = config.PIPEDRIVE_API_TOKEN
PIPEDRIVE_BASE_URL = "https://api.pipedrive.com/v1"
DEFAULT_OWNER_ID = config.PIPEDRIVE_DEFAULT_OWNER_ID  # sales team lead
PIPELINE_ID = config.PIPEDRIVE_PIPELINE_ID
STAGE_IDS = {
    "new_lead": config.PIPEDRIVE_STAGE_NEW_LEAD,
    "qualified": config.PIPEDRIVE_STAGE_QUALIFIED,
    "warm": config.PIPEDRIVE_STAGE_WARM,
}

def create_deal_from_conversation(phone: str, profile: dict, context: dict) -> dict | None:
    """Create a Pipedrive deal from a qualified WhatsApp conversation.
    Returns the created deal or None on failure."""
    
    # 1. Search for existing person by phone (deduplication)
    person = find_or_create_person(phone, profile)
    
    # 2. Determine stage based on qualification
    call_score = compute_call_readiness(profile, context)
    if call_score >= 60:
        stage_id = STAGE_IDS["qualified"]
        title_prefix = "[Call-Ready]"
    elif call_score >= 40:
        stage_id = STAGE_IDS["warm"]
        title_prefix = "[Warm Lead]"
    else:
        stage_id = STAGE_IDS["new_lead"]
        title_prefix = "[New Lead]"
    
    space_type = profile.get("space_type", "Unknown")
    location = profile.get("location", "Unknown")
    name = profile.get("name", phone)
    
    deal_title = f"{title_prefix} [{space_type}] {name} — {location}"
    
    # 3. Create deal
    deal_data = {
        "title": deal_title,
        "person_id": person["id"],
        "pipeline_id": PIPELINE_ID,
        "stage_id": stage_id,
        "user_id": DEFAULT_OWNER_ID,  # ← THIS triggers the notification
        "value": profile.get("budget_indication", ""),
        "expected_close_date": estimate_close_date(profile.get("timeline", "")),
        "custom_fields": {
            # All preference fields
        },
    }
    
    resp = requests.post(
        f"{PIPEDRIVE_BASE_URL}/deals",
        params={"api_token": PIPEDRIVE_API_TOKEN},
        json=deal_data,
        timeout=30,
    )
    
    if resp.status_code == 201:
        deal = resp.json()["data"]
        logger.info("Pipedrive deal created: %s (id=%s)", deal_title, deal["id"])
        
        # 4. Add note with full conversation context
        add_deal_note(deal["id"], build_conversation_note(profile, context))
        
        return deal
    else:
        logger.error("Pipedrive deal creation failed: %s %s", resp.status_code, resp.text)
        return None


def find_or_create_person(phone: str, profile: dict) -> dict:
    """Search Pipedrive by phone. Create if not found."""
    search_resp = requests.get(
        f"{PIPEDRIVE_BASE_URL}/persons/search",
        params={
            "api_token": PIPRIVE_API_TOKEN,
            "term": phone,
            "fields": "phone",
            "exact_match": 1,
        },
        timeout=10,
    )
    
    if search_resp.status_code == 200:
        results = search_resp.json()["data"]["items"]
        if results:
            return results[0]["item"]
    
    # Create new person
    person_data = {
        "name": profile.get("name", phone),
        "phone": [{"value": phone, "primary": True, "label": "WhatsApp"}],
    }
    create_resp = requests.post(
        f"{PIPEDRIVE_BASE_URL}/persons",
        params={"api_token": PIPEDRIVE_API_TOKEN},
        json=person_data,
        timeout=10,
    )
    return create_resp.json()["data"]


def add_deal_note(deal_id: int, note_text: str) -> None:
    """Add a note to the deal with conversation context."""
    requests.post(
        f"{PIPEDRIVE_BASE_URL}/notes",
        params={"api_token": PIPEDRIVE_API_TOKEN},
        json={
            "content": note_text,
            "deal_id": deal_id,
        },
        timeout=10,
    )


def build_conversation_note(profile: dict, context: dict) -> str:
    """Build a rich note for the sales team."""
    return f"""**WhatsApp Lead Summary**

**Preferences:**
- Space: {profile.get('space_type', 'Unknown')} | {profile.get('space_subtype', '')}
- Location: {profile.get('location', 'Unknown')}
- Timeline: {profile.get('timeline', 'Unknown')}
- Budget: {profile.get('budget_indication', 'Unknown')}
- Style: {', '.join(profile.get('style_preferences', []))}
- Materials liked: {', '.join(profile.get('material_preferences', []))}
- Materials avoided: {', '.join(profile.get('material_avoids', []))}

**Projects they liked:**
{chr(10).join('- ' + p for p in profile.get('projects_liked', []))}

**Catalogs sent:**
{chr(10).join('- ' + c for c in context.get('catalogs_sent', []))}

**Conversation summary:**
{profile.get('conversation_summary', 'N/A')}

**Suggested projects to discuss:**
{chr(10).join('- ' + p for p in context.get('suggested_projects', []))}

**Persona:** {profile.get('persona', 'default')}
**Call readiness score:** {context.get('call_readiness_score', 0)}/100
"""
```

### 2.2 Call-Readiness Scoring

```python
# core/lead_scoring.py

def compute_call_readiness(profile: dict, context: dict) -> int:
    """Score 0-100. >=60 = call-ready, 40-59 = warm, <40 = nurture."""
    score = 0
    
    # Information completeness (30% = 30 points)
    fields = ["space_type", "location", "timeline", "budget_indication", 
              "style_preferences", "material_preferences"]
    known = sum(1 for f in fields if profile.get(f))
    score += (known / len(fields)) * 30
    
    # Engagement depth (25% = 25 points)
    viewed = len(context.get("last_projects_shown", []))
    liked = len(profile.get("projects_liked", []))
    messages = context.get("contact_count", 0)
    engagement = min((viewed * 2 + liked * 5 + messages * 1), 25)
    score += engagement
    
    # Timeline urgency (20% = 20 points)
    timeline = profile.get("timeline", "").lower()
    if "immediate" in timeline or "now" in timeline:
        score += 20
    elif "3" in timeline or "three" in timeline:
        score += 15
    elif "6" in timeline or "six" in timeline:
        score += 10
    else:
        score += 5
    
    # Persona match (15% = 15 points)
    persona = profile.get("persona", "")
    if persona in ("luxury", "architect"):
        score += 15
    elif persona == "price_sensitive":
        score += 5
    else:
        score += 10
    
    # Conversation stage (10% = 10 points)
    stage = context.get("stage", "welcomed")
    stage_scores = {
        "welcomed": 0,
        "discovering_project": 2,
        "space_assessment": 4,
        "design_exploration": 6,
        "portfolio_shown": 8,
        "proposal_requested": 10,
        "site_visit_scheduled": 10,
    }
    score += stage_scores.get(stage, 0)
    
    return min(int(score), 100)
```

---

## Step 3: State Machine Integration

In `core/state_machine.py`, on `human_handoff`:

```python
def process_message(state, user_text, base_url=""):
    # ... existing logic ...
    
    if actions.get("action") == "escalate_human":
        new_stage = "human_handoff"
        
        # Compute call readiness
        profile = db.get_customer_profile(conversation_id) or {}
        call_score = lead_scoring.compute_call_readiness(profile, context)
        context["call_readiness_score"] = call_score
        
        # Create Pipedrive deal (async, non-blocking)
        if config.PIPEDRIVE_API_TOKEN:
            threading.Thread(
                target=pipedrive_client.create_deal_from_conversation,
                args=(state["phone"], profile, context),
                daemon=True,
            ).start()
        
        # Return handoff message to client
        return {
            "response": get_handoff_message(actions.get("reason", ""), new_persona),
            "action": "escalate_human",
        }
```

**Key point:** Pipedrive deal creation is **fire-and-forget** in a background thread. The client gets their handoff message instantly. The sales team gets notified by Pipedrive within seconds.

---

## Step 4: Configuration

Add to `.env`:

```bash
# Pipedrive
PIPEDRIVE_API_TOKEN=your_api_token_here
PIPEDRIVE_DEFAULT_OWNER_ID=12345678       # Sales team lead user ID
PIPEDRIVE_PIPELINE_ID=1                   # WhatsApp Leads pipeline
PIPEDRIVE_STAGE_NEW_LEAD=10
PIPEDRIVE_STAGE_QUALIFIED=11
PIPEDRIVE_STAGE_WARM=12
```

---

## Step 5: Testing the 60-Second Promise

### Test 1: End-to-End Latency

1. Trigger handoff in test conversation
2. Time the API call:
```python
import time
start = time.time()
deal = pipedrive_client.create_deal_from_conversation(phone, profile, context)
print(f"Deal created in {time.time() - start:.2f}s")
```
**Target:** <5 seconds for deal creation + note addition

### Test 2: Notification Latency

1. Ensure sales rep has Pipedrive mobile app open
2. Create deal via API
3. Time until push notification appears
**Target:** <10 seconds (Pipedrive push is near-instant)

### Test 3: Fallback (Pipedrive Down)

1. Block Pipedrive API (firewall rule or invalid token)
2. Trigger handoff
3. Verify:
   - Client still gets handoff message ✅
   - Error logged ✅
   - Deal queued for retry (optional: implement retry queue)

---

## Summary

| What | Who Builds It | Effort |
|------|--------------|--------|
| Pipedrive pipeline + stages | Oorjaa admin (15 min) | Low |
| User notification settings | Sales team (5 min each) | Low |
| Workflow automation (Slack) | Oorjaa admin (15 min) | Low |
| `core/pipedrive_client.py` | Engineering (2–3 hours) | Medium |
| `core/lead_scoring.py` | Engineering (1 hour) | Low |
| State machine integration | Engineering (30 min) | Low |
| End-to-end testing | Engineering (1 hour) | Low |
| **Total engineering time** | | **~6 hours** |

**The 60-second promise is actually over-engineered.** Pipedrive's native notifications deliver in **<10 seconds** when configured correctly. The bot just needs to create the deal properly.
