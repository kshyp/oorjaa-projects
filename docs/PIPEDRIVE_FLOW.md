# Pipedrive CRM Integration — Full Flow

**Last updated:** 2026-05-26

This document describes how the Oorjaa WhatsApp AI Concierge syncs lead data to Pipedrive CRM as **Leads** (not Deals).

---

## 1. Overview

The bot does **not** create a Pipedrive entry for every WhatsApp conversation. It only syncs when a lead is warm enough to be handed off to a human — what we call an **escalation**.

```
WhatsApp Message → State Machine → Detects Escalation → sync_to_pipedrive()
                                                    → pipedrive_client.sync_deal()
                                                    → Find/Create Person
                                                    → Find/Create or Update Lead
                                                    → Append Note
                                                    → Attach Conversation File
```

---

## 2. What We Created in Pipedrive

We did **not** use Pipedrive's default "Sales Pipeline." Instead, we created a dedicated pipeline, custom stages, and custom deal fields.

### 2.1 Pipeline: "WhatsApp Leads"

Created via `scripts/setup_pipedrive.py`.

| Stage | Order | Purpose |
|-------|-------|---------|
| **New Lead** | 10 | First escalation, low call score (< 40) |
| **Qualified Lead** | 20 | Strong intent, call score ≥ 60 |
| **Warm Lead** | 30 | Moderate intent, call score ≥ 40 |


### 2.2 Custom Deal Fields (15 total)

These fields are attached to the **Deal** object (not the Person).

| Field | Type | Populated From |
|-------|------|----------------|
| **Space Type** | Text | `profile.space_type` or `context.detected_project_type` |
| **Space Subtype** | Text | `profile.space_subtype` |
| **Location** | Text | `profile.location` or `context.detected_location` |
| **Timeline** | Text | `profile.timeline` |
| **Budget Indication** | Text | `profile.budget_indication` |
| **Style Preferences** | Text | Comma-joined `profile.style_preferences` |
| **Material Preferences** | Text | Comma-joined `profile.material_preferences` |
| **Material Avoids** | Text | Comma-joined `profile.material_avoids` |
| **Catalogs Sent** | Text | Comma-joined `context.catalogs_sent` |
| **Persona** | Enum | `profile.persona` — options: luxury, price-sensitive, architect, default |
| **Call Readiness Score** | Number | `context.last_call_score` (0–100) |
| **WhatsApp Phone** | Phone | `profile.phone` or `context.phone` |
| **Conversation Summary** | Text | Auto-generated natural-language summary |
| **Suggested Projects** | Text | Comma-joined `context.suggested_projects` |

### 2.2 Inherited Pipedrive Fields

We also use Pipedrive's built-in lead fields:
- **Title** — auto-generated (see §4)
- **Person** — linked contact (see §3)
- **Owner** — set from `PIPEDRIVE_DEFAULT_OWNER_ID`
- **Source Channel** — set to **CTWA-Bot** (id=63)

---

## 3. Person Deduplication

### What is a "Person"?

In Pipedrive, a **Person** is the native contact object — equivalent to a Contact in Salesforce or HubSpot. It stores:
- Name
- Phone number(s)
- Email
- Organization (optional)
- Linked deals


**Flow:**
1. Search Pipedrive for a Person with this exact phone number
2. If found → reuse that Person (update their name if we now know it)
3. If not found → create a new Person

**Name logic:**
- If we've captured the user's name in chat → use that name
- Otherwise → `"WhatsApp Lead — {phone}"`

**Key point:** One WhatsApp number = one Pipedrive Person. If Sujatha messages today and again in two weeks from the same number, we find the same Person and update her existing deal rather than creating a duplicate.

---

## 4. Deal Title Format

Deal titles are auto-generated to be scannable by the sales team:

```
[Trigger] [Space Type] Name | phone | Location
```

**Examples:**
- `[Pricing] [Residential] Sujatha | +9199XXXXXXXX | Bangalore`
- `[Visit] [Hospitality] Rahul | +9198XXXXXXXX | Mumbai`
- `[Project] [Commercial] Priya | +9176XXXXXXXX | Delhi`

The **phone number is included in the title for uniqueness** — Pipedrive itself deduplicates by Person, but the title helps the sales team instantly identify the source and contact method.

---

## 5. When Does a Pipedrive Entry Get Created?

**Only on human handoff (escalation).** The bot does not create Pipedrive entries for casual browsing or early-stage chats.

### Escalation Triggers

All triggers are in `core/state_machine.py`:

