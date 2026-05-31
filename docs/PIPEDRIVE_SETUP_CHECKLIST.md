# Pipedrive Integration — Setup Checklist for Oorjaa

This is what we need from you to connect the WhatsApp bot to your Pipedrive CRM. Most of this takes 15–20 minutes.

---

## Phase 1: Access (5 minutes)

### 1. API Token

**We need:** Your Pipedrive API token so the bot can create deals and contacts.

**How to get it:**
1. Log into Pipedrive
2. Go to **Personal Preferences** (click your avatar → Settings)
3. Click **API** on the left sidebar
4. Copy the token under **Your personal API token**
5. Send it to us securely (WhatsApp or email is fine — rotate it after the project if you want)

> **Important:** Anyone with this token can access your Pipedrive data. Treat it like a password. We store it encrypted in `.env` and never log it.

---

## Phase 2: Pipeline & Stages (10 minutes)

### 2. Pipeline Setup

**We need:** A dedicated pipeline for WhatsApp leads OR permission to use an existing one.

**Option A: Create a new pipeline (recommended)**

Create a pipeline called **"WhatsApp Leads"** with these stages:

| Stage Name | Purpose |
|-----------|---------|
| **New Lead** | Bot just started talking to them |
| **Qualified Lead** | Call-ready: space, budget, timeline known |
| **Warm Lead** | Interested but not ready to call yet |
| **Design Consultation Scheduled** | Your team booked a call (optional) |
| **Proposal Sent** | Formal proposal delivered (optional) |

**How to create:** Settings → Pipelines → Add pipeline

**Option B: Use existing pipeline**

Tell us which existing pipeline and stage to put new WhatsApp leads into.

---

### 3. Pipeline ID and Stage IDs

**We need:** The numeric IDs for your pipeline and each stage.

**How to get them:**

```bash
# Replace YOUR_TOKEN with your actual API token
curl "https://api.pipedrive.com/v1/pipelines?api_token=YOUR_TOKEN"
```

Find your pipeline and note its `id`.

Then get the stages:

```bash
curl "https://api.pipedrive.com/v1/stages?api_token=YOUR_TOKEN&pipeline_id=YOUR_PIPELINE_ID"
```

Note each stage's `id` and `name`. Send us the list.

**Example of what to send us:**
```
Pipeline: WhatsApp Leads (id: 3)
Stages:
  - New Lead (id: 10)
  - Qualified Lead (id: 11)
  - Warm Lead (id: 12)
  - Design Consultation Scheduled (id: 13)
  - Proposal Sent (id: 14)
```

---

## Phase 3: Deal Ownership (2 minutes)

### 4. Default Owner (User ID)

**We need:** The Pipedrive user ID of whoever should own new WhatsApp deals by default.

**How to get it:**

```bash
curl "https://api.pipedrive.com/v1/users?api_token=YOUR_TOKEN"
```

Find the user and note their `id`.

**Example:**
```
Default owner: Rahul Sharma (id: 12345678)
```

This person will be auto-assigned to every new deal and will get Pipedrive notifications immediately.

---

## Phase 4: Custom Fields (10 minutes)

### 5. Custom Deal Fields

**We need:** Custom fields created in Pipedrive so the bot can store rich lead data (preferences, project likes, call score, etc.).

**Create these fields in Pipedrive:**

Go to **Settings → Data Fields → Deal Fields → Add field**

| Field Name | Type | Purpose |
|-----------|------|---------|
| `Space Type` | Single option | Residential / Commercial / Hospitality / Retail |
| `Space Subtype` | Text | Villa, Restaurant, Office, Hotel, etc. |
| `Location` | Text | Bangalore, Mumbai, Goa, etc. |
| `Timeline` | Text | Immediate, 3 months, 6+ months |
| `Budget Indication` | Text | Flexible, 2-5L, 5-10L, etc. |
| `Style Preferences` | Text | organic, minimal, industrial, etc. |
| `Material Preferences` | Text | handmade paper, cork, metal, etc. |
| `Material Avoids` | Text | metal, industrial, etc. |
| `Projects Liked` | Text | yazu, ttk-villa, etc. |
| `Projects Disliked` | Text | (rare, but tracked) |
| `Catalogs Sent` | Text | paper, wild, oxide, etc. |
| `Persona` | Single option | luxury / price-sensitive / architect / default |
| `Call Readiness Score` | Number | 0–100 |
| `WhatsApp Phone` | Phone | The client's phone number |
| `Conversation Summary` | Long text | Auto-generated summary of the chat |
| `Suggested Projects` | Text | Top 3 projects the sales rep should discuss |

**After creating, get the field keys:**

```bash
curl "https://api.pipedrive.com/v1/dealFields?api_token=YOUR_TOKEN"
```

Each field has a `key` (like `abc123def456`). Send us the field names and keys.

> **Tip:** If this feels like too much setup, we can start with just 5–6 essential fields (Space Type, Location, Timeline, Persona, Call Score, Conversation Summary) and add the rest later.

---

## Phase 5: Notifications (5 minutes)

### 6. Enable Notifications for the Sales Team

**We need:** Your sales team to enable Pipedrive notifications so they get alerted instantly when the bot creates a deal.

**Each team member should do this:**

1. Go to **Personal Preferences → Notifications**
2. Enable:
   - ✅ **"A deal is assigned to me"** (Email + Push)
   - ✅ **"A new note is added to a deal I'm following"** (Email)
   - ✅ **"A deal I'm following is updated"** (Push)
3. Install the **Pipedrive mobile app** (iOS/Android) for real-time push notifications

**Optional but recommended:**

Go to **Settings → Workflow Automation → Add Workflow:**

- **Trigger:** Deal is created → Pipeline = WhatsApp Leads → Stage = Qualified Lead
- **Action:** Send email to `sales-team@oorjaa.com`
- **Subject:** `New call-ready lead: {deal_title}`
- **Body:** `{deal_title} | Score: {call_readiness_score} | Phone: {whatsapp_phone}`

This gives you a backup notification channel (email) beyond Pipedrive's in-app alerts.

---

## Summary — What to Send Us

Copy-paste this and fill it in:

```
=== PIPEDRIVE SETUP DETAILS ===

API Token: [paste token here]

Pipeline:
  Name: [WhatsApp Leads or existing]
  ID: [number]

Stages:
  - New Lead: [id]
  - Qualified Lead: [id]
  - Warm Lead: [id]
  - Design Consultation Scheduled: [id]
  - Proposal Sent: [id]

Default Deal Owner:
  Name: [name]
  User ID: [number]

Custom Fields (optional — can start with essentials):
  [field name]: [field key]
  ...
```

---

## What We Handle

Once you send us the above, we do everything else:

- ✅ Build `core/pipedrive_client.py`
- ✅ Integrate into the state machine (auto-create deal on handoff)
- ✅ Handle deduplication (same phone = update existing deal, don't create duplicate)
- ✅ Error handling & retry logic
- ✅ Test end-to-end before go-live

**Time from receiving your details to working integration: ~2 hours.**
