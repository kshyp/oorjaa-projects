"""Meta WhatsApp Cloud API wrapper."""

import logging
import time

import requests

import config

logger = logging.getLogger(__name__)

META_API_BASE = "https://graph.facebook.com/v21.0"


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
    """Extract phone, name, message text, type, timestamp from Meta payload."""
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
