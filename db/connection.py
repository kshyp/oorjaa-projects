"""Database initialization and query helpers for Oorjaa Projects.

Supports both SQLite (development) and PostgreSQL (production).
Set DATABASE_URL env var to switch to PostgreSQL, e.g.:
    postgresql://oorjaa:password@localhost:5433/oorjaa_projects
"""

import json
import logging
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

logger = logging.getLogger(__name__)

DB_PATH = "oorjaa-projects.db"
DATABASE_URL = os.environ.get("DATABASE_URL", "")

# ---------------------------------------------------------------------------
# DB adapter helpers
# ---------------------------------------------------------------------------


def _is_postgres() -> bool:
    return DATABASE_URL.startswith("postgresql://") or DATABASE_URL.startswith("postgres://")


def get_db() -> Any:
    """Return a database connection (SQLite or PostgreSQL)."""
    if _is_postgres():
        import psycopg2
        from psycopg2.extras import RealDictCursor

        conn = psycopg2.connect(DATABASE_URL)
        conn.cursor_factory = RealDictCursor
        return conn
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _ph(count: int = 1) -> str | list[str]:
    """Return placeholder(s) for the current DB backend."""
    if _is_postgres():
        if count == 1:
            return "%s"
        return ["%s"] * count
    if count == 1:
        return "?"
    return ["?"] * count


def _lastrowid(cursor: Any) -> int:
    """Return the last inserted row id."""
    if _is_postgres():
        # PostgreSQL RETURNING id was used; fetch it
        row = cursor.fetchone()
        return row["id"] if row else 0
    return cursor.lastrowid


def _close(conn: Any) -> None:
    """Close connection."""
    conn.close()


# ---------------------------------------------------------------------------
# Schema init
# ---------------------------------------------------------------------------


def init_db() -> None:
    if _is_postgres():
        conn = get_db()
        cursor = conn.cursor()
        with open("db/schema_postgres.sql", "r") as f:
            cursor.execute(f.read())
        conn.commit()
        _close(conn)
        return
    conn = get_db()
    with open("db/schema.sql", "r") as f:
        conn.executescript(f.read())
    conn.commit()
    _close(conn)


