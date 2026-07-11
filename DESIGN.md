# Oorjaa Projects WhatsApp AI Concierge — Design Document

**Version:** 2.0
**Date:** 2026-05-09
**Target:** Kimi Code CLI on Azure VM
**Stack:** Flask + PostgreSQL + Claude/Moonshot API + WhatsApp Cloud API (Meta Sandbox) + Pipedrive

---

## 1. Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                    Azure VM (Linux)                          │
│  ┌─────────────────────────────────────────────────────┐   │
│  │           Flask Application (Python 3.11+)          │   │
│  │  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐ │   │
│  │  │   Webhook   │  │   Admin     │  │   Health    │ │   │
│  │  │   Handler   │  │   Panel     │  │   Check     │ │   │
│  │  │  /webhook   │  │  /admin     │  │  /health    │ │   │
│  │  └─────────────┘  └─────────────┘  └─────────────┘ │   │
│  │                                                        │   │
│  │  ┌─────────────────────────────────────────────────┐   │   │
│  │  │           Core Modules                         │   │   │
│  │  │  • state_machine.py  (project conversation)    │   │   │
│  │  │  • llm_engine.py     (Moonshot API wrapper)    │   │   │
│  │  │  • whatsapp_api.py   (Meta Cloud API)         │   │   │
│  │  │  • pipedrive_sync.py (CRM integration)         │   │   │
│  │  │  • media_manager.py  (Project portfolio)       │   │   │
│  │  └─────────────────────────────────────────────────┘   │   │
│  │                                                        │   │
│  │  ┌─────────────────────────────────────────────────┐   │   │
│  │  │           PostgreSQL Database                   │   │   │
│  │  │  PostgreSQL — conversations, msgs              │   │   │
│  │  └─────────────────────────────────────────────────┘   │   │
│  └─────────────────────────────────────────────────────┘   │
│                              │                             │
│                    ┌─────────┴─────────┐                  │
│                    ↓                   ↓                  │
│            ┌──────────────┐    ┌──────────────┐           │
│            │  Moonshot    │    │  Meta Cloud  │           │
│            │  API (Kimi)  │    │  WhatsApp API│           │
│            └──────────────┘    └──────────────┘           │
│                    │                   │                    │
│                    ↓                   ↓                  │
│            ┌──────────────┐    ┌──────────────┐           │
│            │  Cloudflare  │    │  Pipedrive   │           │
│            │  R2 (Media)  │    │  CRM         │           │
│            └──────────────┘    └──────────────┘           │
└─────────────────────────────────────────────────────────────┘
```

---

## 2. Directory Structure

```
oorjaa-projects/
├── app.py                    # Flask entry point
├── config.py                 # Environment variables, brand configs
├── requirements.txt          # Python dependencies
├── .env.example              # Template for secrets
├── .gitignore
│
├── core/
│   ├── __init__.py
│   ├── state_machine.py       # Project conversation logic
│   ├── llm_engine.py          # Moonshot API integration
│   ├── whatsapp_api.py        # Meta Cloud API send/receive
│   ├── pipedrive_sync.py      # Pipedrive CRM integration (stub)
│   └── media_manager.py       # Project portfolio manager
│
├── prompts/
│   └── oorjaa_system.txt      # Full system prompt (see Section 8)
│
├── db/
│   ├── __init__.py
│   ├── schema_postgres.sql    # PostgreSQL schema
│   └── connection.py          # DB initialization & queries
│
├── static/
│   └── oorjaa/                # Project images + projects.json
│
├── templates/
│   └── admin_dashboard.html   # Simple conversation viewer (future)
│
├── tests/
│   └── test_webhook.py        # Webhook verification tests
│
└── docs/
    └── DESIGN.md              # This document
```

---

## 3. Environment Variables (`.env`)

```bash
# Flask
FLASK_APP=app.py
FLASK_ENV=development
SECRET_KEY=your-random-secret-key-here

