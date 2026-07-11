"""Meta WhatsApp Cloud API wrapper."""

import logging
import os
import time

import requests

import config

logger = logging.getLogger(__name__)

META_API_BASE = "https://graph.facebook.com/v21.0"


# ---------------------------------------------------------------------------
# Media helpers
# ---------------------------------------------------------------------------

_MIME_EXT = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/gif": "gif",
    "application/pdf": "pdf",
    "audio/ogg": "ogg",
    "audio/mp4": "m4a",
    "audio/mpeg": "mp3",
    "video/mp4": "mp4",
    "video/3gpp": "3gp",
}


def _mime_to_extension(mime_type: str) -> str:
    return _MIME_EXT.get(mime_type, "bin")


def get_image_base64(image_path: str) -> tuple[str, str] | None:
    """Read an image file and return (base64_data, media_type).

    Returns None if the file is not a readable image.
    """
    import base64
    import mimetypes

    mime_type, _ = mimetypes.guess_type(image_path)
    if not mime_type or not mime_type.startswith("image/"):
        return None
    try:
        with open(image_path, "rb") as f:
            data = f.read()
        return base64.b64encode(data).decode("utf-8"), mime_type
    except Exception:
        logger.exception("Failed to read image for base64: %s", image_path)
        return None


def _meta_headers() -> dict:
    return {"Authorization": f"Bearer {config.WA_ACCESS_TOKEN}"}


def get_media_metadata(media_id: str) -> dict | None:
    """Fetch temporary CDN URL and metadata for a Meta media ID.

    Returns dict with keys: url, mime_type, file_size, id.
    The URL expires in ~5 minutes and must be downloaded immediately.
    """
    url = f"{META_API_BASE}/{media_id}"
    try:
        response = requests.get(url, headers=_meta_headers(), timeout=30)
        response.raise_for_status()
        data = response.json()
        return {
            "url": data.get("url"),
            "mime_type": data.get("mime_type", "application/octet-stream"),
            "file_size": data.get("file_size", 0),
            "id": data.get("id", media_id),
        }
    except requests.exceptions.RequestException as exc:
        logger.error("Failed to get media metadata for %s: %s", media_id, exc)
        return None
    except Exception:
        logger.exception("Unexpected error getting media metadata for %s", media_id)
        return None


def download_media(media_id: str, dest_path: str) -> str | None:
    """Download media from Meta's CDN and save to dest_path.

    Returns the local file path on success, None on failure.
    Creates parent directories if needed.
    """
    meta = get_media_metadata(media_id)
    if not meta or not meta.get("url"):
        logger.error("No metadata or URL for media %s", media_id)
        return None

    cdn_url = meta["url"]
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)

    try:
        response = requests.get(cdn_url, headers=_meta_headers(), timeout=60, stream=True)
        response.raise_for_status()
        with open(dest_path, "wb") as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        logger.info("Downloaded media %s (%s) -> %s", media_id, meta.get("mime_type"), dest_path)
        return dest_path
    except requests.exceptions.RequestException as exc:
        logger.error("Failed to download media %s: %s", media_id, exc)
        return None
    except Exception:
        logger.exception("Unexpected error downloading media %s", media_id)
        return None


def verify_webhook(mode: str, token: str, challenge: str) -> str | None:
    """Verify Meta webhook subscription. Return challenge if valid, else None."""
    if mode == "subscribe" and token == config.WEBHOOK_VERIFY_TOKEN:
        return challenge
    return None


def _parse_flow_response(msg: dict) -> tuple[str, dict]:
    """Parse WhatsApp Flow (nfm_reply) submission into text + structured data.

    Returns (formatted_text, form_data_dict).
    """
    import json

    interactive = msg.get("interactive", {})
    nfm = interactive.get("nfm_reply", {})
    response_json = nfm.get("response_json", "{}")
    try:
        form_data = json.loads(response_json)
    except json.JSONDecodeError:
        logger.warning("Failed to parse flow response_json: %s", response_json)
        return "(form submission)", {}

    # Remove internal tokens
    form_data.pop("flow_token", None)

    if not form_data:
        return "(form submission)", {}

    # Build readable text for the LLM
    lines = ["Form submission:"]
    for key, val in form_data.items():
        lines.append(f"- {key.replace('_', ' ').title()}: {val}")
    return "\n".join(lines), form_data


