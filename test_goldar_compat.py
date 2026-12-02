import unittest

from model.goldar_compat import (
    GOLDAR_PROFILES,
    get_goldar_compat,
    get_goldar_profile,
)


class GoldarCompatibilityTests(unittest.TestCase):
    def test_all_unordered_blood_type_pairs_match_the_requested_scores(self):
        expected_scores = {
            ("A", "A"): 8,
            ("A", "AB"): 8,
            ("A", "O"): 7,
            ("A", "B"): 5,
            ("B", "B"): 7,
            ("B", "AB"): 8,
            ("B", "O"): 8,
            ("AB", "AB"): 7,
            ("AB", "O"): 7,
            ("O", "O"): 8,
        }
        for (first, second), expected in expected_scores.items():
            self.assertEqual(get_goldar_compat(first, second), expected)
            self.assertEqual(get_goldar_compat(second, first), expected)

    def test_normalizes_case_and_whitespace_and_uses_fallback_for_invalid_types(self):
        self.assertEqual(get_goldar_compat(" b ", "ab"), 8)
        self.assertEqual(get_goldar_compat("X", "A"), 6)

    def test_personality_archetypes_include_traits_and_romantic_styles(self):
        self.assertEqual(set(GOLDAR_PROFILES), {"A", "B", "AB", "O"})
        for profile in GOLDAR_PROFILES.values():
            self.assertTrue(profile["title"])
            self.assertTrue(profile["traits"])
            self.assertTrue(profile["romantic_style"])
        self.assertEqual(
            get_goldar_profile(" ab ")["title"],
            "The Enigma / Dreamer",
        )


if __name__ == "__main__":
    unittest.main()
