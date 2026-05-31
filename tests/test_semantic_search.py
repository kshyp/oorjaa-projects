"""Unit tests for semantic search."""

import unittest

from core import semantic_search


class SemanticSearchTests(unittest.TestCase):
    def test_semantic_search_finds_results(self):
        results = semantic_search.semantic_search("airport terminal lighting", top_k=5)
        self.assertIsInstance(results, list)
        self.assertGreater(len(results), 0)
        # Each result should be (project_id, score)
        self.assertIsInstance(results[0], tuple)
        self.assertEqual(len(results[0]), 2)
        self.assertIsInstance(results[0][1], float)

    def test_hybrid_search_includes_all_projects(self):
        results = semantic_search.hybrid_search("airport lighting", limit=10)
        self.assertIsInstance(results, list)
        self.assertGreater(len(results), 0)
        # Each result should have _search_score
        self.assertIn("_search_score", results[0])

    def test_hybrid_search_with_profile_boosts(self):
        profile = {
            "style_preferences": ["warm", "organic"],
            "material_preferences": ["fibre"],
            "style_avoids": ["industrial"],
            "material_avoids": ["metal"],
        }
        results = semantic_search.hybrid_search(
            "lighting for lobby", limit=10, customer_profile=profile
        )
        self.assertIsInstance(results, list)
        self.assertGreater(len(results), 0)

    def test_hybrid_search_preferred_type_filter(self):
        results = semantic_search.hybrid_search("home lighting", limit=10, preferred_type="Residential")
        self.assertIsInstance(results, list)
        # Top results should be Residential
        residential_count = sum(1 for r in results if r.get("type") == "Residential")
        self.assertGreater(residential_count, 0)


if __name__ == "__main__":
    unittest.main()