def run_migrations() -> None:
    """Run idempotent schema migrations for new tables on existing DBs."""
    conn = get_db()
    cursor = conn.cursor()

    if _is_postgres():
        # PostgreSQL schema is created fresh via schema_postgres.sql
        # Additional migrations can be added here
        _close(conn)
        return

    # SQLite migrations
    cursor.execute("""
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
        )
    """)
    try:
        cursor.execute("ALTER TABLE customer_profiles ADD COLUMN email TEXT")
    except Exception:
        pass

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS conversation_summaries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER NOT NULL,
            summary TEXT NOT NULL,
            key_takeaways TEXT DEFAULT '[]',
            message_count INTEGER,
            start_time TIMESTAMP,
            end_time TIMESTAMP,
            FOREIGN KEY (conversation_id) REFERENCES conversations(id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS project_interactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER NOT NULL,
            project_id TEXT NOT NULL,
            interaction_type TEXT CHECK(interaction_type IN ('shown', 'liked', 'disliked', 'asked_about', 'shared')),
            context TEXT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (conversation_id) REFERENCES conversations(id)
        )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_project_interactions_conversation ON project_interactions(conversation_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_conversation_summaries_conversation ON conversation_summaries(conversation_id)")

    conn.commit()
    _close(conn)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_json_loads(value: Any, default: Any = None) -> Any:
    """Parse JSON if value is a string, otherwise return as-is (e.g. PostgreSQL JSONB)."""
    if value is None:
        return default if default is not None else {}
    if isinstance(value, dict):
        return value
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return default if default is not None else {}
    return default if default is not None else {}


def _adapt_json(value: Any) -> str:
    if isinstance(value, dict):
        return json.dumps(value)
    return value


# ---------------------------------------------------------------------------
# Conversation helpers
# ---------------------------------------------------------------------------


def get_conversation_by_id(conversation_id: int) -> dict | None:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(f"SELECT * FROM conversations WHERE id = {_ph()}", (conversation_id,))
    row = cursor.fetchone()
    _close(conn)
    if not row:
        return None
    conv = dict(row)
    conv["context"] = _safe_json_loads(conv.get("context"), {})
    return conv


def get_or_create_conversation(phone: str) -> dict:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(f"SELECT * FROM conversations WHERE phone = {_ph()}", (phone,))
    row = cursor.fetchone()
    if row:
        conv = dict(row)
        conv["context"] = _safe_json_loads(conv.get("context"), {})
        _close(conn)
        return conv

    if _is_postgres():
        cursor.execute(
            f"INSERT INTO conversations (phone, stage, context) VALUES ({_ph()}, {_ph()}, {_ph()}) RETURNING id",
            (phone, "welcomed", "{}"),
        )
        conversation_id = _lastrowid(cursor)
    else:
        cursor.execute(
            f"INSERT INTO conversations (phone, stage, context) VALUES ({_ph()}, {_ph()}, {_ph()})",
            (phone, "welcomed", "{}"),
        )
        conversation_id = _lastrowid(cursor)
        conn.commit()
        cursor.execute(f"SELECT * FROM conversations WHERE id = {_ph()}", (conversation_id,))
        row = cursor.fetchone()
        conv = dict(row)
        conv["context"] = _safe_json_loads(conv.get("context"), {})
        _close(conn)
        return conv

    cursor.execute(f"SELECT * FROM conversations WHERE id = {_ph()}", (conversation_id,))
    row = cursor.fetchone()
    conv = dict(row)
    conv["context"] = _safe_json_loads(conv.get("context"), {})
    conn.commit()
    _close(conn)
    return conv


def update_conversation(phone: str, **fields: Any) -> None:
    conn = get_db()
    cursor = conn.cursor()
    allowed = {
        "name",
        "email",
        "stage",
        "project_type",
        "space_type",
        "budget_range",
        "timeline",
        "site_location",
        "context",
        "opt_out",
        "do_not_disturb_until",
        "quality_rating",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        _close(conn)
        return
    # Normalize boolean fields for PostgreSQL compatibility
    if "opt_out" in updates and isinstance(updates["opt_out"], int):
        updates["opt_out"] = bool(updates["opt_out"])
    if "context" in updates and isinstance(updates["context"], dict):
        updates["context"] = json.dumps(updates["context"])
    updates["updated_at"] = _now()
    columns = ", ".join(f"{k} = {_ph()}" for k in updates)
    values = list(updates.values()) + [phone]
    cursor.execute(f"UPDATE conversations SET {columns} WHERE phone = {_ph()}", values)
    conn.commit()
    _close(conn)


# ---------------------------------------------------------------------------
# Message helpers
# ---------------------------------------------------------------------------


def add_message(
    conversation_id: int,
    direction: str,
    content: str,
    content_type: str = "text",
    caption: str | None = None,
    media_url: str | None = None,
) -> None:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        f"""
        INSERT INTO messages (conversation_id, direction, content_type, content, caption, media_url)
        VALUES ({_ph()}, {_ph()}, {_ph()}, {_ph()}, {_ph()}, {_ph()})
        """,
        (conversation_id, direction, content_type, content, caption, media_url),
    )
    conn.commit()
    _close(conn)


def get_recent_messages(conversation_id: int, limit: int = 10) -> list[dict]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        f"""
        SELECT * FROM messages
        WHERE conversation_id = {_ph()}
        ORDER BY timestamp DESC
        LIMIT {_ph()}
        """,
        (conversation_id, limit),
    )
    rows = cursor.fetchall()
    _close(conn)
    messages = []
    for row in reversed(rows):
        d = dict(row)
        d["context"] = _safe_json_loads(d.get("context"), {})
        messages.append(d)
    return messages


# ---------------------------------------------------------------------------
# Event helpers
# ---------------------------------------------------------------------------


def log_event(
    conversation_id: int,
    event_type: str,
    old_value: str | None = None,
    new_value: str | None = None,
    metadata: dict | None = None,
) -> None:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        f"""
        INSERT INTO events (conversation_id, event_type, old_value, new_value, metadata)
        VALUES ({_ph()}, {_ph()}, {_ph()}, {_ph()}, {_ph()})
        """,
        (conversation_id, event_type, old_value, new_value, json.dumps(metadata or {})),
    )
    conn.commit()
    _close(conn)


