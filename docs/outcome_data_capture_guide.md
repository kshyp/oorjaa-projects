# How to Capture Outcome Data: Practical Guide

> **Short answer:** Use Pipedrive **custom fields** on Leads (not Labels). Ask your **sales team** to fill them, not the customer.

---

## Why NOT Labels

Pipedrive Labels are just colored tags:
- 🔴 Hot
- 🟡 Warm  
- 🔵 Cold

They can't store:
- ❌ Revenue amounts
- ❌ Dates
- ❌ Text notes
- ❌ Numbers (days to close)
- ❌ Dropdown selections

**Labels = good for quick visual sorting. Bad for structured data.**

---

## The Right Way: Pipedrive Custom Fields on Leads

Pipedrive supports **custom fields on Leads** (not just Deals). This is perfect because your bot already creates Leads, not Deals.

### Recommended Field Setup

| Field Name | Field Type | Who Fills It | When |
|-----------|-----------|--------------|------|
| **Outcome** | Single-option dropdown | Sales team | After first human touch |
| **Revenue (INR)** | Number | Sales team | After deal closes |
| **Human Notes** | Long text | Sales team | After first call |
| **Loss Reason** | Single-option dropdown | Sales team | When lost |
| **Days to Close** | Number | Auto-calculated | After outcome known |
| **Products** | Multi-option dropdown | Sales team | After deal closes |
| **Referral Source** | Person lookup | Sales team | When lead arrives |

### Dropdown Values

**Outcome:**
- `Won` — Deposit paid or project commissioned
- `Lost` — Chose competitor or decided not to proceed
- `Ghost` — Never responded after handoff
- `Disqualified` — Spam, wrong fit, too small
- `Nurture` — Might buy in 6–12 months
- `Open` — Still in pipeline (default)

**Loss Reason:**
- `Price too high`
- `Chose competitor`
- `Project cancelled`
- `Timeline mismatch`
- `Not the right fit`
- `Went with existing supplier`
- `Budget too low`
- `Other`

**Products:**
- `Hanging Pendants`
- `Wall Lights`
- `Floor Lamps`
- `Chandeliers`
- `Ceiling Installations`
- `Table Lamps`
- `Custom Commission`
- `Installation Services`

---

## How to Set This Up in Pipedrive (5 Minutes)

1. Go to **Settings → Custom Fields**
2. Click **Add custom field**
3. Select **Leads** as the object type
4. Create each field above with the right type
5. Drag fields into your Lead detail view so they're visible

**Pro tip:** Make `Outcome` and `Revenue (INR)` required fields. Pipedrive can't enforce this natively, but you can train your team to never close a lead without filling them.

---

## Who Should Fill the Data

### ✅ Sales Team (Best Option)

**Why:** Only humans know what happened after the handoff.

**How to make it easy:**

| Friction | Solution |
|----------|----------|
| "I forget to fill it" | Add it to your post-call ritual: Call → Open Pipedrive → Fill 3 fields → Done |
| "Takes too long" | Cap notes at 2 sentences. Revenue is just a number. 30 seconds total. |
| "I don't know the outcome yet" | Default everything to `Open`. Update when known. |
| "Too many fields" | Start with just **Outcome** + **Revenue**. Add others later. |

**Example post-call ritual (30 seconds):**
1. Open the lead in Pipedrive
2. Set `Outcome` = Won / Lost / Ghost
3. Set `Revenue (INR)` = deal value (if won)
4. Set `Human Notes` = 1 sentence (e.g., "Actually a hotel, 45 lights, ₹18L budget")
5. Done

### ❌ Customer (Bad Idea)

**Why not:**
- Customers don't know if they "closed" or not
- Customers won't tell you they chose a competitor
- Customers won't report their own revenue
- It's awkward: "Hi, thanks for buying. Can you fill out this survey about how much you spent?"

**Exception:** Post-purchase satisfaction surveys are fine, but that's different from sales outcome data.

### ❌ Bot (Impossible)

The bot can't know:
- Whether the human closed the deal
- What the final invoice was
- Why the customer chose someone else
- What the sales rep discovered on the call

---

## The Auto-Sync Approach (Minimal Manual Work)

You can reduce manual work by syncing Pipedrive → PostgreSQL automatically.

### What Syncs Automatically

| Direction | What | How |
|-----------|------|-----|
| Bot → Pipedrive | New lead, conversation transcript, bot context | Already working via `sync_to_pipedrive()` |
| Pipedrive → PostgreSQL | Outcome, revenue, human notes, loss reason | **Add this** |