# Meta WhatsApp Cloud API (SANDBOX — replace with production later)
WA_PHONE_NUMBER_ID=your-sandbox-phone-number-id
WA_ACCESS_TOKEN=your-temporary-access-token
WEBHOOK_VERIFY_TOKEN=your-webhook-verify-token-random-string

# Moonshot AI
MOONSHOT_API_KEY=your-moonshot-api-key
MOONSHOT_MODEL=moonshot-v1-32k
MOONSHOT_BASE_URL=https://api.moonshot.ai/v1

# Pipedrive
PIPEDRIVE_API_KEY=your-pipedrive-api-key
PIPEDRIVE_COMPANY_DOMAIN=your-company.pipedrive.com

# Cloudflare R2 (Media hosting)
R2_ACCOUNT_ID=your-cloudflare-account-id
R2_ACCESS_KEY_ID=your-r2-access-key
R2_SECRET_ACCESS_KEY=your-r2-secret-key
R2_BUCKET_NAME=oorjaa-media
R2_PUBLIC_URL=https://pub-your-hash.r2.dev

# Oorjaa Brand Config
BRAND_NAME=Oorjaa
BRAND_VERTICAL=lighting_design_projects
STUDIO_PHONE=+91-your-studio-number
STUDIO_EMAIL=studio@oorjaa.in
```

---

## 4. PostgreSQL Schema (`db/schema_postgres.sql`)

```sql
-- Conversations table: one row per project lead
CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    phone TEXT NOT NULL UNIQUE,           -- WhatsApp phone number (E.164 format)
    name TEXT,
    email TEXT,
    stage TEXT DEFAULT 'welcomed',         -- See state machine stages
    project_type TEXT,                     -- residential, commercial, hospitality, retail, landscape
    space_type TEXT,                       -- living room, dining, lobby, restaurant, etc.
    budget_range TEXT,                     -- compact, moderate, premium, luxury
    timeline TEXT,                         -- immediate, 1-3 months, 3-6 months, flexible
    site_location TEXT,                    -- city / area
    context JSON DEFAULT '{}',             -- Dynamic context object
    opt_out BOOLEAN DEFAULT 0,
    do_not_disturb_until TIMESTAMP,
    quality_rating TEXT DEFAULT 'unknown', -- Meta quality tracking
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Messages table: full conversation history
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    direction TEXT NOT NULL CHECK(direction IN ('inbound', 'outbound')),
    content_type TEXT DEFAULT 'text' CHECK(content_type IN ('text', 'image', 'video', 'document', 'audio')),
    content TEXT NOT NULL,                -- Text content or media URL
    caption TEXT,                         -- For media messages
    media_url TEXT,                       -- Public URL if media
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (conversation_id) REFERENCES conversations(id)
);

-- Events table: state transitions, escalations, CRM syncs
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    event_type TEXT NOT NULL,             -- 'stage_change', 'human_escalation', 'portfolio_sent', 'site_visit_scheduled'
    old_value TEXT,
    new_value TEXT,
    metadata JSON DEFAULT '{}',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (conversation_id) REFERENCES conversations(id)
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id);
CREATE INDEX IF NOT EXISTS idx_events_conversation ON events(conversation_id);
CREATE INDEX IF NOT EXISTS idx_conversations_stage ON conversations(stage);
```

---

## 5. Core Module Specifications

### 5.1 `core/whatsapp_api.py`

**Responsibilities:**
- Verify incoming Meta webhooks (GET /webhook)
- Parse incoming WhatsApp messages (POST /webhook)
- Send text, image, video, document messages via Meta Cloud API
- Handle errors, retries, rate limits

**Key Functions:**

```python
def verify_webhook(mode: str, token: str, challenge: str) -> str | None:
    """Verify Meta webhook subscription. Return challenge if valid, else None."""
    pass

def parse_inbound_message(payload: dict) -> dict:
    """Extract phone, message text, message type, timestamp from Meta payload."""
    pass

def send_text_message(phone: str, text: str) -> dict:
    """Send text message via WhatsApp Cloud API."""
    pass

def send_image_message(phone: str, image_url: str, caption: str = "") -> dict:
    """Send image message with caption."""
    pass
