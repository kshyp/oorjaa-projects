# Scope of Work: Oorjaa Digital Concierge — Pilot Phase

**Version:** 1.0  
**Date:** 2026-05-10  
**Status:** Draft for stakeholder review  

---

## 1. Executive Summary

This document defines the scope, architecture, and success criteria for the **Oorjaa Digital Concierge Pilot** — a WhatsApp-based AI sales concierge that captures leads from Meta ads, nurtures them through a structured design conversation, qualifies intent, and hands off call-ready leads to the Oorjaa studio team via Pipedrive CRM.

**The pilot hypothesis:** A memory-powered, vision-enriched AI concierge can pre-qualify leads, enrich them with preference data, and deliver them to the sales team in a "call-ready" state — reducing friction for both clients and the studio team.

---

## 2. Pilot Objectives

| Objective | Success Criteria |
|-----------|-----------------|
| **Capture qualified leads** from Meta ad clicks | ≥100 WhatsApp conversations initiated in 30 days |
| **Qualify intent** through structured conversation | ≥60% of conversations reach `portfolio_shown` or deeper stage |
| **Enrich lead data** with preferences | 100% of handoffs include material preferences, space type, timeline, budget indication |
| **Achieve call-ready handoffs** | ≥30% of conversations reach `human_handoff` stage |
| **Reduce sales team friction** | Pipedrive deals auto-created with full conversation context, preference summary, and suggested project references |
| **Maintain human-like quality** | <5% opt-out rate, ≥70% positive sentiment in client responses |

---

## 3. Scope

### 3.1 In Scope

#### A. Meta Ads → Click-to-WhatsApp (CTWA)
- Meta Ads campaign setup with Click-to-WhatsApp CTA
- WhatsApp pre-filled welcome message triggered by ad click
- Phone number validation and conversation initialization

#### B. AI Conversation Engine (Existing — Enhanced)
- **WhatsApp webhook handler** (existing): receive, parse, respond
- **State machine** (existing): 12-stage conversation flow
- **Memory engine** (existing): customer profiles, session summaries, project interactions
- **Semantic search** (existing): 94 vision-enriched projects + 10 catalogs
- **Brand voice enforcement** (existing): warm, unhurried, materially honest
- **Persona detection** (existing): luxury / price-sensitive / architect
- **Image sending** (existing): auto-send relevant project images, proactive safety net
- **Catalog sharing** (existing): PDF send on explicit request or browse-mode detection

#### C. Intent Capture & Template Filling
- **7-question design backbone** (existing, refined for pilot):
  1. Space type and location
  2. Usage and mood
  3. Scale and ceiling height
  4. Construction stage and timeline
  5. Aesthetic direction and material preferences
  6. Budget indication (range, not exact)
  7. Decision ecosystem (who else is involved)
- **Structured data extraction**: each answer populates the customer profile JSON
- **Missing field detection**: bot proactively asks for unanswered questions before handoff
- **Preference confirmation**: bot reflects back captured preferences for validation

#### D. Call-Ready Qualification
- **Call-ready criteria** (ALL must be met for handoff):
  - Space type known (residential/commercial/hospitality/retail)
  - Location known (city)
  - Timeline known (immediate / 3 months / 6+ months)
  - Aesthetic direction known (material/style preferences captured)
  - Budget indication known (range or "flexible")
  - Client has seen ≥2 relevant projects OR received ≥1 catalog
  - Client has not opted out
- **Partial qualification**: If 4+ fields known but conversation stalls, hand off with "warm lead" flag
- **Urgency scoring**: Fast timeline + high engagement = priority handoff

#### E. Pipedrive CRM Integration
- **API connection**: Pipedrive API v1 (OAuth or API token)
- **Auto-create deal** on `human_handoff` trigger:
  - Deal title: `[{space_type}] {name} — {location}`
  - Pipeline stage: "Qualified Lead" or "Design Consultation Requested"
  - Contact: phone, name (if shared), WhatsApp thread link
  - Custom fields:
    - `space_type`, `location`, `timeline`, `budget_range`
    - `style_preferences`, `material_preferences`, `material_avoids`
    - `projects_liked` (IDs), `projects_disliked` (IDs)
    - `catalogs_sent` (IDs)
    - `persona` (luxury/price/architect)
    - `conversation_summary` (auto-generated)
    - `suggested_projects` (top 3 matching projects)
    - `call_readiness_score` (0–100)
    - `whatsapp_conversation_url` (link to full thread if available)
