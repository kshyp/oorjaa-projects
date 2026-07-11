"""Flask entry point for Oorjaa Projects WhatsApp Concierge."""

import json
import logging
import os
import sys
import threading
import time
from datetime import datetime, timezone

from flask import Flask, jsonify, request, send_from_directory

import config
import db.connection as db
from core import state_machine, whatsapp_api

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("logs/app.log"),
    ],
)
logger = logging.getLogger(__name__)

# Validate critical config before starting
config.validate()

# Ensure DB is initialized and migrations are applied
db.init_db()
db.run_migrations()

app = Flask(__name__)
app.secret_key = config.SECRET_KEY

# Per-phone debounce buffer for rapid-fire message batching
_pending_messages: dict[str, dict] = {}
_pending_timers: dict[str, threading.Timer] = {}

# Debounce window in seconds
DEBOUNCE_SECONDS = 3


@app.route("/health", methods=["GET"])
def health():
    return jsonify(
        {
            "status": "ok",
            "version": "2.0.0",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    )


@app.route("/webhook", methods=["GET"])
def verify():
    """Meta webhook verification."""
    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")

    result = whatsapp_api.verify_webhook(mode, token, challenge)
    if result is not None:
        logger.info("Webhook verified successfully")
        return result, 200
    logger.warning("Webhook verification failed")
    return "Forbidden", 403


def _process_message_async(phone: str, text: str, base_url: str, customer_name: str = "", form_data: dict | None = None, media_info: dict | None = None, meta_msg_ids: list[str] | None = None) -> None:
    """Process a WhatsApp message in a background thread.

    Assumes the caller has already acquired the per-phone processing lock.
    Deduplicates by Meta message IDs to prevent duplicate processing.
    """
    import traceback

    # Deduplication: skip if ANY Meta message ID was already processed
    meta_msg_ids = meta_msg_ids or []
    for mid in meta_msg_ids:
        if mid and db.is_message_processed(mid):
            logger.info("Skipping duplicate Meta message %s for %s", mid, phone)
            return

    try:
        # Mark all message IDs as processed immediately so concurrent workers see them
        for mid in meta_msg_ids:
            if mid:
                db.mark_message_processed(mid)

        logger.info("Processing inbound message from %s: %s", phone, text)

        # Load or create conversation
        state = db.get_or_create_conversation(phone)
        conversation_id = state["id"]

        # Save customer name on first contact if provided by WhatsApp
        if customer_name and not state.get("name"):
            db.update_conversation(phone, name=customer_name)
            state["name"] = customer_name
            logger.info("Saved customer name for %s: %s", phone, customer_name)

        # If this is a WhatsApp Flow submission, extract and save structured data
        if form_data:
            _apply_form_data_to_profile(conversation_id, state, form_data)

        # Persist inbound message (with media metadata if present)
        image_path = None
        if media_info:
            media_type = media_info.get("type", "text")
            caption = media_info.get("caption") or ""
            media_id = media_info.get("media_id", "")
            mime_type = media_info.get("mime_type", "")
            ext = whatsapp_api._mime_to_extension(mime_type) if mime_type else "bin"
            filename = f"{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{media_id}.{ext}"
            local_dir = os.path.join("static", "user_media", str(conversation_id))
            local_path = os.path.join(local_dir, filename)
            local_url = f"{base_url}/media/user/{conversation_id}/{filename}"

            downloaded_path = None
            try:
                downloaded_path = whatsapp_api.download_media(media_id, local_path)
            except Exception as exc:
                logger.error("Failed to download media %s for conv %s: %s", media_id, conversation_id, exc)

            if downloaded_path:
                db.add_message(
                    state["id"], "inbound", text or "(media)",
                    content_type=media_type,
                    caption=caption or None,
                    media_url=local_url,
                )
                logger.info("Stored inbound %s for conv %s: %s", media_type, conversation_id, local_url)
                # Pass image path to Claude Vision for analysis
                if media_type == "image":
                    image_path = downloaded_path
            else:
                db.add_message(
                    state["id"], "inbound", text or "(media)",
                    content_type=media_type,
                    caption=caption or None,
                )
                logger.warning("Stored inbound %s metadata without download for conv %s", media_type, conversation_id)
        else:
            db.add_message(state["id"], "inbound", text or "(media)", content_type="text")

        # Process through state machine
        result = state_machine.process_message(state, text, base_url=base_url, image_path=image_path)
        logger.info("State machine result: action=%s stage=%s", result.get("action"), state.get("stage"))

        # Send response
        response_text = result.get("response")
        action = result.get("action")
        logger.info("Response text length=%s action=%s", len(response_text) if response_text else 0, action)

        # Proactive catalog documents — can accompany any action
        for doc in result.get("documents", []):
            try:
                logger.info("Sending document to %s: %s", phone, doc.get("filename", "")[:50])
                whatsapp_api.send_document_message(phone, doc["url"], doc.get("filename", "catalog.pdf"), doc.get("caption", ""))
                db.add_message(state["id"], "outbound", doc.get("caption", ""), content_type="document", media_url=doc["url"])
                logger.info("Document sent successfully to %s", phone)
            except Exception as exc:
                logger.error("Failed to send document to %s: %s", phone, exc)
        # Legacy single-document support
        if result.get("document") and not result.get("documents"):
            doc = result["document"]
            try:
                logger.info("Sending document to %s: %s", phone, doc.get("filename", "")[:50])
                whatsapp_api.send_document_message(phone, doc["url"], doc.get("filename", "catalog.pdf"), doc.get("caption", ""))
                db.add_message(state["id"], "outbound", doc.get("caption", ""), content_type="document", media_url=doc["url"])
                logger.info("Document sent successfully to %s", phone)
            except Exception as exc:
                logger.error("Failed to send document to %s: %s", phone, exc)

        # Handle image sends
        if action == "send_images" and result.get("images"):
            for img in result["images"]:
                try:
                    logger.info("Sending image to %s: %s", phone, img.get("caption", "")[:50])
                    whatsapp_api.send_image_message(phone, img["url"], img.get("caption", ""))
                    db.add_message(state["id"], "outbound", img.get("caption", ""), content_type="image", media_url=img["url"])
                    logger.info("Image sent successfully to %s", phone)
                except Exception as exc:
                    logger.error("Failed to send image to %s: %s", phone, exc)
            # Also send the text response if present
            if response_text:
                try:
                    logger.info("Sending text to %s: %s...", phone, response_text[:60])
                    whatsapp_api.send_text_message(phone, response_text)
                    db.add_message(state["id"], "outbound", response_text, content_type="text")
                    logger.info("Text sent successfully to %s", phone)
                except Exception as exc:
                    logger.error("Failed to send text response to %s: %s", phone, exc)
        # Legacy: action=send_document without accompanying images
        elif action == "send_document":
            if response_text:
                try:
                    logger.info("Sending text to %s: %s...", phone, response_text[:60])
                    whatsapp_api.send_text_message(phone, response_text)
                    db.add_message(state["id"], "outbound", response_text, content_type="text")
                    logger.info("Text sent successfully to %s", phone)
                except Exception as exc:
                    logger.error("Failed to send text response to %s: %s", phone, exc)
        elif response_text:
            try:
                logger.info("Sending text to %s: %s...", phone, response_text[:60])
                whatsapp_api.send_text_message(phone, response_text)
                db.add_message(state["id"], "outbound", response_text, content_type="text")
                logger.info("Text sent successfully to %s", phone)
            except Exception as exc:
                logger.error("Failed to send response to %s: %s", phone, exc)
        else:
            logger.info("No response to send for %s (response_text is empty)", phone)
    except Exception as exc:
        logger.error("Unhandled exception in _process_message_async for %s: %s", phone, exc)
        logger.error(traceback.format_exc())


def _flush_pending_messages(phone: str) -> None:
    """Process batched messages after the debounce window expires.

    Acquires the per-phone lock before processing. If the lock is held by
    another worker, re-queues the batch for retry.
    """
    _pending_timers.pop(phone, None)

    pending = _pending_messages.get(phone)
    if not pending:
        return

    # Try to acquire lock before popping — if unavailable, re-queue
    acquired = db.acquire_processing_lock(phone)
    if not acquired:
        timer = threading.Timer(DEBOUNCE_SECONDS, _flush_pending_messages, args=(phone,))
        timer.daemon = True
        timer.start()
        _pending_timers[phone] = timer
        logger.info("Re-queueing batch for %s (lock held by another worker)", phone)
        return

    try:
        pending = _pending_messages.pop(phone, None)
        if not pending:
            return

        # Combine text from all messages in the batch
        texts = [m["text"] for m in pending["messages"] if m["text"]]
        combined_text = " ".join(texts)

        # Use the last media_info if any
        last_media = None
        for m in reversed(pending["messages"]):
            if m.get("media_info"):
                last_media = m["media_info"]
                break

        # Collect all Meta message IDs for deduplication
        all_msg_ids = [m.get("meta_msg_id", "") for m in pending["messages"]]

        # Use the first message's metadata (form_data, customer_name)
        _process_message_async(
            phone,
            combined_text or "(media)",
            pending["base_url"],
            pending.get("customer_name", ""),
            form_data=pending.get("form_data"),
            media_info=last_media,
            meta_msg_ids=all_msg_ids,
        )
    finally:
        db.release_processing_lock(phone)


def _apply_form_data_to_profile(conversation_id: int, state: dict, form_data: dict) -> None:
    """Extract Name, Email, Persona from WhatsApp Flow submission and update profile + context."""
    # Flexible field name matching — Meta Flow Builder field names vary by client setup
    def _find_value(*keys):
        for k in keys:
            for fk, fv in form_data.items():
                if fk.lower().replace("-", "_").replace(" ", "_") == k.lower():
                    return str(fv).strip()
        return None

    name = _find_value("name", "full_name", "fullname", "customer_name", "first_name", "firstname")
    email = _find_value("email", "email_address", "emailaddress", "e_mail", "mail")
    # The client's form uses "I am a.." as the persona field
    persona = _find_value(
        "persona", "persona_type", "personatype",
        "customer_type", "customertype", "type", "segment",
        "user_type", "usertype", "i_am_a", "i_am_a_",
        "who_are_you", "role", "category",
    )

    updates = {}
    context = state.get("context") or {}

    # Store the complete raw form submission for reference
    context["form_data"] = form_data

    if name and not state.get("name"):
        db.update_conversation(state["phone"], name=name)
        state["name"] = name
        updates["name"] = name

    if email:
        profile = db.get_customer_profile(conversation_id) or {}
        if not profile.get("email"):
            profile["email"] = email
            db.upsert_customer_profile(conversation_id, profile)
            updates["email"] = email

    if persona:
        context["client_persona"] = persona
        updates["persona"] = persona
        # Map persona to project type for lead scoring / template progress
        persona_lower = persona.lower()
        if any(k in persona_lower for k in ("architect", "builder", "designer", "interior")):
            context["detected_project_type"] = "commercial"
            updates["project_type"] = "commercial"
        elif any(k in persona_lower for k in ("homeowner", "home", "resident", "private")):
            context["detected_project_type"] = "residential"
            updates["project_type"] = "residential"
        elif any(k in persona_lower for k in ("hotel", "restaurant", "hospitality", "retail")):
            context["detected_project_type"] = "hospitality"
            updates["project_type"] = "hospitality"

    if updates:
        db.update_conversation(state["phone"], context=context)
        state["context"] = context
        logger.info("Applied WhatsApp Flow data for %s: %s", state["phone"], updates)


@app.route("/webhook", methods=["POST"])
def receive():
    """Receive incoming WhatsApp messages.

    Responds immediately with 200 OK to prevent Meta retries,
    then processes the message in a background thread.
    """
    data = request.get_json(silent=True) or {}
    message = whatsapp_api.parse_inbound_message(data)
    if not message:
        return jsonify({"status": "ignored"}), 200

    phone = message["from"]
    text = message["text"]
    customer_name = message.get("name", "")
    form_data = message.get("form_data", {})

    # Build base URL for media serving (ngrok or local)
    base_url = request.url_root.rstrip("/")
    if base_url.startswith("http://127.0.0.1") or base_url.startswith("http://localhost"):
        try:
            import requests
            tunnels = requests.get("http://localhost:4040/api/tunnels", timeout=5).json()
            base_url = tunnels["tunnels"][0]["public_url"]
        except Exception:
            pass

    media_info = message.get("media_info")
    meta_msg_id = message.get("id", "")

    # Debounce: if multiple messages arrive from the same phone within DEBOUNCE_SECONDS,
    # collect them and process as a single batch.
    now = time.time()
    if phone in _pending_messages:
        _pending_messages[phone]["messages"].append({"text": text, "media_info": media_info, "timestamp": now, "meta_msg_id": meta_msg_id})
        # Cancel old timer and start a new one
        old_timer = _pending_timers.pop(phone, None)
        if old_timer:
            old_timer.cancel()
        timer = threading.Timer(DEBOUNCE_SECONDS, _flush_pending_messages, args=(phone,))
        timer.daemon = True
        timer.start()
        _pending_timers[phone] = timer
        logger.info("Debouncing message from %s (total in batch: %s)", phone, len(_pending_messages[phone]["messages"]))
        return jsonify({"status": "accepted"}), 200

    # New pending entry
    _pending_messages[phone] = {
        "messages": [{"text": text, "media_info": media_info, "timestamp": now, "meta_msg_id": meta_msg_id}],
        "base_url": base_url,
        "customer_name": customer_name,
        "form_data": form_data,
    }
    timer = threading.Timer(DEBOUNCE_SECONDS, _flush_pending_messages, args=(phone,))
    timer.daemon = True
    timer.start()
    _pending_timers[phone] = timer

    return jsonify({"status": "accepted"}), 200


@app.route("/media/<path:filename>")
def serve_media(filename):
    """Serve project images from static/oorjaa/."""
    return send_from_directory("static/oorjaa", filename)


@app.route("/media/pdf/<file_id>")
def serve_pdf(file_id):
    """Proxy PDF downloads from Google Drive to keep API key hidden."""
    import requests

    api_key = config.GOOGLE_DRIVE_API_KEY
    if not api_key:
        return jsonify({"error": "Google Drive API key not configured"}), 500

    url = f"https://www.googleapis.com/drive/v3/files/{file_id}?alt=media&key={api_key}"
    try:
        resp = requests.get(url, stream=True, timeout=30)
        resp.raise_for_status()
        from flask import Response

        return Response(
            resp.iter_content(chunk_size=8192),
            content_type=resp.headers.get("content-type", "application/pdf"),
            headers={
                "Content-Disposition": f'inline; filename="{file_id}.pdf"',
            },
        )
    except Exception as exc:
        logger.error("Failed to proxy PDF %s: %s", file_id, exc)
        return jsonify({"error": "Failed to fetch PDF"}), 502


@app.route("/media/user/<int:conversation_id>/<path:filename>")
def serve_user_media(conversation_id, filename):
    """Serve user-uploaded media (images, documents, audio, video) from static/user_media/."""
    directory = os.path.join("static", "user_media", str(conversation_id))
    if not os.path.exists(os.path.join(directory, filename)):
        return jsonify({"error": "File not found"}), 404
    return send_from_directory(directory, filename)


@app.route("/admin", methods=["GET"])
def admin_dashboard():
    """Simple admin dashboard for monitoring conversations and service health."""
    token = request.args.get("key", "")
    if token != config.ADMIN_TOKEN:
        return "Unauthorized", 401

    # Health check
    health_status = {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}

    # Load stats
    try:
        stats = db.get_conversation_stats()
    except Exception as exc:
        stats = {
            "total_conversations": 0,
            "total_messages": 0,
            "messages_today": 0,
            "by_stage": {},
            "by_temperature": {},
            "handoffs": 0,
            "recent_conversations": [],
            "recent_messages": [],
        }
        health_status = {"status": f"db_error: {exc}", "timestamp": datetime.now(timezone.utc).isoformat()}

    # Conversation detail view
    detail_id = request.args.get("conversation")
    detail_messages = []
    detail_conv = None
    if detail_id:
        try:
            detail_conv = db.get_conversation_by_id(int(detail_id))
            if detail_conv:
                detail_messages = db.get_messages_for_conversation(int(detail_id), limit=200)
        except Exception:
            pass

    # Hot leads by space type & location
    hot_leads_by_space = _get_hot_leads_by_space_type()
    hot_leads_by_location = _get_hot_leads_by_location()

    html = _render_admin_html(health_status, stats, detail_conv, detail_messages, config.ADMIN_TOKEN, hot_leads_by_space, hot_leads_by_location)
    return html


def _get_hot_leads_by_space_type() -> dict:
    """Query hot leads and classify by space type for the admin dashboard."""
    from collections import defaultdict
    import json

    SPACE_TYPE_KEYWORDS = {
        "Home / Residential": [
            "home", "house", "residence", "residential", "villa", "apartment", "flat",
            "bungalow", "townhouse", "penthouse", "farmhouse", "living room", "bedroom",
            "dining room", "kitchen", "hall", "staircase", "foyer", "lobby", "balcony",
            "my home", "my house", "new house", "own house", "interior", "renovation",
            "personal", "family", "parents", "in-laws", "guest room", "study room",
        ],
        "Restaurant / Cafe / Bar": [
            "restaurant", "cafe", "coffee shop", "bar", "pub", "lounge", "bistro",
            "diner", "eatery", "food", "kitchen", "dining", "brewery", "winery",
            "bakery", "cloud kitchen", "dark kitchen", "qsr", "fast food",
        ],
        "Hotel / Resort / Hospitality": [
            "hotel", "resort", "hospitality", "guest house", "guesthouse", "homestay",
            "bnb", "airbnb", "boutique hotel", "5 star", "five star", "lodging",
            "inn", "motel", "hostel", "spa", "wellness center", "retreat",
            "club house", "clubhouse", "beach resort", "hill resort", "farm stay",
        ],
        "Office / Commercial / Retail": [
            "office", "commercial", "retail", "shop", "store", "showroom", "mall",
            "workspace", "co-working", "coworking", "corporate", "headquarters",
            "hq", "studio", "workplace", "it park", "business park", "startup",
            "salon", "clinic", "pharmacy", "diagnostic", "hospital", "medical",
            "gym", "fitness", "yoga", "wellness", "sports", "stadium",
        ],
        "Wedding / Event / Exhibition": [
            "wedding", "marriage", "event", "exhibition", "trade show", "fair",
            "conference", "banquet", "party", "celebration", "function hall",
            "community hall", "convention", "fest", "festival", "mela",
        ],
        "Architect / Designer / Project": [
            "architect", "architecture", "interior designer", "designer", "interior",
            "project", "consultant", "contractor", "builder", "developer",
            "real estate", "realtor", "construction", "civil", "structural",
            "landscape", "landscaping", "exterior", "facade", "elevation",
        ],
        "Bulk / Export / Dealer": [
            "bulk", "wholesale", "export", "importer", "dealer", "distributor",
            "reseller", "trader", "trading", "supplier", "vendor", "manufacturer",
            "factory", "production", "oem", "b2b", "corporate gift", "institutional",
            "project supplier", "project dealer", "lighting dealer", "lighting supplier",
            "buy in bulk", "large quantity", "moq", "container", "shipment",
        ],
        "Outdoor / Landscape / Garden": [
            "outdoor", "garden", "landscape", "terrace", "patio", "deck", "courtyard",
            "lawn", "park", "pathway", "driveway", "entrance", "gate", "boundary",
            "compound", "perimeter", "street", "public", "municipal",
        ],
    }

    def classify(text):
        if not text:
            return None
        lowered = text.lower()
        scores = defaultdict(int)
        for category, keywords in SPACE_TYPE_KEYWORDS.items():
            for kw in keywords:
                if kw in lowered:
                    scores[category] += 1
        return max(scores, key=scores.get) if scores else None

    try:
        conn = db.get_db()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, context
            FROM conversations
            WHERE (context->>'lead_temperature' = 'hot' OR stage = 'human_handoff')
              AND stage NOT IN ('out_of_scope', 'resting', 'closed_lost')
            ORDER BY id
        """)
        rows = cursor.fetchall()

        categories = defaultdict(list)
        unclassified = 0

        for row in rows:
            ctx = row["context"]
            if isinstance(ctx, str):
                ctx = json.loads(ctx)
            texts = [
                ctx.get("detected_project_type", ""),
                ctx.get("detected_space_type", ""),
            ]
            cursor.execute(
                "SELECT content, caption FROM messages WHERE conversation_id = %s ORDER BY timestamp DESC LIMIT 15",
                (row["id"],),
            )
            for m in cursor.fetchall():
                t = m["content"] or m["caption"] or ""
                if t and t != "(media)":
                    texts.append(t)
            combined = " ".join(texts)
            cat = classify(combined)
            if cat:
                categories[cat].append(row["id"])
            else:
                unclassified += 1
        conn.close()

        result = dict(categories)
        if unclassified:
            result["Unclassified"] = [""] * unclassified
        return result
    except Exception as exc:
        logger.warning("Hot lead classification failed: %s", exc)
        return {}


def _get_hot_leads_by_location() -> dict:
    """Query hot leads and group by detected location for the admin dashboard."""
    from collections import defaultdict
    import json

    try:
        conn = db.get_db()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT context
            FROM conversations
            WHERE (context->>'lead_temperature' = 'hot' OR stage = 'human_handoff')
              AND stage NOT IN ('out_of_scope', 'resting', 'closed_lost')
            ORDER BY id
        """)
        rows = cursor.fetchall()
        conn.close()

        locations = defaultdict(list)
        for row in rows:
            ctx = row["context"]
            if isinstance(ctx, str):
                ctx = json.loads(ctx)
            loc = ctx.get("detected_location", "").strip()
            if loc:
                locations[loc].append(row)
            else:
                locations["Unknown / Not specified"].append(row)
        return dict(locations)
    except Exception as exc:
        logger.warning("Hot lead location aggregation failed: %s", exc)
        return {}