```

**Error Handling:**
- 429 (rate limit): Exponential backoff, max 3 retries
- 400 (bad request): Log payload, alert admin
- 401/403 (auth): Alert admin immediately (token expired)
- Connection errors: Retry with backoff

---

### 5.2 `core/llm_engine.py`

**Responsibilities:**
- Load system prompt from `prompts/oorjaa_system.txt`
- Build conversation context from PostgreSQL history
- Call Moonshot API with proper parameters
- Parse response, extract action triggers
- Handle API errors gracefully

**Key Functions:**

```python
def load_system_prompt() -> str:
    """Load and cache Oorjaa system prompt from file."""
    pass

def build_conversation_context(conversation_id: int, user_message: str, stage: str = "welcomed") -> list:
    """
    Build messages array for Moonshot:
    [
      {"role": "system", "content": SYSTEM_PROMPT},
      {"role": "system", "content": PROJECT_CONTEXT},  # portfolio examples
      {"role": "user", "content": "..."},
      {"role": "assistant", "content": "..."},
      ... (last 10 turns)
      {"role": "user", "content": CURRENT_MESSAGE}
    ]
    """
    pass

def call_moonshot(messages: list, temperature: float = 0.7) -> str:
    """
    POST https://api.moonshot.ai/v1/chat/completions
    {
      "model": "moonshot-v1-32k",
      "messages": messages,
      "temperature": temperature,
      "max_tokens": 2000,
      "top_p": 0.9
    }
    """
    pass

def extract_actions(response: str) -> dict:
    """
    Parse LLM response for action triggers:
    - {"action": "escalate_human", "reason": "pricing inquiry"}
    - {"action": "escalate_human", "reason": "project inquiry"}
    - {"action": "escalate_human", "reason": "studio visit request"}
    - {"action": "opt_out"}
    - {"action": "rest"}
    - {"action": "none"}  # Default, just text
    """
    pass
```

---

### 5.3 `core/state_machine.py`

**Responsibilities:**
- Define all conversation stages and transitions
- Process incoming messages through decision tree
- Manage context updates (project type, space, materials, budget, timeline)
- Trigger escalations, portfolio sends, resting touches
- Enforce boundaries (opt-out, do-not-disturb)

**Stages:**

```python
STAGES = [
    'welcomed',              # Initial contact, no discovery yet
    'discovering_project',   # Learning about project type, space, mood
    'space_assessment',      # Dimensions, natural light, existing fixtures
    'design_exploration',    # User asked about style, material, or direction
    'portfolio_shown',       # Past project examples shared
    'proposal_requested',    # Client wants a formal proposal — escalate
    'site_visit_scheduled',  # Offered site visit or video consultation
    'budget_discussed',      # Pricing/budget questions — escalate to human
    'human_handoff',         # Studio team takes over
    'resting',               # Long-term nurture, no active selling
    'closed_won',            # Project commissioned
    'closed_lost',           # Explicitly not interested
]
```

**Transition Logic (Pseudo-code):**

```python
def process_message(state, user_text: str) -> dict:
    # 1. Check boundaries first
    if state.opt_out:
        return {"response": None, "action": "ignored"}
    
    if state.do_not_disturb_until and now < state.do_not_disturb_until:
        return {"response": None, "action": "deferred"}
    
    # 2. Hardcoded escalations (bypass LLM)
    if any(word in user_text.lower() for word in ['price', 'cost', 'how much', 'budget', 'quote']):
        state.stage = 'budget_discussed'
        db.update(state)
        return {
            "response": (
                "Every project is unique, so we prepare custom estimates based on scope, materials, and timeline. "
                "Someone from the studio will reach out to you directly on this number shortly."
            ),
            "action": "escalate_human"
        }
    
    if any(word in user_text.lower() for word in ['visit', 'consultation', 'studio', 'bangalore', 'appointment']):
        state.stage = 'site_visit_scheduled'
        state.context['visit_requested'] = True
        db.update(state)
        return {
            "response": (
                "The studio is in HSR Layout, Bangalore — open Tuesday through Saturday by appointment. "
                "For projects outside Bangalore, we also do video consultations. "
                "Someone from the team will reach out to you directly on this number to find a time."
            ),
            "action": "escalate_human"
        }
    
    if any(word in user_text.lower() for word in ['start', 'begin', 'engage', 'commission', 'project', 'get started']):
        state.stage = 'human_handoff'
        db.update(state)
        return {
            "response": (
                "Wonderful. Someone from the Oorjaa team will reach out to you directly on this number "
                "to guide you through the next steps."
            ),
            "action": "escalate_human"
        }
    
    if any(word in user_text.lower() for word in ['stop', 'unsubscribe', 'dont message', 'do not message']):
        state.opt_out = True
        db.update(state)
        return {
            "response": "No problem at all. You won't hear from us again. If you ever want to reconnect, we're here.",
            "action": "opt_out"
        }
    
    if any(word in user_text.lower() for word in ['not now', 'later', 'maybe later', 'some other time']):
        state.stage = 'resting'
        state.do_not_disturb_until = now + timedelta(days=30)
        db.update(state)
        return {
            "response": "No rush at all. Take your time. I'll be here whenever you're ready.",
            "action": "rest"
        }
    
    # 3. Default: LLM-generated response
    llm_response = llm_engine.generate(state, user_text)
    
    # 4. Infer new stage from response
    new_stage = infer_stage(llm_response, state.stage)
    state.stage = new_stage
    state.context['contact_count'] += 1
    state.context['last_contact'] = now
    db.update(state)
    
    return {"response": llm_response, "action": "llm_text"}
