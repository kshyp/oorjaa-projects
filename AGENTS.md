# Oorjaa Projects WhatsApp AI Concierge — Agent Notes

**Last updated:** 2026-06-06
**Recent changes:** `human_handoff` now always labeled **Hot** in Pipedrive — studio team taking over means it's a real lead. Race-condition fix: PostgreSQL advisory locks + Meta message ID deduplication replace in-process `threading.Lock()`. Rapid-fire message debounce (3s window) batches multiple inbound messages into single response. Out-of-scope inquiry filter (internships, partnerships, exhibitions) creates Cold Pipedrive entry with polite decline. Image sending now explicit-request-only (no proactive LLM-mention auto-send). Material-intent catalog routing: Cement/faux cement → Wabi Sabi + Oxide (+ Fibre Fables fallback), Cork → Uncork, Lantana → Lantana. Concise material overview replaces substantive 2–3 paragraph answer. Banana fabric→banana fibre semantic mapping. Project blocks gated behind explicit reference requests. Removed proactive catalog offering at ≥3 fields/turns.
**Status:** Claude-primary, Moonshot-fallback. Pipedrive lead sync. Turn-based qualification with hard handoff gates.

> **Architecture:** Flask webhook → Claude (primary) / Moonshot (fallback) → PostgreSQL → Meta WhatsApp Cloud API → Pipedrive CRM.
> **Media:** Google Drive direct links for project images. Google Drive for catalog PDFs.
> **Portfolio:** 92 projects (all Google Drive) + 10 collection catalogs.
> **Personas:** Luxury / price-sensitive / architect with tailored handoff messages.

---

## 1. What This Project Is

A WhatsApp AI concierge for **Oorjaa Projects** — bespoke lighting design and installation, Bangalore. The bot qualifies leads, gathers project requirements, shares portfolio examples, and escalates warm leads to the studio team via Pipedrive.

**Stack:** Flask + PostgreSQL + Claude Sonnet 4.6 (primary) + Moonshot (fallback) + Meta WhatsApp Cloud API + ngrok (dev)

**Key principle:** This is a *qualification* bot, not a sales bot. It drives clients toward custom commissions, site consultations, and human follow-up — never off-the-shelf products.

---

## 2. What's Implemented

### Core
- ✅ Flask app (`/health`, `/webhook`, `/media/<filename>`, `/media/pdf/<file_id>`)
- ✅ PostgreSQL: `conversations`, `messages`, `events`, `customer_profiles`, `conversation_summaries`, `project_interactions`, `processed_messages`
- ✅ Meta WhatsApp Cloud API: text, image, document send with retry
- ✅ Claude primary / Moonshot fallback / hardcoded last-resort fallback
- ✅ State machine: 14 stages (+ `cold_nurture`, `out_of_scope`), persona-aware escalations, turn-based hard handoff gates
- ✅ Project portfolio: 92 projects (Google Drive direct links)
- ✅ Catalog manager: 10 PDF catalogs (Google Drive)
- ✅ Image serving: Google Drive direct links for projects, Google Drive for catalog PDFs
- ✅ Background webhook processing + per-phone locks
- ✅ **Cross-worker safety:** PostgreSQL advisory locks + Meta message ID deduplication prevent duplicate responses across gunicorn workers
- ✅ **Rapid-fire debounce:** 3-second batching window collects multiple inbound messages into a single bot response
- ✅ Moonshot 429 retry (exponential backoff, max 3)

### Intelligence
- ✅ Customer memory: preference extraction, profile merging, like/dislike tracking, session summaries
- ✅ Semantic search: TF-IDF + hybrid ranking with preference boosts (+10 style, +8 material, −10 avoids)
- ✅ Customer profile injected into every LLM context
- ✅ Persona detection: luxury / price-sensitive / architect
- ✅ Call-readiness scoring (0–100): information completeness + engagement + timeline urgency + persona + stage
- ✅ **Lead temperature tracking:** `nurture` / `warm` / `hot` computed every turn, stored in context, injected into LLM prompt, logged on change
- ✅ **Turn-based hard handoff gates:** 4+ fields AND 4+ turns → hot handoff; 5+ outbound turns → hot handoff; 4+ fields + pricing/timeline → hot handoff. Early pricing (turns 1-2 or < 3 fields) asks budget/scope instead of escalating.
- ✅ **Material-intent catalog routing:** catalogs sent only after material-intent triggers. Cement/faux cement → Wabi Sabi + Oxide; Cork → Uncork; Lantana → Lantana. Generic material questions fall back to semantic search. No broad-spectrum proactive catalog dumping.
- ✅ **FEP window management:** `fep_window_start` tracked on first outbound reply; cron `send_window_closing_nudge()` fires at 70h for warm/nurture leads; `transition_cold_nurture()` moves stale leads at 72h