def _fmt_ts(value):
    """Format a timestamp for display (handles both str and datetime)."""
    if not value:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value)[:19]


def _build_hot_leads_location_chart(hot_leads_by_location):
    if not hot_leads_by_location:
        return ""

    location_colors = [
        "#ef4444", "#f97316", "#f59e0b", "#84cc16", "#22c55e",
        "#10b981", "#06b6d4", "#3b82f6", "#6366f1", "#8b5cf6",
        "#a855f7", "#d946ef", "#ec4899", "#f43f5e",
    ]
    total = sum(len(v) for v in hot_leads_by_location.values())
    if total == 0:
        return ""

    sorted_items = sorted(hot_leads_by_location.items(), key=lambda x: -len(x[1]))
    bars = ""
    for i, (location, leads) in enumerate(sorted_items):
        count = len(leads)
        pct = (count / total) * 100
        color = location_colors[i % len(location_colors)]
        bars += f"""
        <div class="bar-row">
            <div class="bar-label">{location}</div>
            <div class="bar-track">
                <div class="bar-fill" style="width:{pct:.1f}%;background:{color};">{pct:.0f}%</div>
            </div>
            <div class="bar-count">{count}</div>
        </div>
        """

    return f"""
    <div class="section">
        <h2>Hot Leads by Location</h2>
        <p style="font-size:13px;color:#6b7280;margin-bottom:16px;">{total} hot leads grouped by detected city / region.</p>
        <div class="bar-chart">
            {bars}
        </div>
    </div>
    """