```

---

### 5.4 `core/media_manager.py`

**Responsibilities:**
- Manage project portfolio assets
- Search projects by type, space, style, materials, tags
- Serve public URLs for WhatsApp media messages
- Extract project mentions from LLM responses for auto-image sends

**Project Portfolio Structure (`static/oorjaa/projects.json`):**

```python
PROJECT = {
    'id': 'residential-hsr-living',
    'title': 'HSR Layout Residence — Living Room',
    'type': 'Residential',
    'space': 'Living Room',
    'style': 'Contemporary Organic',
    'materials': ['Banana Bark', 'Lokta Paper'],
    'description': 'A double-height living room lit by cascading banana fibre pendants...',
    'location': 'Bangalore',
    'image': 'project-hsr-living.jpg',
    'tags': ['pendant', 'living room', 'contemporary', 'organic']
}
```

**Key Functions:**

```python
def search_projects(query: str, limit: int = 5) -> list[dict]:
    """Search projects by title, type, space, style, materials, tags, description."""
    pass

def get_projects_by_type(project_type: str, limit: int = 5) -> list[dict]:
    """Get projects by exact project_type match."""
    pass

def get_projects_by_space(space: str, limit: int = 5) -> list[dict]:
    """Get projects by exact space match."""
    pass

def get_project_by_id(project_id: str) -> dict | None:
    """Get a single project by id."""
    pass

def build_project_context(stage: str, user_message: str, context: dict) -> str:
    """Build dynamic project portfolio context for the LLM."""
    pass

def extract_project_mentions(text: str) -> list[dict]:
    """Scan AI response for project mentions and return matched projects."""
    pass
```

---

### 5.5 `core/pipedrive_sync.py`

**Responsibilities:**
- Create/update persons in Pipedrive
- Create deals linked to persons
- Add notes (conversation transcripts, project interests)
- Update deal stages
- Create tasks for human follow-up

**Deal Stage Mapping:**

| Bot Stage | Pipedrive Stage | Action |
|-----------|----------------|--------|
| `welcomed` | `New Inquiry` | Create person + deal |
| `discovering_project` | `Discovery` | Add note with project type |
| `space_assessment` | `Discovery` | Add note with space details |
| `design_exploration` | `Discovery` | Add note with material/style interests |
| `portfolio_shown` | `Discovery` | Add note with projects shown |
| `proposal_requested` | `Hot Lead - Human Required` | Create task: "Prepare proposal" |
| `site_visit_scheduled` | `Hot Lead - Human Required` | Create task: "Schedule site visit" |
| `budget_discussed` | `Hot Lead - Human Required` | Create task: "Call within 24h" |
| `human_handoff` | `Human Follow-up` | Assign to studio team member |
| `resting` | `Nurture` | Move to nurture pipeline |
| `closed_won` | `Won` | Close deal, log project value |
| `closed_lost` | `Lost` | Close deal, reason: "Not interested" |

---

## 6. Flask Routes (`app.py`)

```python
from flask import Flask, request, jsonify, render_template
import os