### Images & Projects
- ✅ **Explicit-request-only images:** images are sent ONLY when user explicitly asks using reference keywords (examples, inspiration, portfolio, mood board, etc.). LLM project mentions no longer trigger auto-image sends.
- ✅ **Explicit request images:** user asks for photos/examples → **1** relevant image sent (2 if user asks for "more"). Named requests cycle through available images for that project
- ✅ **Combined first question:** Turn 1 asks both space type AND city if neither known
- ✅ **Project-first from turn 2:** Matching projects injected into prompt ONLY when user explicitly asks for references/examples. Otherwise the bot focuses on intent discovery.
- ✅ **Hallucination-proof:** Only real projects from the injected list can be mentioned. `extract_project_mentions` validates against full portfolio.
- ✅ **No fluff:** 1 short paragraph for normal turns. 2 paragraphs ONLY for materials/style questions. Material responses are concise (1 paragraph).
- ✅ **Email capture:** regex detection in inbound text; window-closing nudge at 70h FEP asks for email
- ✅ **Auto-catalog-send:** when LLM mentions a catalog by name in its response, the PDF auto-sends if not already sent
- ✅ **Anti-hallucination:** system prompt explicitly lists all 10 catalog names; LLM is forbidden from inventing catalog names
- ✅ **Prefix-match fix:** `extract_project_mentions` no longer matches common 1-word prefixes of multi-word titles
- ✅ **Object-identity fix:** explicit photo request block deduplicates by project ID, not dict identity

### CRM
- ✅ **Pipedrive sync:** auto-creates/updates **Leads** (not Deals) on every `escalate_human`
- ✅ Lead title: `DC June 2026 | {WhatsApp Name} | {phone}`
- ✅ Lead label by call score: `>= 60` → Hot (red), `>= 40` → Warm (yellow), `< 40` → Cold (blue)
- ✅ **Hot label gating:** `human_handoff` is always **Hot** — if the studio team is taking over, it's a real lead. Other stages use score-based gating.
- ✅ Duplicate prevention: stores `pipedrive_lead_id` in conversation context; paginates through ALL leads (not just first 100) when checking for existing
- ✅ Re-escalation updates existing lead with full profile and fresh conversation transcript
- ✅ Notes + conversation transcript file attached to lead on every sync

### Escalation
- ✅ Hardcoded keyword triggers (visit, buy) gated at `call_score >= 45`. Pricing handoff is smarter: only escalates when 3+ fields AND 3+ turns known; early pricing asks budget range + project scope first.
- ✅ Expanded buy signals: "help me out", "want to buy", "interested in buying", "how do I buy", etc.
- ✅ Statement-style handoffs — the bot *tells* the user someone will reach out, never asks permission
- ✅ Custom opportunity detection (architect, hotel, bulk) enriches context without auto-handoff

### Utilities
- ✅ Catalog/project pagination: "different/more/next" cycles through unshown matches
- ✅ Single-word title matching (Yazu, Kaira, Mizu) with word boundaries
- ✅ Hyphenated-title fix in `extract_project_mentions`
- ✅ Catalog vs. project hallucination defense (catalog names filtered from project mentions)
- ✅ Auto-clear opt-out on re-engagement
- ✅ No-reintroduction fix: single combined system message, first-message vs reply formatting

---

## 3. Key Files