### Add This Cron Job

```python
# scripts/sync_pipedrive_outcomes.py
# Runs every hour

import psycopg2
from core.pipedrive_client import _api_get

def sync_outcomes():
    # 1. Get all leads from Pipedrive
    leads = _api_get("/leads", {"limit": 500})
    
    # 2. Connect to PostgreSQL
    conn = psycopg2.connect("postgresql://...")
    cur = conn.cursor()
    
    # 3. For each lead with a pipedrive_lead_id in our DB
    for lead in leads["data"]:
        lead_id = lead["id"]
        outcome = lead.get("custom_fields", {}).get("outcome")
        revenue = lead.get("custom_fields", {}).get("revenue_inr")
        notes = lead.get("custom_fields", {}).get("human_notes")
        
        # Update our conversations table
        cur.execute("""
            UPDATE conversations 
            SET context = jsonb_set(
                jsonb_set(
                    jsonb_set(context, '{outcome}', %s),
                    '{revenue_inr}', %s
                ),
                '{human_notes}', %s
            )
            WHERE context->>'pipedrive_lead_id' = %s
        """, (outcome, revenue, notes, lead_id))
    
    conn.commit()
    conn.close()
```

**Result:** Your sales team updates Pipedrive (which they already use). Your database gets the outcome data automatically. Zero double-entry.

---

## Alternative: Airtable / Notion / Google Sheets

If Pipedrive custom fields feel too clunky, use a lightweight tool:

### Airtable Setup (Good for Small Teams)

| Column | Type |
|--------|------|
| Lead Name | Single line text |
| Phone | Phone |
| Bot Summary | Long text (auto-filled) |
| Outcome | Single select |
| Revenue | Currency |
| Human Notes | Long text |
| Loss Reason | Single select |
| Days to Close | Number (formula) |

**Pros:** Beautiful, fast, formula support  
**Cons:** Disconnected from Pipedrive, requires manual copy-paste or Zapier integration

### When to Use What

| Team Size | Best Tool |
|-----------|-----------|
| 1–2 people | Pipedrive custom fields (simple, already there) |
| 3–5 people | Pipedrive + Airtable sync via Zapier |
| 5+ people | Pipedrive custom fields + auto-sync to PostgreSQL |

---

## The 30-Day Sprint to Capture Everything

### Week 1: Setup
- [ ] Create `Outcome` dropdown in Pipedrive Leads
- [ ] Create `Revenue (INR)` number field
- [ ] Create `Human Notes` text field
- [ ] Train sales team: "After every first call, fill these 3 fields"

### Week 2: Habit
- [ ] Review Pipedrive daily. Nudge team if fields are empty.
- [ ] Add `Loss Reason` dropdown
- [ ] Add `Products` multi-select

### Week 3: Automation
- [ ] Build cron job to sync Pipedrive → PostgreSQL
- [ ] Add `days_to_close` auto-calculation in PostgreSQL

### Week 4: Validation
- [ ] Run report: "How many leads have Outcome filled?" Target: 80%+
- [ ] Run report: "What's our average deal size?" Now you know.

---

## What Gaurav Rai (Your Sales Owner) Should Do

Since Gaurav is the lead owner in Pipedrive, make him the data champion:

1. **Morning ritual (5 min):** Open Pipedrive → Filter by "Outcome = Empty" → Fill 3 fields for yesterday's calls
2. **Weekly ritual (15 min):** Review all `Open` leads older than 7 days. Mark as Won/Lost/Ghost.
3. **Monthly ritual (30 min):** Export data. Calculate: close rate, avg revenue, top loss reasons.

**If Gaurav does this for 30 days, you'll have 100+ leads with outcome data.** That's enough to start seeing patterns.

---

## Summary

| Question | Answer |
|----------|--------|
| Labels or custom fields? | **Custom fields** |
| Who fills the data? | **Sales team**, not customers |
| How to make it easy? | **3 fields, 30 seconds, post-call ritual** |
| How to avoid double entry? | **Auto-sync Pipedrive → PostgreSQL** |
| Start with what? | **Outcome + Revenue + Human Notes** |
| Timeline to actionable data? | **30 days** |

---

## One More Thing: The "Voice Note" Shortcut

If your sales team hates typing, let them send a 30-second WhatsApp voice note to a dedicated number after every call. Use Whisper (OpenAI) to transcribe it, extract outcome/revenue/notes, and auto-populate Pipedrive.

**Effort:** Medium (1 day to build)  
**Result:** Zero typing for sales team. 100% compliance.
