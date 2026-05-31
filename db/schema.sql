-- Conversations table: one row per project lead
CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    phone TEXT NOT NULL UNIQUE,           -- WhatsApp phone number (E.164 format)
    name TEXT,
    email TEXT,
    stage TEXT DEFAULT 'welcomed',         -- See state machine stages
    project_type TEXT,                     -- residential, commercial, hospitality, retail, landscape
    space_type TEXT,                       -- living room, dining, lobby, restaurant, hotel, etc.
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

-- Customer preference profile (structured, queryable)
CREATE TABLE IF NOT EXISTS customer_profiles (
    conversation_id INTEGER PRIMARY KEY,
    email TEXT,
    style_preferences TEXT DEFAULT '[]',
    material_preferences TEXT DEFAULT '[]',
    style_avoids TEXT DEFAULT '[]',
    material_avoids TEXT DEFAULT '[]',
    mood TEXT,
    budget_indication TEXT,
    timeline TEXT,
    decision_ecosystem TEXT,
    objections TEXT DEFAULT '[]',
    closing_readiness TEXT DEFAULT 'exploring',
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (conversation_id) REFERENCES conversations(id)
);

-- Conversation summaries for cross-session continuity
CREATE TABLE IF NOT EXISTS conversation_summaries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    summary TEXT NOT NULL,
    key_takeaways TEXT DEFAULT '[]',
    message_count INTEGER,
    start_time TIMESTAMP,
    end_time TIMESTAMP,
    FOREIGN KEY (conversation_id) REFERENCES conversations(id)
);

-- Project-level interaction tracking
CREATE TABLE IF NOT EXISTS project_interactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    project_id TEXT NOT NULL,
    interaction_type TEXT CHECK(interaction_type IN ('shown', 'liked', 'disliked', 'asked_about', 'shared')),
    context TEXT,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (conversation_id) REFERENCES conversations(id)
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id);
CREATE INDEX IF NOT EXISTS idx_events_conversation ON events(conversation_id);
CREATE INDEX IF NOT EXISTS idx_conversations_stage ON conversations(stage);
CREATE INDEX IF NOT EXISTS idx_project_interactions_conversation ON project_interactions(conversation_id);
CREATE INDEX IF NOT EXISTS idx_conversation_summaries_conversation ON conversation_summaries(conversation_id);