| File | Purpose |
|------|---------|
| `app.py` | Flask entry point, background thread processing, per-phone locks |
| `config.py` | Environment loader, fail-fast validation |
| `db/schema_postgres.sql` | PostgreSQL schema |
| `db/connection.py` | DB init, queries, message/event logging |
| `core/whatsapp_api.py` | Meta Cloud API wrapper |
| `core/llm_engine.py` | Claude primary + Moonshot fallback. System prompt builder, context injection |
| `core/state_machine.py` | Conversation logic, stages, escalations, image gating |
| `core/media_manager.py` | Portfolio search, project/catalog extraction, image URL builder |
| `core/memory_engine.py` | Preference extraction, profile merging, interaction detection |
| `core/semantic_search.py` | TF-IDF + hybrid search with profile boosts |
| `core/pipedrive_client.py` | Pipedrive person/deal/note sync |
| `core/lead_scoring.py` | Call-readiness scoring + template progress tracking |
| `prompts/oorjaa_system.txt` | Brand voice, rules, escalation format |
| `static/oorjaa/projects.json` | 92 projects with Google Drive direct image URLs (canonical source) |
| `scripts/generate_projects_from_drive.py` | Generates projects.json from Google Drive image filenames + metadata |
| `static/oorjaa/catalogs.json` | 10 catalogs with Google Drive file IDs |
| `scripts/setup_pipedrive.py` | One-click Pipedrive pipeline/stage/field setup |
| `tests/test_webhook.py` | Health, verification, inbound, opt-out, pricing, catalog, explicit-image-request, material-intent-routing tests |
| `tests/test_memory_engine.py` | Preference extraction, profile merging, interactions |
| `tests/test_semantic_search.py` | TF-IDF, hybrid search, type filtering, boosts |

---

## 4. Environment Setup

### Required env vars (`.env`)
```bash
WA_PHONE_NUMBER_ID=<YOUR_PHONE_NUMBER_ID>
WA_ACCESS_TOKEN=<YOUR_60_DAY_TOKEN>
WEBHOOK_VERIFY_TOKEN=<YOUR_VERIFY_TOKEN>
ANTHROPIC_API_KEY=<YOUR_ANTHROPIC_KEY>
MOONSHOT_API_KEY=<YOUR_MOONSHOT_KEY>
MOONSHOT_BASE_URL=https://api.moonshot.ai/v1
MOONSHOT_MODEL=moonshot-v1-32k

# PostgreSQL (required)
DATABASE_URL=postgresql://<USER>:<PASSWORD>@localhost:<PORT>/<DB_NAME>

# Pipedrive (auto-created by scripts/setup_pipedrive.py)
PIPEDRIVE_API_TOKEN=<YOUR_PIPEDRIVE_TOKEN>
PIPEDRIVE_PIPELINE_ID=4
PIPEDRIVE_STAGE_NEW_LEAD=14
PIPEDRIVE_STAGE_QUALIFIED=15
PIPEDRIVE_STAGE_WARM=16
PIPEDRIVE_DEFAULT_OWNER_ID=<YOUR_OWNER_ID>
```

### Sandbox
- **Test number:** `+1 555-634-3611`
- **Phone Number ID:** `<YOUR_PHONE_NUMBER_ID>`

### ngrok tunnel
```bash
curl -s http://localhost:4040/api/tunnels | python3 -c "import sys,json; print(json.load(sys.stdin)['tunnels'][0]['public_url'])"
```

---

## 5. How to Run

```bash
cd ~/oorjaa-projects
source /home/azureuser/oorjaa-concierge/venv/bin/activate
# Ensure DATABASE_URL is exported (required)
export DATABASE_URL=postgresql://oorjaa:oorjaa_db_2026@localhost:5433/oorjaa_projects
ngrok http 5000
# Update Meta webhook URL if changed
python app.py
```

Production (gunicorn + unix socket):
```bash
cd ~/oorjaa-projects
source /home/azureuser/oorjaa-concierge/venv/bin/activate
export DATABASE_URL=postgresql://oorjaa:oorjaa_db_2026@localhost:5433/oorjaa_projects
gunicorn --workers 6 --bind unix:oorjaa.sock -m 007 --timeout 60 --access-logfile logs/gunicorn_access.log --error-logfile logs/gunicorn_error.log app:app
```

Background mode:
```bash
nohup /home/azureuser/oorjaa-concierge/venv/bin/python app.py > logs/app.log 2>&1 &
```

Health check:
```bash
curl http://localhost:5000/health
```

Tests:
```bash
python -m pytest tests/ -v
```

---

## 6. Project Portfolio

92 projects in `static/oorjaa/projects.json`. Each project has `id`, `title`, `type`, `space`, `location`, `image_url` (Google Drive direct link), `tags`, `materials`, `styles`, `lighting_types`, `mood`, `colors`, `catalogs`, `description`, `images`.

