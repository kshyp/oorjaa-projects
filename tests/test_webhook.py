"""Unit tests for webhook handling."""

import json
import os
import time
import unittest
from unittest.mock import patch

# db.connection requires DATABASE_URL at import time.
# Load from .env if not already present in the environment.
if not os.environ.get("DATABASE_URL"):
    env_path = os.path.join(os.path.dirname(__file__), "..", ".env")
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, val = line.split("=", 1)
                    if key == "DATABASE_URL" and key not in os.environ:
                        os.environ[key] = val

import db.connection as db
from app import app, _flush_pending_messages


TEST_PHONES = [
    "919876543210",
    "919999999999",
    "919888888888",
    "919777777777",
    "919666666666",
    "919555555555",
    "919444444444",
    "919333333333",
    "919123456789",
    "919123456790",
    "919123456791",
    "919222222222",
    "919111111111",
    "919000000000",
    "919000000001",
]


TEST_MSG_IDS = [
    "wamid.test", "wamid.stop", "wamid.price", "wamid.arch", "wamid.cat",
    "wamid.hard1", "wamid.hard2", "wamid.hard3",
]


def _cleanup_test_data():
    """Delete all test conversations and related rows from PostgreSQL."""
    conn = db.get_db()
    cursor = conn.cursor()
    for phone in TEST_PHONES:
        cursor.execute("SELECT id FROM conversations WHERE phone = %s", (phone,))
        rows = cursor.fetchall()
        for row in rows:
            conv_id = row["id"]
            cursor.execute("DELETE FROM messages WHERE conversation_id = %s", (conv_id,))
            cursor.execute("DELETE FROM events WHERE conversation_id = %s", (conv_id,))
            cursor.execute("DELETE FROM customer_profiles WHERE conversation_id = %s", (conv_id,))
            cursor.execute("DELETE FROM conversation_summaries WHERE conversation_id = %s", (conv_id,))
            cursor.execute("DELETE FROM project_interactions WHERE conversation_id = %s", (conv_id,))
            cursor.execute("DELETE FROM conversations WHERE id = %s", (conv_id,))
    # Also clear processed message IDs so deduplication doesn't skip test messages
    for msg_id in TEST_MSG_IDS:
        cursor.execute("DELETE FROM processed_messages WHERE meta_msg_id = %s", (msg_id,))
    conn.commit()
    conn.close()


def _make_webhook_payload(phone: str, text: str, msg_id: str = "wamid.test") -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "from": phone,
                                    "id": msg_id,
                                    "type": "text",
                                    "text": {"body": text},
                                }
                            ]
                        }
                    }
                ]
            }
        ],
    }