| Trigger | Condition |
|---------|-----------|
| `pricing` | User asks about pricing AND `call_score >= 45` |
| `visit` | User asks about site visit / studio AND `call_score >= 45` |
| `project` | User signals intent to start/buy AND `call_score >= 45` |
| `custom_opportunity` | Architect / hotel / bulk / RFP keywords detected |
| `pricing_reescalation` | User re-engages after handoff with pricing keywords |
| `visit_reescalation` | User re-engages after handoff with visit keywords |
| `project_reescalation` | User re-engages after handoff with buy keywords |
| `llm_escalation` | LLM itself escalates (rare) |
| `llm_error` | Both Claude and Moonshot fail — last-resort fallback |

### Creation Flow

```
Escalation Detected
    → sync_to_pipedrive()
    → pipedrive_client.sync_deal()
        → find_or_create_person(phone)     # Search by phone, create if new
        → find_deals_for_person(person_id)  # Look for existing open deals
        → if deal exists:
            → update_deal()                 # Update fields + stage
            → add_deal_note()               # Append new note
        → if no deal:
            → create_deal()                 # Create new deal
            → add_deal_note()               # Append first note
```

---

## 6. When Does an Entry Get Updated?

**Every re-escalation updates the same open lead.**

If a user was escalated yesterday (pricing) and messages again today (visit), we:
1. Find the same Person by phone
2. Find their most recent **open** lead
3. Update the lead title
4. Append a **new note** with the latest context
5. Attach an updated **conversation transcript file**

The lead title is updated to reflect the latest context, but lead stages are managed by the sales team after conversion.

---

## 7. What Data Gets Sent to Pipedrive?

### 7.1 Full History vs. Summary

| Storage | Location | Contains |
|---------|----------|----------|
| **Full conversation** | Local SQLite (`messages` table) | Every single inbound/outbound message |
| **Summary** | Pipedrive Deal field + Note | Natural-language summary generated by LLM |

**We do NOT send the full chat transcript in the note** (too long). Instead, we attach it as a **file**.

### 7.2 Why Only a Summary?

1. **Pipedrive has a 100-note limit per deal** — raw transcripts would exhaust this quickly
2. **The LLM summary captures intent and preferences** that raw messages don't surface explicitly


### 7.4 The Note Format

Every sync appends a Markdown note to the lead and uploads the full conversation transcript as a file attachment:

```markdown
**WhatsApp Lead Summary**

**Trigger:** pricing

**Preferences:**
- Space: Residential | Living Room
- Location: Bangalore
- Timeline: 2-3 months
- Budget: moderate
- Style: organic, warm
- Materials liked: banana fibre paper, natural fibre
- Materials avoided: metal, industrial

**Catalogs sent:**
- Fibre Fables

**Conversation summary:** Sujatha is looking for pendant lights for her living room in Bangalore. She prefers organic materials and a warm mood. Budget is moderate. Timeline is 2-3 months.

**Suggested projects to discuss:**
- Restaurant Hanging Pendant, Bangalore

**Persona:** luxury
**Call readiness score:** 62/100
**Projects shown:** yazu-hanging-pendants-bangalore, burma-burma-high-ceiling-bangalore
```

---

## 8. Note Limit Handling

Pipedrive enforces a **100-note maximum per deal**. We handle this gracefully:

```python
def add_deal_note(deal_id: int, note_text: str) -> None:
    result = _api_post("/notes", {"content": note_text, "deal_id": deal_id})
    if result.get("success"):
        logger.info("Added note to deal id=%s", deal_id)
    else:
        err = result.get("error", "")
        if "limit of 100 notes" in str(err).lower():
            logger.warning("Pipedrive note limit reached for deal %s — skipping note", deal_id)
        else:
            logger.error("Pipedrive add note failed: %s", err)
```

If the limit is reached, the deal's custom fields are still updated — only the note is skipped.

---

## 9. Re-escalation Behavior

When a user re-escalates (messages again after already being in `human_handoff`):

1. We **update** the existing open deal (not create a new one)
2. We pass the **full customer profile** so fields aren't wiped blank
3. We append a **new note** documenting the re-engagement
4. The **stage may advance** if the call readiness score increased

This ensures the sales team sees a continuous timeline of interactions rather than scattered duplicate deals.

---

## 10. Summary Table

| Question | Answer |
|----------|--------|
| **What is a Person?** | Pipedrive's native contact object. Deduplicated by WhatsApp phone number. |
| **When is a deal created?** | Only on human handoff (escalation), not on every message. |
| **When is a deal updated?** | On every re-escalation — same open deal gets fresh data. |
| **Full history in Pipedrive?** | No. Only a natural-language summary + structured note. |
| **Where does full history live?** | Local SQLite database (`oorjaa-projects.db`, `messages` table). |
| **What drives deal stage?** | Call readiness score at time of escalation. |
| **Duplicate prevention?** | Phone-number exact match on Person + open-deal filter on Deal. |
| **Note limit?** | 100 notes per deal; gracefully skipped when reached. |