**Generation:** `scripts/generate_projects_from_drive.py` lists all images from the shared Google Drive folder, parses metadata from filenames (`{Fixture}_{Material}_{Space}_{Project}_{Location}`), and auto-generates project entries. Commercial venue names from filenames are preserved (e.g., Yazu, Gong, Lucky Chan, Burma Burma, RMZ Cowork Infinity); private residences without venue names are anonymized to descriptive titles like "Residential Hanging Pendant, Hyderabad".

**Project title mix:**
- **Named (65 projects):** Venue names extracted from filenames — `Yazu — Hanging Pendants, Bangalore`, `Burma Burma — High Ceiling, Bangalore`, `Gaia Pillar — Floor lamp`
- **Anonymous (27 projects):** No venue name in filename — `Residence Hanging Pendants, Chennai`, `Corporate Ceiling Installation, Mumbai`, `Boutique Hanging Pendant, Chennai`

**Tag enrichment:** Auto-generated from material/space/fixture mappings:
- Materials: banana fibre paper (dominant), lantana, faux cement, fabric tassels, banana rope, lokta paper, banana bark, water hyacinth, metal mesh
- Styles: organic, sculptural, contemporary, industrial, raw, warm, natural, sustainable
- Average ~18 tags/project

**Catalogs (10):** Shades of Green, Fibre Fables, Lantana, Oxide, Paper, RAW, Uncork, Wabi Sabi, Wild, Latest.

**Image serving:** All project images served via Google Drive direct links (`lh3.googleusercontent.com/d/<FILE_ID>`). Catalog PDFs on Google Drive (`lh3.googleusercontent.com/d/<FILE_ID>`).

---

## 7. Conversation Stages

| Stage | Meaning |
|-------|---------|
| `welcomed` | First contact |
| `discovering_project` | Learning about project type, space, mood |
| `space_assessment` | Dimensions, natural light, existing fixtures |
| `design_exploration` | Materials, styles, directions |
| `portfolio_shown` | Past project examples shared |
| `catalog_shown` | Collection catalog shared |
| `proposal_requested` | Client wants a formal proposal |
| `site_visit_scheduled` | Site visit or video consultation offered |
| `budget_discussed` | Pricing/budget questions after sufficient qualification — escalated to human |
| `human_handoff` | Studio team takes over |
| `out_of_scope` | Internship, partnership, exhibition, UGC — politely declined |
| `resting` | Long-term nurture (30-day DND) |
| `cold_nurture` | FEP window expired, no recent reply — template-only outreach |
| `closed_won` | Project commissioned |
| `closed_lost` | Explicitly not interested |

---

## 8. Escalation Messages

| Trigger | Response (varies by persona) |
|---------|------------------------------|
| **Pricing / Budget** | Luxury: investment framing / Price: comfort alignment / Architect: scope alignment / Default: custom estimate explanation |
| **Visit / Consultation** | Studio location (HSR Layout, Bangalore) + appointment info + video consultation option |
| **Project Inquiry / Start** | "Wonderful. I'll have our Oorjaa Design Concierge reach out..." |
| **Custom Opportunity** | Hotel/bulk/architect leads: "This sounds like a larger requirement..." |
| **Catalog Request** | Sends up to 2 matching catalog PDFs + contextual text |

---

## 9. Architecture Notes

### LLM Pipeline
1. **Claude Sonnet 4.6** (primary) — warm greetings, precise instruction following
2. **Moonshot** (fallback) — used only if Claude errors or returns empty
3. **Hardcoded fallback** — contextual text, no images on cold start

All three use a **single combined system message** — memory, portfolio context, behavior guide, and format instructions merged into one system string. This prevents instruction drift.

### Image Sending Rules (Explicit Request Only)
- **Trigger 1: Explicit user request ONLY** — images are sent ONLY when the user explicitly asks for references, examples, inspiration, portfolio, mood board, etc. (see `EXPLICIT_IMAGE_REQUEST_KEYWORDS` in `state_machine.py`). Up to max_images sent (1 default, 2 if "more/different/another"). Named requests cycle through available images for that project.
- **Trigger 2: Catalog mention** — when the LLM mentions a catalog by name, the PDF auto-sends if not already sent
- **Max:** 1 image per turn (2 if user explicitly asks for more)
- **Gating:** No images on turn 1; no images if catalogs sent same turn; `_project_matches_context()` filters by detected fixture type
- **Tracking:** `last_projects_shown` stores a dict `{project_id: [shown_image_urls]}` (not just project IDs)
- **Otherwise:** text-only responses

