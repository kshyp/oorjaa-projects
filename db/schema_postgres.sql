-- PostgreSQL schema for Oorjaa Projects

CREATE TABLE IF NOT EXISTS conversations (
    id SERIAL PRIMARY KEY,
    phone TEXT NOT NULL UNIQUE,
    name TEXT,
    email TEXT,
    stage TEXT DEFAULT 'welcomed',
    project_type TEXT,
    space_type TEXT,
    budget_range TEXT,
    timeline TEXT,
    site_location TEXT,
    context JSONB DEFAULT '{}',
    opt_out BOOLEAN DEFAULT FALSE,
    do_not_disturb_until TIMESTAMP,
    quality_rating TEXT DEFAULT 'unknown',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS messages (
    id SERIAL PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id),
    direction TEXT NOT NULL CHECK(direction IN ('inbound', 'outbound')),
    content_type TEXT DEFAULT 'text' CHECK(content_type IN ('text', 'image', 'video', 'document', 'audio')),
    content TEXT NOT NULL,
    caption TEXT,
    media_url TEXT,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS events (
    id SERIAL PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id),
    event_type TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS customer_profiles (
    conversation_id INTEGER PRIMARY KEY REFERENCES conversations(id),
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
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS conversation_summaries (
    id SERIAL PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id),
    summary TEXT NOT NULL,
    key_takeaways TEXT DEFAULT '[]',
    message_count INTEGER,
    start_time TIMESTAMP,
    end_time TIMESTAMP
);

CREATE TABLE IF NOT EXISTS project_interactions (
    id SERIAL PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id),
    project_id TEXT NOT NULL,
    interaction_type TEXT CHECK(interaction_type IN ('shown', 'liked', 'disliked', 'asked_about', 'shared')),
    context TEXT,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS processed_messages (
    meta_msg_id TEXT PRIMARY KEY,
    processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_processed_messages_time ON processed_messages(processed_at);

CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id);
CREATE INDEX IF NOT EXISTS idx_events_conversation ON events(conversation_id);
CREATE INDEX IF NOT EXISTS idx_conversations_stage ON conversations(stage);
CREATE INDEX IF NOT EXISTS idx_project_interactions_conversation ON project_interactions(conversation_id);
CREATE INDEX IF NOT EXISTS idx_conversation_summaries_conversation ON conversation_summaries(conversation_id);