class WebhookTests(unittest.TestCase):
    def setUp(self):
        self.app = app.test_client()
        # Ensure PostgreSQL tables exist (idempotent)
        db.init_db()
        # Prevent tests from creating real Pipedrive leads
        self.patcher = patch("core.pipedrive_client.sync_deal")
        self.mock_sync = self.patcher.start()
        self.mock_sync.return_value = {"id": "test-lead-id"}
        # Clean stale test data
        _cleanup_test_data()

    def tearDown(self):
        self.patcher.stop()
        _cleanup_test_data()

    def _post_webhook_and_flush(self, payload):
        """Post to webhook and immediately flush pending messages synchronously."""
        response = self.app.post("/webhook", json=payload)
        msg = payload["entry"][0]["changes"][0]["value"]["messages"][0]
        phone = msg["from"]
        _flush_pending_messages(phone)
        return response

    def test_health(self):
        response = self.app.get("/health")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["status"], "ok")

    def test_verification_success(self):
        response = self.app.get(
            "/webhook?hub.mode=subscribe&hub.verify_token="
            + os.environ.get("WEBHOOK_VERIFY_TOKEN", "test-token")
            + "&hub.challenge=12345"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, b"12345")

    def test_verification_failure(self):
        response = self.app.get(
            "/webhook?hub.mode=subscribe&hub.verify_token=bad-token&hub.challenge=12345"
        )
        self.assertEqual(response.status_code, 403)

    @patch("core.whatsapp_api._send_message")
    @patch("core.llm_engine.call_claude")
    def test_inbound_message(self, mock_llm, mock_send):
        mock_llm.return_value = "Welcome to Oorjaa. Tell me about your space."
        mock_send.return_value = {"messages": [{"id": "test.msg"}]}

        payload = _make_webhook_payload("919876543210", "Hello, I'm looking for a living room light")
        response = self._post_webhook_and_flush(payload)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["status"], "accepted")

    @patch("core.whatsapp_api._send_message")
    def test_opt_out(self, mock_send):
        mock_send.return_value = {"messages": [{"id": "test.msg"}]}

        payload = _make_webhook_payload("919999999999", "Stop messaging me", msg_id="wamid.stop")
        response = self._post_webhook_and_flush(payload)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["status"], "accepted")

        conv = db.get_or_create_conversation("919999999999")
        self.assertTrue(conv["opt_out"])

    @patch("core.whatsapp_api._send_message")
    @patch("core.llm_engine.call_claude")
    def test_pricing_escalation(self, mock_llm, mock_send):
        mock_llm.return_value = "I'd be happy to help with that. To give you the most accurate direction, could you tell me a bit about the space you're lighting?"
        mock_send.return_value = {"messages": [{"id": "test.msg"}]}

        payload = _make_webhook_payload("919888888888", "How much does the Coco Flower cost?", msg_id="wamid.price")
        response = self._post_webhook_and_flush(payload)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["status"], "accepted")

        conv = db.get_or_create_conversation("919888888888")
        # Early pricing questions should NOT hardcode-escalate (score < 45).
        # The LLM handles it conversationally — stage moves via infer_stage.
        self.assertNotEqual(conv["stage"], "budget_discussed")
        self.assertNotEqual(conv["stage"], "human_handoff")

    @patch("core.whatsapp_api._send_message")
    @patch("core.llm_engine.call_claude")
    def test_custom_opportunity_context(self, mock_llm, mock_send):
        mock_llm.return_value = "That sounds like a beautiful project. Here are a few hospitality references from our portfolio..."
        mock_send.return_value = {"messages": [{"id": "test.msg"}]}

        payload = _make_webhook_payload("919777777777", "I'm an architect designing a hotel with 50 lights", msg_id="wamid.arch")
        response = self._post_webhook_and_flush(payload)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["status"], "accepted")

        conv = db.get_or_create_conversation("919777777777")
        # Should NOT immediately hand off — should continue conversation
        self.assertNotEqual(conv["stage"], "human_handoff")
        ctx = conv.get("context") or {}
        self.assertTrue(ctx.get("custom_opportunity"))
        self.assertEqual(ctx.get("client_persona"), "architect")

    @patch("core.whatsapp_api._send_message")
    def test_catalog_request(self, mock_send):
        mock_send.return_value = {"messages": [{"id": "test.msg"}]}

        payload = _make_webhook_payload("919666666666", "Can you send me your cork collection catalog?", msg_id="wamid.cat")
        response = self._post_webhook_and_flush(payload)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["status"], "accepted")

        conv = db.get_or_create_conversation("919666666666")
        ctx = conv.get("context") or {}
        self.assertTrue(any("uncork" in c.lower() for c in ctx.get("catalogs_sent", [])))

    @patch("core.whatsapp_api._send_message")
    def test_hard_handoff_four_fields(self, mock_send):
        mock_send.return_value = {"messages": [{"id": "test.msg"}]}
        phone = "919555555555"
        conv = db.get_or_create_conversation(phone)
        db.upsert_customer_profile(
            conv["id"],
            {
                "budget_indication": "moderate",
                "timeline": "3 months",
                "style_preferences": ["organic"],
                "material_preferences": ["paper"],
            },
        )
        db.update_conversation(
            phone,
            context={
                "detected_project_type": "Residential",
                "detected_location": "Bangalore",
                "outbound_turn_count": 4,
            },
        )

        payload = _make_webhook_payload(phone, "Sounds good", msg_id="wamid.hard1")
        response = self._post_webhook_and_flush(payload)
        self.assertEqual(response.status_code, 200)

        conv = db.get_or_create_conversation(phone)
        self.assertEqual(conv["stage"], "human_handoff")

    @patch("core.whatsapp_api._send_message")
    def test_hard_handoff_max_turns(self, mock_send):
        mock_send.return_value = {"messages": [{"id": "test.msg"}]}
        phone = "919444444444"
        conv = db.get_or_create_conversation(phone)
        db.update_conversation(
            phone,
            context={
                "detected_project_type": "Residential",
                "detected_location": "Bangalore",
                "outbound_turn_count": 5,
            },
        )

        payload = _make_webhook_payload(phone, "Okay thanks", msg_id="wamid.hard2")
        response = self._post_webhook_and_flush(payload)
        self.assertEqual(response.status_code, 200)

        conv = db.get_or_create_conversation(phone)
        self.assertEqual(conv["stage"], "human_handoff")

    @patch("core.whatsapp_api._send_message")
    def test_hard_handoff_three_fields_pricing(self, mock_send):
        mock_send.return_value = {"messages": [{"id": "test.msg"}]}
        phone = "919333333333"
        conv = db.get_or_create_conversation(phone)
        db.upsert_customer_profile(
            conv["id"],
            {
                "budget_indication": "moderate",
            },
        )
        db.update_conversation(
            phone,
            context={
                "detected_project_type": "Residential",
                "detected_location": "Bangalore",
                "detected_styles": ["organic"],
                "outbound_turn_count": 2,
            },
        )

        payload = _make_webhook_payload(phone, "How much will this cost?", msg_id="wamid.hard3")
        response = self._post_webhook_and_flush(payload)
        self.assertEqual(response.status_code, 200)

        conv = db.get_or_create_conversation(phone)
        self.assertEqual(conv["stage"], "human_handoff")

    @patch("core.llm_engine.call_claude")
    def test_explicit_image_request_triggers_images(self, mock_llm):
        """Images should send when user explicitly asks for references/examples."""
        mock_llm.return_value = "Here are a few projects that might resonate with you."
        from core import state_machine

        phone = "919123456789"
        conv = db.get_or_create_conversation(phone)
        db.update_conversation(
            phone,
            context={
                "detected_project_type": "Residential",
                "detected_location": "Bangalore",
                "outbound_turn_count": 1,
            },
        )
        state = db.get_or_create_conversation(phone)
        result = state_machine.process_message(state, "Can you show me some examples of your work?", base_url="http://localhost:5000")
        self.assertEqual(result.get("action"), "send_images")
        self.assertTrue(len(result.get("images", [])) > 0)

    @patch("core.llm_engine.call_claude")
    def test_non_explicit_request_no_images(self, mock_llm):
        """Images should NOT send when user does not explicitly ask for them, even if LLM mentions a project."""
        mock_llm.return_value = "You might like the Yazu project in Bangalore. It has a beautiful warm aesthetic."
        from core import state_machine

        phone = "919123456790"
        conv = db.get_or_create_conversation(phone)
        db.update_conversation(
            phone,
            context={
                "detected_project_type": "Residential",
                "detected_location": "Bangalore",
                "outbound_turn_count": 1,
            },
        )
        state = db.get_or_create_conversation(phone)
        result = state_machine.process_message(state, "I'm looking for warm lighting for my living room", base_url="http://localhost:5000")
        self.assertNotEqual(result.get("action"), "send_images")
        self.assertIsNone(result.get("images"))

    @patch("core.llm_engine.call_claude")
    def test_material_intent_routes_catalogs(self, mock_llm):
        """Material intent should trigger concise response + correct catalog routing."""
        mock_llm.return_value = "We work with materials such as Banana Fibre, Faux Cement, Cork, and Lantana. The Wabi Sabi and Oxide catalogs go deeper into this."
        from core import state_machine

        phone = "919123456791"
        conv = db.get_or_create_conversation(phone)
        db.update_conversation(
            phone,
            context={
                "detected_project_type": "Residential",
                "detected_location": "Bangalore",
                "outbound_turn_count": 1,
            },
        )
        state = db.get_or_create_conversation(phone)
        result = state_machine.process_message(state, "What materials do you use? I'm interested in cement finishes.", base_url="http://localhost:5000")
        self.assertEqual(result.get("action"), "send_document")
        self.assertTrue(len(result.get("documents", [])) > 0)
        # Should route to cement-related catalogs (Wabi Sabi + Oxide)
        doc_names = " ".join([d.get("filename", "").lower() for d in result.get("documents", [])])
        self.assertTrue("wabi" in doc_names or "oxide" in doc_names)