def _build_hot_leads_chart(hot_leads_by_space):
    if not hot_leads_by_space:
        return ""

    chart_colors = [
        "#3b82f6", "#8b5cf6", "#f59e0b", "#ec4899",
        "#10b981", "#06b6d4", "#22c55e", "#ef4444", "#6366f1",
    ]
    total = sum(len(v) for v in hot_leads_by_space.values())
    if total == 0:
        return ""

    sorted_items = sorted(hot_leads_by_space.items(), key=lambda x: -len(x[1]))
    bars = ""
    for i, (category, leads) in enumerate(sorted_items):
        count = len(leads)
        pct = (count / total) * 100
        color = chart_colors[i % len(chart_colors)]
        bars += f"""
        <div class="bar-row">
            <div class="bar-label">{category}</div>
            <div class="bar-track">
                <div class="bar-fill" style="width:{pct:.1f}%;background:{color};">{pct:.0f}%</div>
            </div>
            <div class="bar-count">{count}</div>
        </div>
        """

    return f"""
    <div class="section">
        <h2>Hot Leads by Space Type</h2>
        <p style="font-size:13px;color:#6b7280;margin-bottom:16px;">{total} hot leads classified by project type from conversation text.</p>
        <div class="bar-chart">
            {bars}
        </div>
    </div>
    """