app = Flask(__name__)

# ─── Health Check ─────────────────────────────────────────
@app.route('/health', methods=['GET'])
def health():
    return jsonify({
        'status': 'ok',
        'version': '2.0.0',
        'timestamp': datetime.now().isoformat()
    })

# ─── Meta WhatsApp Webhook ───────────────────────────────
@app.route('/webhook', methods=['GET'])
def verify():
    """Meta webhook verification."""
    mode = request.args.get('hub.mode')
    token = request.args.get('hub.verify_token')
    challenge = request.args.get('hub.challenge')
    
    if mode == 'subscribe' and token == os.environ['WEBHOOK_VERIFY_TOKEN']:
        return challenge, 200
    return 'Forbidden', 403

@app.route('/webhook', methods=['POST'])
def receive():
    """Receive incoming WhatsApp messages."""
    data = request.get_json()
    
    # Parse inbound
    message = whatsapp_api.parse_inbound_message(data)
    if not message:
        return jsonify({'status': 'ignored'}), 200
    
    phone = message['from']
    text = message['text']
    
    # Load or create conversation
    state = db.get_or_create_conversation(phone)
    
    # Process through state machine
    result = state_machine.process_message(state, text)
    
    # Send response
    if result['action'] == 'send_images' and result.get('images'):
        for img in result['images']:
            whatsapp_api.send_image_message(phone, img['url'], img.get('caption', ''))
        if result['response']:
            whatsapp_api.send_text_message(phone, result['response'])
    elif result['response']:
        whatsapp_api.send_text_message(phone, result['response'])
    
    # Sync to Pipedrive
    pipedrive_sync.sync_conversation(state)
    
    return jsonify({'status': 'accepted'}), 200

# ─── Project Image Serving ──────────────────────────────
@app.route('/media/<path:filename>')
def serve_media(filename):
    """Serve project images from static/oorjaa/."""
    return send_from_directory('static/oorjaa', filename)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
```

---

## 7. Deployment & Operations

### 7.1 Installation (on your Azure VM)

```bash
# SSH into your VM
ssh azureuser@98.70.38.90

# Create project directory
mkdir -p ~/oorjaa-projects && cd ~/oorjaa-projects

# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install flask requests python-dotenv

# Create directory structure
mkdir -p core db prompts static/oorjaa templates tests docs

# Set environment variables
cp .env.example .env
nano .env  # Fill in your keys

# Initialize database
psql $DATABASE_URL < db/schema_postgres.sql

# Run Flask
flask run --host=0.0.0.0 --port=5000
```

### 7.2 Production Server (Gunicorn + Nginx)

```bash
# Install gunicorn
pip install gunicorn

# Create systemd service
sudo nano /etc/systemd/system/oorjaa-projects.service
```

```ini
[Unit]
Description=Oorjaa Projects WhatsApp Concierge
After=network.target

[Service]
User=azureuser
WorkingDirectory=/home/azureuser/oorjaa-projects
Environment="PATH=/home/azureuser/oorjaa-projects/venv/bin"
ExecStart=/home/azureuser/oorjaa-projects/venv/bin/gunicorn -w 2 -b 127.0.0.1:5000 app:app
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable oorjaa-projects
sudo systemctl start oorjaa-projects

# Nginx reverse proxy + SSL (Let's Encrypt)
sudo apt install nginx certbot python3-certbot-nginx