class WindowNudgeTests(unittest.TestCase):
    def setUp(self):
        # Ensure PostgreSQL tables exist (idempotent)
        db.init_db()
        # Prevent tests from creating real Pipedrive leads
        self.patcher = patch("core.pipedrive_client.sync_deal")
        self.mock_sync = self.patcher.start()
        # Clean stale test data
        _cleanup_test_data()

    def tearDown(self):
        self.patcher.stop()
        _cleanup_test_data()

    @patch("core.whatsapp_api.send_text_message")
    def test_window_closing_nudge_sent(self, mock_send):
        mock_send.return_value = {"messages": [{"id": "test.msg"}]}
        from datetime import datetime, timedelta, timezone
        from core import state_machine

        phone = "919222222222"
        conv = db.get_or_create_conversation(phone)
        db.upsert_customer_profile(conv["id"], {})
        db.update_conversation(
            phone,
            context={
                "fep_window_start": (datetime.now(timezone.utc) - timedelta(hours=71)).isoformat(),
                "lead_temperature": "warm",
                "outbound_turn_count": 2,
            },
        )

        sent = state_machine.send_window_closing_nudge()
        self.assertEqual(sent, 1)
        mock_send.assert_called_once()
        conv = db.get_or_create_conversation(phone)
        ctx = conv.get("context") or {}
        self.assertTrue(ctx.get("window_nudge_sent"))

    @patch("core.whatsapp_api.send_text_message")
    def test_window_closing_nudge_skips_if_email_known(self, mock_send):
        mock_send.return_value = {"messages": [{"id": "test.msg"}]}
        from datetime import datetime, timedelta, timezone
        from core import state_machine

        phone = "919111111111"
        conv = db.get_or_create_conversation(phone)
        db.upsert_customer_profile(conv["id"], {"email": "test@example.com"})
        db.update_conversation(
            phone,
            context={
                "fep_window_start": (datetime.now(timezone.utc) - timedelta(hours=71)).isoformat(),
                "lead_temperature": "warm",
            },
        )

        sent = state_machine.send_window_closing_nudge()
        self.assertEqual(sent, 0)
        mock_send.assert_not_called()

    def test_transition_cold_nurture(self):
        from datetime import datetime, timedelta, timezone
        from core import state_machine

        phone = "919000000000"
        conv = db.get_or_create_conversation(phone)
        db.update_conversation(
            phone,
            context={
                "fep_window_start": (datetime.now(timezone.utc) - timedelta(hours=73)).isoformat(),
                "lead_temperature": "nurture",
                "outbound_turn_count": 2,
            },
        )
        # No recent messages → should transition to cold_nurture
        transitioned = state_machine.transition_cold_nurture()
        self.assertEqual(transitioned, 1)
        conv = db.get_or_create_conversation(phone)
        self.assertEqual(conv["stage"], "cold_nurture")

    def test_transition_cold_nurture_skips_recent_activity(self):
        from datetime import datetime, timedelta, timezone
        from core import state_machine

        phone = "919000000001"
        conv = db.get_or_create_conversation(phone)
        db.update_conversation(
            phone,
            context={
                "fep_window_start": (datetime.now(timezone.utc) - timedelta(hours=73)).isoformat(),
                "lead_temperature": "nurture",
                "outbound_turn_count": 2,
            },
        )
        # We need to simulate a recent inbound message. Since DB timestamps default to now,
        # the message we just added is recent. But we also need an old FEP start.
        # The function checks both: FEP > 72h AND last inbound > 24h.
        # With default timestamp = now, last inbound is < 24h old, so it should skip.
        db.add_message(conv["id"], "inbound", "Recent message", content_type="text")

        transitioned = state_machine.transition_cold_nurture()
        self.assertEqual(transitioned, 0)
        conv = db.get_or_create_conversation(phone)
        self.assertNotEqual(conv["stage"], "cold_nurture")


if __name__ == "__main__":
    unittest.main()