### Search & Ranking
- `search_projects()` includes spatial + lighting synonym expansion (`_SPATIAL_SYNONYMS`, `_LIGHTING_SYNONYMS`) with compound matching bonus (+25 when both spatial and lighting terms match in tags)
- Fixture type is extracted from project titles and scored with +12–20 boost in search
- `detect_fixture_type()` recognizes wall light, floor lamp, hanging pendant, ceiling installation, high ceiling
- `_build_matching_projects_block()` and `_build_contextual_projects_block()` filter by fixture type when `detected_fixture_type` is set — LLM can only see projects of the requested fixture type
- Empty/greeting queries return `[]` — no defaulting to high-tag-count projects
- `build_project_context()` deprecated; replaced by `build_lightweight_catalog()` which returns only a comma-separated list of project names, injected only when user asks for examples or stage is `portfolio_shown`

### Message Processing Pipeline
1. **Debounce** — inbound webhook returns 200 immediately; message enters a 3-second per-phone buffer. Rapid-fire messages are batched into one combined text.
2. **Lock** — `_flush_pending_messages()` acquires a PostgreSQL advisory lock per phone. If unavailable, the batch re-queues.
3. **Deduplication** — each Meta `wamid.*` is checked against `processed_messages`. Already-seen IDs are skipped.
4. **Process** — `_process_message_async()` runs the state machine and sends the response.

### Pipedrive Sync
- Fire-and-forget background thread on `escalate_human`
- Finds or creates person by phone
- Creates **Lead** if none exists, updates existing open lead if found
- **Lead title:** `DC June 2026 | {WhatsApp Name} | {phone}` — name from WhatsApp profile, not "Unknown"
- Label mapped by call score: Hot (≥60), Warm (≥40), Cold (<40)
- **Hot gating:** `human_handoff` is always **Hot** — if the studio team is taking over, it's a real lead. Other stages use score-based gating. `out_of_scope` inquiries are always Cold.
- Source channel hardcoded to `63` (CTWA-Bot)
- Rich note appended with preferences, liked projects, catalogs sent, conversation summary
- **Conversation transcript:** full message history attached as `.txt` file on every sync (old file replaced)
- **Duplicate prevention:** stores `pipedrive_lead_id` in conversation context after first creation; future syncs update that exact lead. `find_leads_for_person()` paginates through all leads (not just first 100) as fallback.
- **Re-escalation:** passes full customer profile so custom fields aren't wiped blank

---

## 10. Known Limitations

- **Fixture type coverage is uneven** — 33 High Ceiling, 29 Ceiling Installation, 13 Hanging Pendants, but only 3 wall-related projects (2 Wall Installation + 1 Wall Lamp). Users asking for wall lights see the same 3 projects repeatedly.
- **Semantic search quality** limited by tag sparsity — many projects have only generic tags
- ~~Admin dashboard~~ built at `/admin?key=<token>`
- **Resting-touch scheduler** not implemented
- **Cold-nurture template drip** not implemented (requires Meta template approval)
- ~~Image analysis~~ ✅ — Claude Vision analyzes user space photos and suggests relevant projects/collections

---

## 11. Next Steps

1. ~~Admin dashboard~~ ✅ — live at `/admin?key=<token>` with conversation table, message feed, stage/temp breakdown, and detail view
2. ~~SQLite → PostgreSQL migration~~ ✅ — complete. All SQLite references scrubbed.
3. ~~Race-condition / duplicate-response fix~~ ✅ — PostgreSQL advisory locks + message dedup + 3s debounce
4. ~~False-hot classification fix~~ ✅ — Hot label gated behind engagement thresholds
5. ~~Out-of-scope filtering~~ ✅ — internships/partnerships/exhibitions → Cold Pipedrive entry
6. **Cold-nurture template drip** — scheduled template messages for leads past 72h FEP (requires Meta template approval)
7. ~~Image analysis~~ ✅ — Claude Vision analyzes user space photos and suggests relevant projects/collections