- **Activity logging**: Log each conversation event as a Pipedrive note/activity
- **Deal update on re-engagement**: If an existing lead messages again, update the deal instead of creating duplicate

#### F. Reporting & Analytics Dashboard (Lightweight)
- SQLite read-only dashboard (Flask route `/dashboard`)
- Key metrics:
  - Conversations initiated (by day, by campaign)
  - Stage distribution funnel
  - Handoff rate and time-to-handoff
  - Persona distribution
  - Top projects mentioned
  - Opt-out rate
  - LLM failure rate (fallback triggers)

#### G. DevOps & Monitoring
- Production deployment: nginx, SSL, systemd service
- Log aggregation: structured JSON logs
- Alerting: LLM failure rate >10%, webhook error rate >5%
- Health check endpoint: `/health`

---

## 4. Technical Architecture

```
┌─────────────────┐     ┌──────────────────┐     ┌─────────────────┐
│   Meta Ads      │────▶│  Meta WhatsApp   │────▶│  Oorjaa Bot     │
│   (CTWA CTA)    │     │  Business API    │     │  (Flask)        │
└─────────────────┘     └──────────────────┘     └────────┬────────┘
         │                                                │
         │  UTM params                                      │
         │  (campaign_id,                                  │
         │   ad_id, audience)                              │
         │                                                │
         ▼                                                ▼
┌─────────────────┐                              ┌─────────────────┐
│  Meta Events    │                              │   SQLite DB     │
│  Manager        │                              │  (conversations,│
│  (attribution)  │                              │   messages,     │
│                 │                              │   events,       │
│                 │                              │   profiles)     │
└─────────────────┘                              └────────┬────────┘
                                                          │
                                                          │  handoff
                                                          │  trigger
                                                          ▼
                                                 ┌─────────────────┐
                                                 │   Pipedrive     │
                                                 │   CRM API       │
                                                 │  (deals,        │
                                                 │   contacts,     │
                                                 │   activities)   │
                                                 └─────────────────┘
```

### 4.1 Component Details

| Component | Technology | Status |
|-----------|-----------|--------|
| Web server | Flask + Gunicorn | Existing — needs production config |
| Database | SQLite | Existing — may need migration to PostgreSQL if scale >1K convos/month |
| LLM | Moonshot API (moonshot-v1-32k) | Existing |
| Vision enrichment | Claude Sonnet 4-6 | Complete (94 projects) |
| Semantic search | TF-IDF + hybrid ranking | Existing |
| WhatsApp API | Meta Cloud API | Existing — needs production phone number |
| Image hosting | Google Drive direct links | Existing |
| Catalog hosting | Google Drive PDF links | Existing |
| CRM | Pipedrive API v1 | **NEW — needs integration** |
| Ads | Meta Ads Manager + CTWA | **NEW — needs campaign setup** |
| Monitoring | Structured logging + alerts | **NEW — needs setup** |

---

## 5. Customer Journey


AD CLICK
    │
    ▼
WHATSAPP OPENS with pre-filled message
    │
    ▼
BOT: "Hello. I'm so glad you reached out. I'm here from Oorjaa —
      we design bespoke lighting from sustainable materials.
      I can see you're looking for something for your [inferred space].
      Here are two projects that might inspire you...
      [Project Image 1] [Project Image 2]
      Tell me a little about the space you're lighting."
    │
    ▼
CLIENT: "It's a restaurant in Bangalore. We're still under construction."
    │
    ▼
BOT: "That sounds exciting. Bangalore has such a vibrant restaurant scene.
      How do you see the lighting fitting into the overall experience?
      Intimate and warm, or bold and statement-making?"
    │
    ▼