# ---------------------------------------------------------------------------
# Active conversations
# ---------------------------------------------------------------------------


def get_active_conversations() -> list[dict]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT * FROM conversations
        WHERE stage NOT IN ('closed_won', 'closed_lost', 'human_handoff', 'site_visit_scheduled')
        AND NOT opt_out
        ORDER BY updated_at DESC
        """
    )
    rows = cursor.fetchall()
    _close(conn)
    conversations = []
    for row in rows:
        d = dict(row)
        d["context"] = _safe_json_loads(d.get("context"), {})
        conversations.append(d)
    return conversations


# ---------------------------------------------------------------------------
# Customer profile helpers
# ---------------------------------------------------------------------------


def get_customer_profile(conversation_id: int) -> dict | None:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(f"SELECT * FROM customer_profiles WHERE conversation_id = {_ph()}", (conversation_id,))
    row = cursor.fetchone()
    _close(conn)
    if not row:
        return None
    profile = dict(row)
    for key in ["style_preferences", "material_preferences", "style_avoids", "material_avoids", "objections"]:
        profile[key] = _safe_json_loads(profile.get(key), [])
    return profile


def upsert_customer_profile(conversation_id: int, profile: dict) -> None:
    conn = get_db()
    cursor = conn.cursor()
    fields = {
        "email": profile.get("email"),
        "style_preferences": json.dumps(profile.get("style_preferences", [])),
        "material_preferences": json.dumps(profile.get("material_preferences", [])),
        "style_avoids": json.dumps(profile.get("style_avoids", [])),
        "material_avoids": json.dumps(profile.get("material_avoids", [])),
        "mood": profile.get("mood"),
        "budget_indication": profile.get("budget_indication"),
        "timeline": profile.get("timeline"),
        "decision_ecosystem": profile.get("decision_ecosystem"),
        "objections": json.dumps(profile.get("objections", [])),
        "closing_readiness": profile.get("closing_readiness", "exploring"),
        "updated_at": _now(),
    }
    columns = ", ".join(fields.keys())
    placeholders = ", ".join([_ph()] * len(fields))
    update_clause = ", ".join([f"{k} = EXCLUDED.{k}" for k in fields.keys()])
    values = list(fields.values())
    cursor.execute(
        f"""
        INSERT INTO customer_profiles (conversation_id, {columns})
        VALUES ({_ph()}, {placeholders})
        ON CONFLICT (conversation_id) DO UPDATE SET {update_clause}
        """,
        [conversation_id] + values,
    )
    conn.commit()
    _close(conn)


# ---------------------------------------------------------------------------
# Conversation summary helpers
# ---------------------------------------------------------------------------


def get_latest_summary(conversation_id: int) -> dict | None:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        f"""
        SELECT * FROM conversation_summaries
        WHERE conversation_id = {_ph()}
        ORDER BY end_time DESC
        LIMIT {_ph()}
        """,
        (conversation_id, 1),
    )
    row = cursor.fetchone()
    _close(conn)
    if not row:
        return None
    summary = dict(row)
    summary["key_takeaways"] = _safe_json_loads(summary.get("key_takeaways"), [])
    return summary


def save_conversation_summary(conversation_id: int, summary: str, key_takeaways: list, message_count: int, start_time: str, end_time: str) -> None:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        f"""
        INSERT INTO conversation_summaries (conversation_id, summary, key_takeaways, message_count, start_time, end_time)
        VALUES ({_ph()}, {_ph()}, {_ph()}, {_ph()}, {_ph()}, {_ph()})
        """,
        (conversation_id, summary, json.dumps(key_takeaways), message_count, start_time, end_time),
    )
    conn.commit()
    _close(conn)


# ---------------------------------------------------------------------------
# Project interaction helpers
# ---------------------------------------------------------------------------


def log_project_interaction(conversation_id: int, project_id: str, interaction_type: str, context: str | None = None) -> None:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        f"""
        INSERT INTO project_interactions (conversation_id, project_id, interaction_type, context)
        VALUES ({_ph()}, {_ph()}, {_ph()}, {_ph()})
        """,
        (conversation_id, project_id, interaction_type, context),
    )
    conn.commit()
    _close(conn)


def get_project_interactions(conversation_id: int) -> list[dict]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        f"""
        SELECT * FROM project_interactions
        WHERE conversation_id = {_ph()}
        ORDER BY timestamp DESC
        """,
        (conversation_id,),
    )
    rows = cursor.fetchall()
    _close(conn)
    return [dict(row) for row in rows]


# ---------------------------------------------------------------------------
# Message history helpers
# ---------------------------------------------------------------------------


def get_messages_for_conversation(conversation_id: int, limit: int = 100) -> list[dict]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        f"""
        SELECT * FROM messages
        WHERE conversation_id = {_ph()}
        ORDER BY timestamp DESC
        LIMIT {_ph()}
        """,
        (conversation_id, limit),
    )
    rows = cursor.fetchall()
    _close(conn)
    return [dict(row) for row in reversed(rows)]


# ---------------------------------------------------------------------------
# Stats helpers
# ---------------------------------------------------------------------------


def _fetch_count(cursor) -> int:
    row = cursor.fetchone()
    if row is None:
        return 0
    if _is_postgres():
        return row.get("count", 0)
    return row[0]


def get_conversation_stats() -> dict:
    conn = get_db()
    cursor = conn.cursor()
    stats = {}

    cursor.execute("SELECT COUNT(*) as count FROM conversations")
    stats["total_conversations"] = _fetch_count(cursor)

    cursor.execute("SELECT COUNT(*) as count FROM messages")
    stats["total_messages"] = _fetch_count(cursor)

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    cursor.execute(
        f"SELECT COUNT(*) as count FROM messages WHERE DATE(timestamp) = {_ph()}",
        (today,),
    )
    stats["messages_today"] = _fetch_count(cursor)

    cursor.execute("""
        SELECT stage, COUNT(*) as count
        FROM conversations
        GROUP BY stage
    """)
    stats["by_stage"] = {row["stage"]: row["count"] for row in cursor.fetchall()}

    from core import lead_scoring
    cursor.execute("SELECT * FROM conversations")
    pipedrive_labels = {"Hot": 0, "Warm": 0, "Cold": 0}
    conv_rows = cursor.fetchall()
    recent_conversations = []
    for row in conv_rows:
        conv = dict(row)
        try:
            ctx = _safe_json_loads(conv.get("context"), {})
        except Exception:
            ctx = {}
        profile = get_customer_profile(conv["id"]) or {}
        try:
            score = lead_scoring.compute_call_readiness(profile, ctx)
        except Exception:
            score = 0
        if score >= 60:
            pipedrive_labels["Hot"] += 1
            conv["pipedrive_label"] = "Hot"
        elif score >= 40:
            pipedrive_labels["Warm"] += 1
            conv["pipedrive_label"] = "Warm"
        else:
            pipedrive_labels["Cold"] += 1
            conv["pipedrive_label"] = "Cold"
        conv["call_score"] = score
        recent_conversations.append(conv)
    stats["by_pipedrive_label"] = pipedrive_labels
    recent_conversations.sort(key=lambda x: x.get("updated_at") or "", reverse=True)
    stats["recent_conversations"] = recent_conversations[:50]

    cursor.execute("""
        SELECT COUNT(*) as count FROM conversations
        WHERE stage IN ('human_handoff', 'site_visit_scheduled')
    """)
    stats["handoffs"] = _fetch_count(cursor)

    cursor.execute("""
        SELECT m.*, c.phone, c.name
        FROM messages m
        JOIN conversations c ON m.conversation_id = c.id
        ORDER BY m.timestamp DESC
        LIMIT 30
    """)
    stats["recent_messages"] = [dict(row) for row in cursor.fetchall()]

    _close(conn)
    return stats


# ---------------------------------------------------------------------------
# Time-range message helpers
# ---------------------------------------------------------------------------


def get_messages_since(conversation_id: int, since_timestamp: str) -> list[dict]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        f"""
        SELECT * FROM messages
        WHERE conversation_id = {_ph()} AND timestamp > {_ph()}
        ORDER BY timestamp ASC
        """,
        (conversation_id, since_timestamp),
    )
    rows = cursor.fetchall()
    _close(conn)
    messages = []
    for row in rows:
        d = dict(row)
        d["context"] = _safe_json_loads(d.get("context"), {})
        messages.append(d)
    return messages