def parse_inbound_message(payload: dict) -> dict | None:
    """Extract phone, name, message text, type, timestamp, and media info from Meta payload."""
    try:
        entry = payload.get("entry", [{}])[0]
        changes = entry.get("changes", [{}])[0]
        value = changes.get("value", {})
        messages = value.get("messages", [])
        if not messages:
            return None
        msg = messages[0]
        phone = msg.get("from")
        msg_type = msg.get("type", "text")
        text = ""
        form_data = {}
        media_info = None
        # Skip emoji reactions — they break the LLM context
        if msg_type == "reaction":
            logger.info("Ignoring emoji reaction from %s", phone)
            return None
        if msg_type == "text":
            text = msg.get("text", {}).get("body", "")
        elif msg_type == "interactive":
            interactive_type = msg.get("interactive", {}).get("type", "")
            if interactive_type == "nfm_reply":
                text, form_data = _parse_flow_response(msg)
                logger.info("WhatsApp Flow submission from %s: %s", phone, text[:200])
            else:
                # Other interactive types (button_reply, list_reply) — ignore for now
                logger.info("Ignoring interactive type '%s' from %s", interactive_type, phone)
                return None
        elif msg_type in ("image", "document", "audio", "video"):
            media_data = msg.get(msg_type, {})
            media_id = media_data.get("id")
            mime_type = media_data.get("mime_type", "")
            caption = media_data.get("caption", "")
            filename = media_data.get("filename", "")
            if media_id:
                media_info = {
                    "type": msg_type,
                    "media_id": media_id,
                    "mime_type": mime_type,
                    "caption": caption,
                    "filename": filename,
                }
                text = caption or ""
                logger.info("Inbound %s from %s (media_id=%s, caption=%s)", msg_type, phone, media_id, caption[:50] if caption else "")
            else:
                logger.warning("Inbound %s from %s missing media_id", msg_type, phone)
        else:
            # Unknown message type — log and ignore
            logger.info("Ignoring inbound message type '%s' from %s", msg_type, phone)
            return None
        timestamp = msg.get("timestamp")
        msg_id = msg.get("id")
        # Extract display name from contacts array if available
        name = ""
        contacts = value.get("contacts", [])
        if contacts:
            name = contacts[0].get("profile", {}).get("name", "")
        return {
            "from": phone,
            "name": name,
            "type": msg_type,
            "text": text,
            "timestamp": timestamp,
            "id": msg_id,
            "form_data": form_data,
            "media_info": media_info,
        }
    except Exception:
        logger.exception("Failed to parse inbound message")
        return None


def _send_message(payload: dict) -> dict:
    """Send a message payload to Meta Cloud API with retries."""
    url = f"{META_API_BASE}/{config.WA_PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {config.WA_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    max_retries = 3
    for attempt in range(max_retries):
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=30)
            if response.status_code == 429:
                wait = 2 ** attempt
                logger.warning("Meta rate limit (429), retrying in %s seconds", wait)
                time.sleep(wait)
                continue
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as exc:
            if attempt < max_retries - 1:
                wait = 2 ** attempt
                logger.warning("Meta API request error, retrying in %s seconds: %s", wait, exc)
                time.sleep(wait)
            else:
                logger.error("Meta API request failed after %s retries: %s", max_retries, exc)
                raise
    raise RuntimeError("Max retries exceeded for Meta API")


def send_text_message(phone: str, text: str) -> dict:
    """Send text message via WhatsApp Cloud API."""
    payload = {
        "messaging_product": "whatsapp",
        "to": phone,
        "type": "text",
        "text": {"body": text},
    }
    return _send_message(payload)


def send_image_message(phone: str, image_url: str, caption: str = "") -> dict:
    """Send image message with caption."""
    payload = {
        "messaging_product": "whatsapp",
        "to": phone,
        "type": "image",
        "image": {"link": image_url, "caption": caption},
    }
    return _send_message(payload)


def send_video_message(phone: str, video_url: str, caption: str = "") -> dict:
    """Send video message with caption. (Stub — media excluded for now)"""
    raise NotImplementedError("Video sending is not implemented in core-only mode")


def send_document_message(phone: str, document_url: str, filename: str, caption: str = "") -> dict:
    """Send PDF or document via WhatsApp Cloud API."""
    payload = {
        "messaging_product": "whatsapp",
        "to": phone,
        "type": "document",
        "document": {"link": document_url, "caption": caption, "filename": filename},
    }
    return _send_message(payload)
