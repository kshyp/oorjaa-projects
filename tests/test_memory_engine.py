"""Unit tests for the memory engine."""

import os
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

from core import memory_engine


class PreferenceExtractionTests(unittest.TestCase):
    @patch("core.llm_engine.call_moonshot")
    def test_extract_preferences_basic(self, mock_llm):
        mock_llm.return_value = '{"style_preferences": ["warm", "organic"], "material_preferences": ["fibre"]}'
        result = memory_engine.extract_preferences("I love warm, organic lighting with fibre pendants")
        self.assertIn("style_preferences", result)
        self.assertEqual(result["style_preferences"], ["warm", "organic"])
        self.assertEqual(result["material_preferences"], ["fibre"])

    @patch("core.llm_engine.call_moonshot")
    def test_extract_preferences_empty_response(self, mock_llm):
        mock_llm.return_value = "{}"
        result = memory_engine.extract_preferences("ok")
        self.assertEqual(result, {})

    @patch("core.llm_engine.call_moonshot")
    def test_extract_preferences_invalid_json(self, mock_llm):
        mock_llm.return_value = "not valid json"
        result = memory_engine.extract_preferences("I want something nice")
        self.assertEqual(result, {})


class ProfileMergeTests(unittest.TestCase):
    def test_merge_new_preferences(self):
        existing = {"style_preferences": ["warm"], "mood": "calm"}
        delta = {"style_preferences": ["organic"], "budget_indication": "premium"}
        merged = memory_engine.merge_profile(existing, delta)
        self.assertEqual(merged["style_preferences"], ["warm", "organic"])
        self.assertEqual(merged["mood"], "calm")
        self.assertEqual(merged["budget_indication"], "premium")

    def test_merge_deduplicates(self):
        existing = {"style_preferences": ["warm", "organic"]}
        delta = {"style_preferences": ["warm", "dramatic"]}
        merged = memory_engine.merge_profile(existing, delta)
        self.assertEqual(merged["style_preferences"], ["warm", "organic", "dramatic"])

    def test_merge_case_insensitive(self):
        existing = {"style_preferences": ["Warm"]}
        delta = {"style_preferences": ["warm"]}
        merged = memory_engine.merge_profile(existing, delta)
        self.assertEqual(merged["style_preferences"], ["Warm"])


class ProjectInteractionTests(unittest.TestCase):
    def test_detect_like(self):
        projects = [{"id": "proj-1", "title": "Coonoor Villa"}]
        interactions = memory_engine.detect_project_interactions("I love the Coonoor Villa project!", projects)
        self.assertEqual(len(interactions), 1)
        self.assertEqual(interactions[0]["interaction_type"], "liked")
        self.assertEqual(interactions[0]["project_id"], "proj-1")

    def test_detect_dislike(self):
        projects = [{"id": "proj-2", "title": "Bulbul London"}]
        interactions = memory_engine.detect_project_interactions("Bulbul London is not my style", projects)
        self.assertEqual(len(interactions), 1)
        self.assertEqual(interactions[0]["interaction_type"], "disliked")

    def test_detect_asked_about(self):
        projects = [{"id": "proj-3", "title": "Airport Green Bells"}]
        interactions = memory_engine.detect_project_interactions("Tell me more about Airport Green Bells", projects)
        self.assertEqual(len(interactions), 1)
        self.assertEqual(interactions[0]["interaction_type"], "asked_about")

    def test_no_interaction(self):
        projects = [{"id": "proj-4", "title": "Informatica"}]
        interactions = memory_engine.detect_project_interactions("ok", projects)
        self.assertEqual(len(interactions), 0)


class JsonExtractTests(unittest.TestCase):
    def test_extract_json_plain(self):
        result = memory_engine._extract_json('{"a": 1}')
        self.assertEqual(result, {"a": 1})

    def test_extract_json_markdown(self):
        result = memory_engine._extract_json('```json\n{"a": 1}\n```')
        self.assertEqual(result, {"a": 1})

    def test_extract_json_no_json(self):
        result = memory_engine._extract_json("hello world")
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
