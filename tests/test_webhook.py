"""Unit tests for webhook handling."""

import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch

import db.connection as db
from app import app


class WebhookTests(unittest.TestCase):
    def setUp(self):
        self.app = app.test_client()
        # Use a unique temp DB per test to avoid background-thread locking issues
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self._orig_db_path = db.DB_PATH
        self._orig_database_url = db.DATABASE_URL
        db.DB_PATH = self.db_path
        db.DATABASE_URL = ""
        db.init_db()

    def tearDown(self):
        try:
            os.close(self.db_fd)
            os.remove(self.db_path)
        except (OSError, FileNotFoundError):
            pass
        db.DB_PATH = self._orig_db_path
        db.DATABASE_URL = self._orig_database_url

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

        payload = {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "from": "919876543210",
                                        "id": "wamid.test",
                                        "type": "text",
                                        "text": {"body": "Hello, I'm looking for a living room light"},
                                    }
                                ]
                            }
                        }
                    ]
                }
            ],
        }
        response = self.app.post("/webhook", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["status"], "accepted")

    @patch("core.whatsapp_api._send_message")
    def test_opt_out(self, mock_send):
        mock_send.return_value = {"messages": [{"id": "test.msg"}]}

        payload = {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "from": "919999999999",
                                        "id": "wamid.stop",
                                        "type": "text",
                                        "text": {"body": "Stop messaging me"},
                                    }
                                ]
                            }
                        }
                    ]
                }
            ],
        }
        response = self.app.post("/webhook", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["status"], "accepted")
        # Wait for background thread to finish DB write
        time.sleep(0.3)
        conv = db.get_or_create_conversation("919999999999")
        self.assertTrue(conv["opt_out"])

    @patch("core.whatsapp_api._send_message")
    @patch("core.llm_engine.call_moonshot")
    def test_pricing_escalation(self, mock_llm, mock_send):
        mock_llm.return_value = "I'd be happy to help with that. To give you the most accurate direction, could you tell me a bit about the space you're lighting?"
        mock_send.return_value = {"messages": [{"id": "test.msg"}]}

        payload = {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "from": "919888888888",
                                        "id": "wamid.price",
                                        "type": "text",
                                        "text": {"body": "How much does the Coco Flower cost?"},
                                    }
                                ]
                            }
                        }
                    ]
                }
            ],
        }
        response = self.app.post("/webhook", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["status"], "accepted")
        # Wait for background thread to finish DB write
        time.sleep(0.3)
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

        payload = {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "from": "919777777777",
                                        "id": "wamid.arch",
                                        "type": "text",
                                        "text": {"body": "I'm an architect designing a hotel with 50 lights"},
                                    }
                                ]
                            }
                        }
                    ]
                }
            ],
        }
        response = self.app.post("/webhook", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["status"], "accepted")
        time.sleep(5)
        conv = db.get_or_create_conversation("919777777777")
        # Should NOT immediately hand off — should continue conversation
        self.assertNotEqual(conv["stage"], "human_handoff")
        ctx = conv.get("context") or {}
        self.assertTrue(ctx.get("custom_opportunity"))
        self.assertEqual(ctx.get("client_persona"), "architect")

    @patch("core.whatsapp_api._send_message")
    def test_catalog_request(self, mock_send):
        mock_send.return_value = {"messages": [{"id": "test.msg"}]}

        payload = {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "from": "919666666666",
                                        "id": "wamid.cat",
                                        "type": "text",
                                        "text": {"body": "Can you send me your cork collection catalog?"},
                                    }
                                ]
                            }
                        }
                    ]
                }
            ],
        }
        response = self.app.post("/webhook", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["status"], "accepted")
        time.sleep(0.3)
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

        payload = {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "from": phone,
                                        "id": "wamid.hard1",
                                        "type": "text",
                                        "text": {"body": "Sounds good"},
                                    }
                                ]
                            }
                        }
                    ]
                }
            ],
        }
        response = self.app.post("/webhook", json=payload)
        self.assertEqual(response.status_code, 200)
        time.sleep(0.3)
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

        payload = {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "from": phone,
                                        "id": "wamid.hard2",
                                        "type": "text",
                                        "text": {"body": "Okay thanks"},
                                    }
                                ]
                            }
                        }
                    ]
                }
            ],
        }
        response = self.app.post("/webhook", json=payload)
        self.assertEqual(response.status_code, 200)
        time.sleep(0.3)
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

        payload = {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "from": phone,
                                        "id": "wamid.hard3",
                                        "type": "text",
                                        "text": {"body": "How much will this cost?"},
                                    }
                                ]
                            }
                        }
                    ]
                }
            ],
        }
        response = self.app.post("/webhook", json=payload)
        self.assertEqual(response.status_code, 200)
        time.sleep(0.3)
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
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self._orig_db_path = db.DB_PATH
        self._orig_database_url = db.DATABASE_URL
        db.DB_PATH = self.db_path
        db.DATABASE_URL = ""
        db.init_db()

    def tearDown(self):
        try:
            os.close(self.db_fd)
            os.remove(self.db_path)
        except (OSError, FileNotFoundError):
            pass
        db.DB_PATH = self._orig_db_path
        db.DATABASE_URL = self._orig_database_url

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