def _render_admin_html(health, stats, detail_conv, detail_messages, token, hot_leads_by_space=None, hot_leads_by_location=None):
    stage_colors = {
        "welcomed": "#9ca3af",
        "discovering_project": "#3b82f6",
        "space_assessment": "#8b5cf6",
        "design_exploration": "#f59e0b",
        "portfolio_shown": "#10b981",
        "catalog_shown": "#06b6d4",
        "proposal_requested": "#ec4899",
        "site_visit_scheduled": "#6366f1",
        "budget_discussed": "#f97316",
        "human_handoff": "#ef4444",
        "out_of_scope": "#64748b",
        "resting": "#6b7280",
        "cold_nurture": "#a855f7",
        "closed_won": "#22c55e",
        "closed_lost": "#374151",
    }
    pipedrive_label_colors = {
        "Hot": "#ef4444",
        "Warm": "#f59e0b",
        "Cold": "#3b82f6",
        "Unknown": "#9ca3af",
    }

    # Discrepancy stats — use totals from all bot-created conversations
    discrepancy_counts = stats.get("discrepancy_counts", {"bot_over": 0, "bot_under": 0, "match": 0, "unknown": 0})
    conversations_rows = ""
    discrepancy_rows = ""
    for c in stats.get("recent_conversations", []):
        ctx = {}
        try:
            ctx = json.loads(c.get("context") or "{}")
        except Exception:
            pass
        bot_label = ctx.get("bot_label") or ctx.get("pipedrive_label") or c.get("pipedrive_label", "Cold")
        sales_label = ctx.get("sales_label")
        discrepancy = ctx.get("discrepancy", "unknown")

        label_badge = f'<span style="background:{pipedrive_label_colors.get(bot_label, '#9ca3af')};color:#fff;padding:2px 8px;border-radius:12px;font-size:11px;text-transform:uppercase;">{bot_label}</span>'
        if sales_label and sales_label != bot_label:
            sales_badge = f'<span style="background:{pipedrive_label_colors.get(sales_label, '#9ca3af')};color:#fff;padding:2px 8px;border-radius:12px;font-size:11px;text-transform:uppercase;">{sales_label}</span>'
            discrepancy_color = {"bot_over": "#ef4444", "bot_under": "#f59e0b"}.get(discrepancy, "#9ca3af")
            discrepancy_badge = f'<span style="background:{discrepancy_color};color:#fff;padding:2px 8px;border-radius:12px;font-size:11px;text-transform:uppercase;">{discrepancy}</span>'
            label_cell = f'{label_badge}<br><span style="font-size:10px;color:#6b7280;">Sales:</span> {sales_badge}<br>{discrepancy_badge}'
        else:
            label_cell = label_badge

        stage_color = stage_colors.get(c.get("stage", ""), "#9ca3af")
        stage_badge = f'<span style="background:{stage_color};color:#fff;padding:2px 8px;border-radius:12px;font-size:11px;text-transform:uppercase;">{c.get("stage", "")}</span>'
        updated = _fmt_ts(c.get("updated_at"))
        conversations_rows += f"""
        <tr>
            <td><a href="?key={token}&conversation={c['id']}">#{c['id']}</a></td>
            <td>{c.get('name') or '(none)'}</td>
            <td>{c.get('phone', '')}</td>
            <td>{stage_badge}</td>
            <td>{label_cell}</td>
            <td>{updated}</td>
        </tr>
        """

        if discrepancy in ("bot_over", "bot_under"):
            discrepancy_rows += f"""
            <tr>
                <td>#{c['id']}</td>
                <td>{c.get('name') or '(none)'}</td>
                <td>{bot_label}</td>
                <td>{sales_label}</td>
                <td><span style="background:{'#ef4444' if discrepancy=='bot_over' else '#f59e0b'};color:#fff;padding:2px 8px;border-radius:12px;font-size:11px;">{discrepancy}</span></td>
            </tr>
            """

    messages_rows = ""
    for m in stats.get("recent_messages", []):
        direction = "IN" if m.get("direction") == "inbound" else "OUT"
        direction_color = "#22c55e" if direction == "IN" else "#3b82f6"
        content = (m.get("content") or m.get("caption") or "(no text)")[:120]
        if len(content) == 120:
            content += "..."
        ts = _fmt_ts(m.get("timestamp"))
        messages_rows += f"""
        <tr>
            <td>{ts}</td>
            <td><span style="color:{direction_color};font-weight:600;">{direction}</span></td>
            <td>{m.get('name') or m.get('phone') or '?'}</td>
            <td>{content}</td>
        </tr>
        """

    detail_html = ""
    if detail_conv:
        msgs_html = ""
        for m in detail_messages:
            is_in = m.get("direction") == "inbound"
            align = "flex-start" if is_in else "flex-end"
            bg = "#f3f4f6" if is_in else "#dbeafe"
            label = "User" if is_in else "Bot"
            content = m.get("content") or m.get("caption") or "(no text)"
            ts = _fmt_ts(m.get("timestamp"))
            ctype = m.get("content_type", "text")
            msgs_html += f"""
            <div style="display:flex;justify-content:{align};margin:8px 0;">
                <div style="max-width:80%;background:{bg};padding:10px 14px;border-radius:12px;">
                    <div style="font-size:11px;color:#6b7280;margin-bottom:4px;">{label} · {ctype} · {ts}</div>
                    <div style="font-size:14px;white-space:pre-wrap;word-break:break-word;">{content}</div>
                </div>
            </div>
            """
        detail_html = f"""
        <div style="background:#fff;padding:24px;border-radius:12px;box-shadow:0 1px 3px rgba(0,0,0,0.1);margin-top:24px;">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px;">
                <h2 style="margin:0;font-size:20px;">Conversation #{detail_conv['id']} — {detail_conv.get('name') or '(none)'}</h2>
                <a href="?key={token}" style="color:#3b82f6;text-decoration:none;font-size:14px;">← Back to dashboard</a>
            </div>
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin-bottom:20px;">
                <div style="background:#f9fafb;padding:12px;border-radius:8px;"><div style="font-size:11px;color:#6b7280;">Phone</div><div style="font-size:14px;font-weight:600;">{detail_conv.get('phone','')}</div></div>
                <div style="background:#f9fafb;padding:12px;border-radius:8px;"><div style="font-size:11px;color:#6b7280;">Stage</div><div style="font-size:14px;font-weight:600;">{detail_conv.get('stage','')}</div></div>
                <div style="background:#f9fafb;padding:12px;border-radius:8px;"><div style="font-size:11px;color:#6b7280;">Email</div><div style="font-size:14px;font-weight:600;">{detail_conv.get('email') or '-'}</div></div>
                <div style="background:#f9fafb;padding:12px;border-radius:8px;"><div style="font-size:11px;color:#6b7280;">Location</div><div style="font-size:14px;font-weight:600;">{detail_conv.get('site_location') or '-'}</div></div>
                <div style="background:#f9fafb;padding:12px;border-radius:8px;"><div style="font-size:11px;color:#6b7280;">Budget</div><div style="font-size:14px;font-weight:600;">{detail_conv.get('budget_range') or '-'}</div></div>
                <div style="background:#f9fafb;padding:12px;border-radius:8px;"><div style="font-size:11px;color:#6b7280;">Timeline</div><div style="font-size:14px;font-weight:600;">{detail_conv.get('timeline') or '-'}</div></div>
            </div>
            <div style="border:1px solid #e5e7eb;border-radius:8px;padding:16px;max-height:600px;overflow-y:auto;">
                {msgs_html}
            </div>
        </div>
        """

    by_stage_bars = ""
    for stage, count in sorted(stats.get("by_stage", {}).items(), key=lambda x: -x[1]):
        color = stage_colors.get(stage, "#9ca3af")
        by_stage_bars += f'<div style="display:flex;align-items:center;gap:8px;margin:4px 0;"><div style="width:12px;height:12px;border-radius:50%;background:{color};"></div><div style="font-size:13px;">{stage}: <strong>{count}</strong></div></div>'

    by_pipedrive_bars = ""
    for label, count in sorted(stats.get("by_pipedrive_label", {}).items(), key=lambda x: -x[1]):
        color = pipedrive_label_colors.get(label, "#9ca3af")
        by_pipedrive_bars += f'<div style="display:flex;align-items:center;gap:8px;margin:4px 0;"><div style="width:12px;height:12px;border-radius:50%;background:{color};"></div><div style="font-size:13px;">{label}: <strong>{count}</strong></div></div>'

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Oorjaa Admin</title>
<style>
    * {{ box-sizing: border-box; }}
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f3f4f6; margin: 0; padding: 0; color: #111; }}
    .header {{ background: #111; color: #fff; padding: 20px 32px; display: flex; justify-content: space-between; align-items: center; }}
    .header h1 {{ margin: 0; font-size: 20px; font-weight: 600; }}
    .header .status {{ font-size: 13px; background: {'#22c55e' if health['status'] == 'ok' else '#ef4444'}; color: #fff; padding: 4px 12px; border-radius: 20px; }}
    .container {{ max-width: 1200px; margin: 0 auto; padding: 24px 32px; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 16px; margin-bottom: 24px; }}
    .card {{ background: #fff; padding: 20px; border-radius: 12px; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }}
    .card .label {{ font-size: 12px; color: #6b7280; text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 8px; }}
    .card .value {{ font-size: 28px; font-weight: 700; color: #111; }}
    .section {{ background: #fff; padding: 24px; border-radius: 12px; box-shadow: 0 1px 3px rgba(0,0,0,0.08); margin-bottom: 24px; }}
    .section h2 {{ margin: 0 0 16px 0; font-size: 16px; font-weight: 600; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th {{ text-align: left; padding: 10px 12px; border-bottom: 1px solid #e5e7eb; color: #6b7280; font-weight: 500; }}
    td {{ padding: 10px 12px; border-bottom: 1px solid #f3f4f6; }}
    tr:hover td {{ background: #f9fafb; }}
    a {{ color: #3b82f6; text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    .two-col {{ display: grid; grid-template-columns: 2fr 1fr; gap: 24px; }}
    @media (max-width: 800px) {{ .two-col {{ grid-template-columns: 1fr; }} }}
    .filter-bar {{ display: flex; gap: 8px; margin-bottom: 16px; flex-wrap: wrap; }}
    .filter-bar input, .filter-bar select {{ padding: 6px 10px; border: 1px solid #e5e7eb; border-radius: 6px; font-size: 13px; }}
    .bar-chart {{ display: flex; flex-direction: column; gap: 10px; }}
    .bar-row {{ display: flex; align-items: center; gap: 12px; }}
    .bar-label {{ width: 220px; font-size: 13px; color: #374151; text-align: right; flex-shrink: 0; }}
    .bar-track {{ flex: 1; background: #f3f4f6; border-radius: 6px; height: 28px; position: relative; overflow: hidden; }}
    .bar-fill {{ height: 100%; border-radius: 6px; display: flex; align-items: center; justify-content: flex-end; padding-right: 10px; color: #fff; font-size: 12px; font-weight: 600; min-width: 30px; transition: width 0.5s ease; }}
    .bar-count {{ width: 40px; font-size: 14px; font-weight: 700; color: #111; text-align: left; }}
</style>
</head>
<body>
<div class="header">
    <h1>Oorjaa Admin</h1>
    <div style="display:flex;align-items:center;gap:12px;">
        <span style="font-size:12px;color:#9ca3af;">v2.0.0 · {_fmt_ts(health['timestamp'])}</span>
        <span class="status">{health['status']}</span>
    </div>
</div>
<div class="container">
    <div class="grid">
        <div class="card"><div class="label">Conversations</div><div class="value">{stats.get('total_conversations', 0)}</div></div>
        <div class="card"><div class="label">Messages Today</div><div class="value">{stats.get('messages_today', 0)}</div></div>
        <div class="card"><div class="label">Total Messages</div><div class="value">{stats.get('total_messages', 0)}</div></div>
        <div class="card"><div class="label">Handoffs</div><div class="value">{stats.get('handoffs', 0)}</div></div>
    </div>

    {detail_html}

    <div class="two-col">
        <div class="section">
            <h2>Conversations</h2>
            <div class="filter-bar">
                <input type="text" id="convFilter" placeholder="Search name or phone..." onkeyup="filterConv()">
                <select id="stageFilter" onchange="filterConv()">
                    <option value="">All stages</option>
                    <option value="welcomed">welcomed</option>
                    <option value="discovering_project">discovering_project</option>
                    <option value="space_assessment">space_assessment</option>
                    <option value="design_exploration">design_exploration</option>
                    <option value="portfolio_shown">portfolio_shown</option>
                    <option value="catalog_shown">catalog_shown</option>
                    <option value="proposal_requested">proposal_requested</option>
                    <option value="site_visit_scheduled">site_visit_scheduled</option>
                    <option value="budget_discussed">budget_discussed</option>
                    <option value="human_handoff">human_handoff</option>
                    <option value="out_of_scope">out_of_scope</option>
                    <option value="resting">resting</option>
                    <option value="cold_nurture">cold_nurture</option>
                    <option value="closed_won">closed_won</option>
                    <option value="closed_lost">closed_lost</option>
                </select>
            </div>
            <table>
                <thead><tr><th>ID</th><th>Name</th><th>Phone</th><th>Stage</th><th>Pipedrive</th><th>Updated</th></tr></thead>
                <tbody id="convTable">{conversations_rows}</tbody>
            </table>
        </div>
        <div>
            <div class="section" style="margin-bottom:24px;">
                <h2>Stages</h2>
                {by_stage_bars}
            </div>
            <div class="section" style="margin-bottom:24px;">
                <h2>Pipedrive Labels</h2>
                {by_pipedrive_bars}
            </div>
            <div class="section">
                <h2>Bot Lead Label Discrepancies</h2>
                <div style="display:flex;align-items:center;gap:8px;margin:4px 0;"><div style="width:12px;height:12px;border-radius:50%;background:#22c55e;"></div><div style="font-size:13px;">Match: <strong>{discrepancy_counts.get('match', 0)}</strong></div></div>
                <div style="display:flex;align-items:center;gap:8px;margin:4px 0;"><div style="width:12px;height:12px;border-radius:50%;background:#ef4444;"></div><div style="font-size:13px;">Bot Over (false Hot): <strong>{discrepancy_counts.get('bot_over', 0)}</strong></div></div>
                <div style="display:flex;align-items:center;gap:8px;margin:4px 0;"><div style="width:12px;height:12px;border-radius:50%;background:#f59e0b;"></div><div style="font-size:13px;">Bot Under (missed Hot): <strong>{discrepancy_counts.get('bot_under', 0)}</strong></div></div>
                <div style="display:flex;align-items:center;gap:8px;margin:4px 0;"><div style="width:12px;height:12px;border-radius:50%;background:#9ca3af;"></div><div style="font-size:13px;">Pending sync: <strong>{discrepancy_counts.get('unknown', 0)}</strong></div></div>
            </div>
        </div>
    </div>

    <div class="section">
        <h2>Recent Messages</h2>
        <table>
            <thead><tr><th>Time</th><th>Dir</th><th>From</th><th>Content</th></tr></thead>
            <tbody>{messages_rows}</tbody>
        </table>
    </div>

    <div class="section">
        <h2>Label Discrepancy Details</h2>
        <p style="font-size:13px;color:#6b7280;margin-bottom:12px;">Leads where bot classification differs from sales team label in Pipedrive.</p>
        <table>
            <thead><tr><th>ID</th><th>Name</th><th>Bot Label</th><th>Sales Label</th><th>Discrepancy</th></tr></thead>
            <tbody>{discrepancy_rows if discrepancy_rows else '<tr><td colspan="5" style="text-align:center;color:#9ca3af;">No discrepancies found yet. Run sync script to populate.</td></tr>'}</tbody>
        </table>
    </div>

    <div class="two-col">
        {_build_hot_leads_chart(hot_leads_by_space)}
        {_build_hot_leads_location_chart(hot_leads_by_location)}
    </div>
</div>
<script>
function filterConv() {{
    const text = document.getElementById('convFilter').value.toLowerCase();
    const stage = document.getElementById('stageFilter').value;
    document.querySelectorAll('#convTable tr').forEach(tr => {{
        const cells = tr.querySelectorAll('td');
        if (!cells.length) return;
        const rowText = Array.from(cells).map(c => c.innerText.toLowerCase()).join(' ');
        const rowStage = cells[3] ? cells[3].innerText.toLowerCase().trim() : '';
        const matchText = !text || rowText.includes(text);
        const matchStage = !stage || rowStage.includes(stage);
        tr.style.display = matchText && matchStage ? '' : 'none';
    }});
}}
setInterval(() => window.location.reload(), 30000);
</script>
</body>
</html>"""


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