CLIENT: "Warm and intimate. We want something organic."
    │
    ▼
BOT: [Updates profile: space=restaurant, location=bangalore, 
      stage=construction, mood=warm+intimate, style=organic]
      "Warm and organic — that's exactly where we shine.
      Have you thought about materials? We work with handmade paper,
      natural fibres, cork, and banana bark...
      Here are three restaurant projects with that direction.
      [Project Image 3] [Project Image 4] [Project Image 5]"
    │
    ▼
... (continues through 7-question arc)
    │
    ▼
BOT: "This is shaping up beautifully. From what you've shared:
      — Restaurant in Bangalore, warm and organic
      — Handmade paper and natural fibre direction
      — 3-month timeline
      — Flexible budget
      I'd love to have our Design Concierge call you to walk through
      specific pieces and pricing. Does tomorrow or Thursday work?"
    │
    ▼
HANDOFF TRIGGERED
    │
    ▼
PIPEDRIVE: Deal created with full context
    │
    ▼
SALES TEAM: Receives notification with preference summary + suggested projects
```

### 5.3 Exit Points

| Exit | Trigger | Action |
|------|---------|--------|
| **Call-ready handoff** | All 6 criteria met + client agrees to call | Create Pipedrive deal, notify sales team |
| **Partial handoff** | 4+ fields known + client asks for follow-up | Create Pipedrive deal with "warm lead" flag |
| **Immediate project inquiry** | "I want to start a project" | Escalate to human immediately |
| **Budget discussion** | "How much does this cost?" | Escalate to human with price-sensitive persona |
| **Resting** | "Not now, maybe in 3 months" | Set DND for 30 days, log nurture candidate |
| **Opt-out** | "Stop messaging me" | Mark opt-out, log event, no further contact |

---

## 6. Data Model for Lead Scoring

### 6.1 Call-Readiness Score (0–100)

| Dimension | Weight | Scoring |
|-----------|--------|---------|
| **Information completeness** | 30% | 5 points per known field (space, location, timeline, budget, style, materials) |
| **Engagement depth** | 25% | +5 per project viewed, +10 per positive reaction, +15 per follow-up question |
| **Timeline urgency** | 20% | Immediate (+20), 3 months (+15), 6 months (+10), vague (+5) |
| **Persona match** | 15% | Architect/luxury (+15), default (+10), price-sensitive (+5) |
| **Conversation stage** | 10% | `portfolio_shown` (+5), `design_exploration` (+8), `proposal_requested` (+10) |

**Handoff threshold:** ≥60 points = "call-ready", 40–59 = "warm lead", <40 = "nurture"

### 6.2 Pipedrive Deal Structure

```json
{
  "title": "[Hospitality] Restaurant — Bangalore",
  "person_id": 12345,
  "pipeline_id": 1,
  "stage_id": 3,
  "custom_fields": {
    "space_type": "Hospitality",
    "space_subtype": "Restaurant",
    "location": "Bangalore",
    "timeline": "3 months",
    "budget_indication": "Flexible",
    "style_preferences": ["organic", "warm", "sculptural"],
    "material_preferences": ["handmade paper", "natural fibre"],
    "material_avoids": ["metal", "industrial"],
    "projects_liked": ["yazu", "burma-burma"],
    "projects_disliked": [],
    "catalogs_sent": ["paper-updated-on-feb-23-2"],
    "persona": "luxury",
    "conversation_summary": "Client owns restaurant in Bangalore...",
    "call_readiness_score": 78,
    "lead_source": "meta_ads_ctwa",
    "campaign_id": "campaign_123",
    "ad_id": "ad_456",
    "whatsapp_phone": "918050251616"
  }
}
```

---

## 7. Meta Ads → CTWA Technical Requirements

### 7.1 Ad Setup

| Requirement | Detail |
|-------------|--------|
| **Ad format** | Click-to-WhatsApp (CTWA) — single image or carousel |
| **CTA button** | "Chat on WhatsApp" |
| **Pre-filled message** | Custom per campaign (see below) |
| **Phone number** | Production WhatsApp Business number (to be acquired) |
| **Campaign types** | Awareness + Conversion (two-phase: first engagement, then retargeting) |

### 7.3 UTM / Tracking Parameters

On first message, capture:
- `utm_source` = `meta_ads`
- `utm_medium` = `whatsapp`
- `utm_campaign` = `{campaign_name}`
- `ad_id` = `{ad_id}`
- `adset_id` = `{adset_id}`

Store in `conversation.context` for attribution analysis.

---

## 8. Pipedrive Integration Specification

### 8.1 API Endpoints Used

| Action | Endpoint | Frequency |
|--------|----------|-----------|
| Create person | `POST /v1/persons` | On handoff |
| Create deal | `POST /v1/deals` | On handoff |
| Add note | `POST /v1/notes` | On handoff + on key events |
| Update deal | `PUT /v1/deals/{id}` | On re-engagement |
| Search person | `GET /v1/persons/search` | Before create (deduplication) |

### 8.2 Deduplication Logic

Before creating a new person/deal:
1. Search Pipedrive for existing person by phone number
2. If found, update existing deal (add note with new conversation context)
3. If not found, create new person + deal

---

## 9. Success Metrics & Reporting

### 9.1 Primary KPIs (Weekly)

| Metric | Target | Measurement |
|--------|--------|-------------|
| Conversations initiated | ≥25/week | `SELECT COUNT(*) FROM conversations WHERE created_at > NOW() - INTERVAL 7 DAY` |
| Handoff rate | ≥30% | `% of conversations reaching human_handoff` |
| Call-ready score avg | ≥60 | Average of `call_readiness_score` for handoff deals |
| Time to handoff | <10 messages median | Message count from first inbound to handoff |
| Opt-out rate | <5% | `% of conversations with opt_out = true` |

### 9.2 Secondary KPIs (Monthly)

| Metric | Target | Measurement |
|--------|--------|-------------|
| Sales team satisfaction | ≥4/5 | Qualitative survey: "How complete was the lead context?" |
| Lead-to-call conversion | ≥50% | `% of Pipedrive deals that result in a scheduled call` |
| Cost per qualified lead | <₹500 | Total ad spend ÷ number of handoffs |

---

## 10. Timeline

| Phase | Duration | Activities |
|-------|----------|-----------|
| **Week 1: Setup** | 5 days | Pipedrive API integration, Meta Ads account setup, production phone number provisioning |
| **Week 2: Integration** | 5 days | CTWA pre-filled messages, UTM tracking, call-readiness scoring, Pipedrive deal auto-creation |
| **Week 3: Hardening** | 5 days | Production deployment (nginx, SSL, systemd), monitoring, alerting, dashboard |
| **Week 4–8: Pilot** | 30 days | Live campaign, daily monitoring, weekly optimization, metric tracking |
| **Week 9: Review** | 5 days | Pilot retrospective |

**Total pilot duration:** 8 weeks (2 weeks build + 1 week soft launch + 4 weeks live + 1 week review)

---

## 12. Budget Estimate (Pilot)

| Line Item | Estimate (₹) |
|-----------|-------------|
| Moonshot API (conversations) | ₹20,000 |
| WhatsApp Business API (messages) | ₹5,000 |
| Production hosting (VPS + domain) | ₹15,000 |
| Setup fee and misc. expenses | ₹20,000 |
| **Total pilot budget** | **₹60,000** |

---

## 13. Acceptance Criteria

The pilot is considered successful if:

1. ✅ **≥100 conversations** initiated via Meta Ads CTWA in 30 days
2. ✅ **≥30% handoff rate** with average call-readiness score ≥60
3. ✅ **Pipedrive deals auto-created** with all 6 standard fields populated
4. ✅ **<5% opt-out rate** across all conversations
5. ✅ **Zero data loss**: all conversations, messages, and events persisted in SQLite
6. ✅ **Uptime ≥99%**: bot responds to webhooks within 30 seconds

---