# Nginx config
sudo nano /etc/nginx/sites-available/oorjaa-projects
```

```nginx
server {
    server_name your-domain.com;
    
    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
    
    location /webhook {
        proxy_pass http://127.0.0.1:5000/webhook;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}

# SSL
sudo certbot --nginx -d your-domain.com
```

### 7.3 Meta Webhook Registration

```bash
# After deployment, register webhook with Meta
curl -X POST "https://graph.facebook.com/v21.0/${WA_PHONE_NUMBER_ID}/subscribed_apps" \
  -H "Authorization: Bearer ${WA_ACCESS_TOKEN}" \
  -d "override_callback_uri=https://your-domain.com/webhook" \
  -d "verify_token=${WEBHOOK_VERIFY_TOKEN}"
```

### 7.4 Cron Job (Resting Touches)

```bash
# Edit crontab
crontab -e

# Daily at 10 AM IST (4:30 AM UTC)
30 4 * * * cd /home/azureuser/oorjaa-projects && /home/azureuser/oorjaa-projects/venv/bin/python -c "from core.state_machine import send_resting_touch; send_resting_touch()" >> /home/azureuser/oorjaa-projects/logs/cron.log 2>&1
```

---

## 8. System Prompt File (`prompts/oorjaa_system.txt`)

**Key requirements:**
- Load once at startup, cache in memory
- Include all project descriptions, materials, services
- Define voice, boundaries, conversation flow
- Include sample responses for common scenarios
- Emphasize bespoke/custom work over off-the-shelf sales

---

## 9. Testing Plan

### 9.1 Unit Tests (`tests/test_webhook.py`)

```python
import unittest
from app import app

class WebhookTests(unittest.TestCase):
    def setUp(self):
        self.app = app.test_client()
    
    def test_verification(self):
        """Test Meta webhook verification."""
        response = self.app.get('/webhook?hub.mode=subscribe&hub.verify_token=test-token&hub.challenge=12345')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, b'12345')
    
    def test_inbound_message(self):
        """Test receiving and processing inbound message."""
        payload = {
            "object": "whatsapp_business_account",
            "entry": [{
                "changes": [{
                    "value": {
                        "messages": [{
                            "from": "919876543210",
                            "id": "wamid.test",
                            "type": "text",
                            "text": {"body": "Hello, I'm looking for lighting design for my restaurant"}
                        }]
                    }
                }]
            }]
        }
        response = self.app.post('/webhook', json=payload)
        self.assertEqual(response.status_code, 200)
    
    def test_opt_out(self):
        """Test STOP handling."""
        pass
    
    def test_budget_escalation(self):
        """Test budget inquiry bypasses LLM."""
        pass
```

### 9.2 Manual Testing Checklist

| Test | Input | Expected Behavior |
|------|-------|-------------------|
| Welcome | Form submission | Receives welcome message, stage = `welcomed` |
| Discovery | "I'm renovating my living room" | Asks about space, stage = `discovering_project` |
| Space assessment | "It's 400 sqft with high ceilings" | Asks about light, use, palette, stage = `space_assessment` |
| Portfolio | "Show me restaurant projects" | Sends project images, stage = `portfolio_shown` |
| Budget | "How much will this cost?" | Escalates to human, stage = `budget_discussed` |
| Visit | "Can you come to the site?" | Escalates to human, stage = `site_visit_scheduled` |
| Project start | "I want to commission a piece" | Escalates to human, stage = `human_handoff` |
| Resting | "Not now" | Sets DND +30 days, stage = `resting` |
| Opt-out | "Stop" | Opts out, no further contact |

---

## 10. Future Multi-Brand Extension

When adding Brand B (e.g., Slurrp Farm):

```python
# config.py
BRAND_CONFIGS = {
    'oorjaa_projects': {
        'phone_number_id': os.environ['WA_PHONE_ID_OORJAA'],
        'access_token': os.environ['WA_TOKEN_OORJAA'],
        'system_prompt': 'prompts/oorjaa_system.txt',
        'pipedrive_key': os.environ['PIPEDRIVE_KEY_OORJAA'],
        'db_table_prefix': 'oorjaa_projects_'
    },
    'slurrpfarm': {
        'phone_number_id': os.environ['WA_PHONE_ID_SLURRP'],
        'access_token': os.environ['WA_TOKEN_SLURRP'],
        'system_prompt': 'prompts/slurrpfarm_system.txt',
        'pipedrive_key': os.environ['PIPEDRIVE_KEY_SLURRP'],
        'db_table_prefix': 'slurrpfarm_'
    }
}
```

---

## 11. Success Metrics

| Metric | Target | Measurement |
|--------|--------|-------------|
| Response relevance | >90% | Manual review of 20 conversations/week |
| Human escalation rate | 20-35% | Pipedrive tasks created / total conversations |
| Opt-out rate | <5% | Opt-outs / total conversations |
| Resting-to-reactivation | >10% | Users who reply after resting touch |
| Site visit bookings | 2-5/month | Pipedrive deals in "Site Visit" stage |
| Proposal requests | 3-8/month | Conversations reaching `proposal_requested` |
| Conversation length | 5-15 turns | Average messages before close/escalation |

---

## 12. File Checklist for Kimi Code

Create these files on your VM. Kimi Code can generate each:

| # | File | Priority | Notes |
|---|------|----------|-------|
| 1 | `requirements.txt` | P0 | Flask, requests, python-dotenv |
| 2 | `.env` | P0 | Your actual keys (never commit) |
| 3 | `app.py` | P0 | Flask routes, webhook handlers |
| 4 | `config.py` | P0 | Environment loader, brand configs |
| 5 | `db/schema_postgres.sql` | P0 | PostgreSQL schema with project fields |
| 6 | `db/connection.py` | P0 | DB initialization, query helpers |
| 7 | `core/whatsapp_api.py` | P0 | Meta API send/receive |
| 8 | `core/llm_engine.py` | P0 | Moonshot API wrapper |
| 9 | `core/state_machine.py` | P0 | Project conversation logic |
| 10 | `core/media_manager.py` | P0 | Project portfolio search |
| 11 | `core/pipedrive_sync.py` | P1 | CRM integration |
| 12 | `prompts/oorjaa_system.txt` | P0 | Full system prompt |
| 13 | `static/oorjaa/projects.json` | P0 | Project portfolio data |
| 14 | `templates/admin_dashboard.html` | P2 | Simple conversation viewer |
| 15 | `tests/test_webhook.py` | P2 | Unit tests |
| 16 | `docs/DESIGN.md` | P0 | This document |

---

## 13. Command for Kimi Code

When you pass this to Kimi Code on your VM, use:

```
I need to build a WhatsApp AI concierge for Oorjaa Projects, a bespoke lighting design studio in Bangalore.
The design document is at ~/oorjaa-projects/docs/DESIGN.md.

This is a PROJECTS bot — it drives clients toward custom lighting commissions, site consultations,
and lighting design services. It does NOT sell off-the-shelf products.

Start with the core infrastructure:
1. Create the directory structure
2. Write requirements.txt and config.py
3. Implement db/schema.sql and db/connection.py
4. Implement core/whatsapp_api.py (Meta sandbox)
5. Implement core/llm_engine.py (Moonshot API)
6. Implement core/state_machine.py (project workflow logic)
7. Implement core/media_manager.py (project portfolio)
8. Write prompts/oorjaa_system.txt
9. Implement app.py with /webhook and /health routes
10. Create static/oorjaa/projects.json with example projects
11. Test with my own WhatsApp number in Meta sandbox

Do NOT implement Pipedrive or media manager yet — we'll add those after core works.
Focus on: one working end-to-end flow: form → WhatsApp → AI response → state tracking.

Hold off on questions until you've read the full DESIGN.md. Let me know when you're ready to start.
```

---

This document is complete and ready to pass to Kimi Code. It prioritizes the sandbox-to-production path, defines every module interface, and preserves the Oorjaa brand voice throughout.
