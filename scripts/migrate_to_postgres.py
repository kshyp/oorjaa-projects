#!/usr/bin/env python3
"""Migrate data from SQLite to PostgreSQL."""

import json
import sqlite3
import os
import sys

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import psycopg2
from psycopg2.extras import RealDictCursor

SQLITE_DB = "oorjaa-projects.db"
PG_URL = os.environ.get("DATABASE_URL", "")
if not PG_URL:
    print("ERROR: Set DATABASE_URL env var before running migration")
    sys.exit(1)


def migrate():
    print("Connecting to SQLite...")
    sqlite_conn = sqlite3.connect(SQLITE_DB)
    sqlite_conn.row_factory = sqlite3.Row
    sqlite_cur = sqlite_conn.cursor()

    print("Connecting to PostgreSQL...")
    pg_conn = psycopg2.connect(PG_URL)
    pg_cur = pg_conn.cursor()

    # Create PostgreSQL schema
    print("Creating PostgreSQL schema...")
    with open("db/schema_postgres.sql", "r") as f:
        pg_cur.execute(f.read())
    pg_conn.commit()

    # Migrate conversations
    print("Migrating conversations...")
    sqlite_cur.execute("SELECT * FROM conversations")
    rows = sqlite_cur.fetchall()
    for row in rows:
        d = dict(row)
        pg_cur.execute(
            """
            INSERT INTO conversations (id, phone, name, email, stage, project_type, space_type, budget_range, timeline, site_location, context, opt_out, do_not_disturb_until, quality_rating, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (
                d["id"], d["phone"], d.get("name"), d.get("email"), d["stage"],
                d.get("project_type"), d.get("space_type"), d.get("budget_range"),
                d.get("timeline"), d.get("site_location"), d.get("context", "{}"),
                bool(d.get("opt_out", 0)), d.get("do_not_disturb_until"),
                d.get("quality_rating", "unknown"), d.get("created_at"), d.get("updated_at"),
            ),
        )
    pg_conn.commit()
    print(f"  Migrated {len(rows)} conversations")

    # Migrate messages
    print("Migrating messages...")
    sqlite_cur.execute("SELECT * FROM messages")
    rows = sqlite_cur.fetchall()
    for row in rows:
        d = dict(row)
        pg_cur.execute(
            """
            INSERT INTO messages (id, conversation_id, direction, content_type, content, caption, media_url, timestamp)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING
            """,
            (
                d["id"], d["conversation_id"], d["direction"], d.get("content_type", "text"),
                d["content"], d.get("caption"), d.get("media_url"), d.get("timestamp"),
            ),
        )
    pg_conn.commit()
    print(f"  Migrated {len(rows)} messages")

    # Migrate events
    print("Migrating events...")
    sqlite_cur.execute("SELECT * FROM events")
    rows = sqlite_cur.fetchall()
    for row in rows:
        d = dict(row)
        pg_cur.execute(
            """
            INSERT INTO events (id, conversation_id, event_type, old_value, new_value, metadata, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING
            """,
            (
                d["id"], d["conversation_id"], d["event_type"], d.get("old_value"),
                d.get("new_value"), d.get("metadata", "{}"), d.get("created_at"),
            ),
        )
    pg_conn.commit()
    print(f"  Migrated {len(rows)} events")

    # Migrate customer_profiles
    print("Migrating customer_profiles...")
    sqlite_cur.execute("SELECT * FROM customer_profiles")
    rows = sqlite_cur.fetchall()
    for row in rows:
        d = dict(row)
        pg_cur.execute(
            """
            INSERT INTO customer_profiles (conversation_id, email, style_preferences, material_preferences, style_avoids, material_avoids, mood, budget_indication, timeline, decision_ecosystem, objections, closing_readiness, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (conversation_id) DO NOTHING
            """,
            (
                d["conversation_id"], d.get("email"), d.get("style_preferences", "[]"),
                d.get("material_preferences", "[]"), d.get("style_avoids", "[]"),
                d.get("material_avoids", "[]"), d.get("mood"), d.get("budget_indication"),
                d.get("timeline"), d.get("decision_ecosystem"), d.get("objections", "[]"),
                d.get("closing_readiness", "exploring"), d.get("updated_at"),
            ),
        )
    pg_conn.commit()
    print(f"  Migrated {len(rows)} profiles")

    # Migrate conversation_summaries
    print("Migrating conversation_summaries...")
    sqlite_cur.execute("SELECT * FROM conversation_summaries")
    rows = sqlite_cur.fetchall()
    for row in rows:
        d = dict(row)
        pg_cur.execute(
            """
            INSERT INTO conversation_summaries (id, conversation_id, summary, key_takeaways, message_count, start_time, end_time)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING
            """,
            (
                d["id"], d["conversation_id"], d["summary"], d.get("key_takeaways", "[]"),
                d.get("message_count"), d.get("start_time"), d.get("end_time"),
            ),
        )
    pg_conn.commit()
    print(f"  Migrated {len(rows)} summaries")

    # Migrate project_interactions
    print("Migrating project_interactions...")
    sqlite_cur.execute("SELECT * FROM project_interactions")
    rows = sqlite_cur.fetchall()
    for row in rows:
        d = dict(row)
        pg_cur.execute(
            """
            INSERT INTO project_interactions (id, conversation_id, project_id, interaction_type, context, timestamp)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING
            """,
            (
                d["id"], d["conversation_id"], d["project_id"], d["interaction_type"],
                d.get("context"), d.get("timestamp"),
            ),
        )
    pg_conn.commit()
    print(f"  Migrated {len(rows)} interactions")

    # Reset sequences so new inserts get correct IDs
    print("Resetting sequences...")
    for table in ["conversations", "messages", "events", "conversation_summaries", "project_interactions"]:
        pg_cur.execute(f"SELECT MAX(id) FROM {table}")
        max_id = pg_cur.fetchone()[0] or 0
        pg_cur.execute(f"SELECT setval('{table}_id_seq', %s, true)", (max_id,))
    pg_conn.commit()

    sqlite_conn.close()
    pg_conn.close()
    print("Migration complete!")


if __name__ == "__main__":
    migrate()
