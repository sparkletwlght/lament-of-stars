import unittest

from model.matching_features import FEATURE_COLUMNS, build_match_features


class MatchFeatureTests(unittest.TestCase):
    def test_builds_v2_features_from_pair_profiles(self):
        owner = {
            "mbti": "INFJ",
            "golongan_darah": "A",
            "hobi": "membaca, menulis",
            "ekspektasi": "suka musik dan membaca",
        }
        partner = {
            "mbti": "ENFJ",
            "golongan_darah": "O",
            "hobi": "membaca musik",
            "bio": "menyukai musik dan membaca",
        }
        owner_insights = {
            "zodiac": {"element": "Api", "mode": "Kardinal"},
            "life_path": {"number": 11},
            "matrix_destiny": {"number": 10},
        }
        partner_insights = {
            "zodiac": {"element": "Api", "mode": "Tetap"},
            "life_path": {"number": 2},
            "matrix_destiny": {"number": 22},
        }

        features = build_match_features(
            owner, partner, owner_insights, partner_insights
        )

        self.assertEqual(tuple(features), FEATURE_COLUMNS)
        self.assertEqual(features["mbti_compat"], 8)
        self.assertEqual(features["goldar_compat"], 7)
        self.assertEqual(features["zodiac_compat"], 8)
        self.assertEqual(features["lifepath_compat"], 10)
        self.assertEqual(features["matrix_diff"], 9)
        self.assertAlmostEqual(features["hobi_sim"], 0.3333)
        self.assertGreater(features["ideal_type_sim"], 0)
        self.assertLessEqual(features["ideal_type_sim"], 1)

    def test_rejects_invalid_profile_features_instead_of_falling_back(self):
        with self.assertRaisesRegex(ValueError, "MBTI"):
            build_match_features(
                {"mbti": "XXXX", "golongan_darah": "A"},
                {"mbti": "INFJ", "golongan_darah": "A"},
                {"zodiac": {}, "life_path": {}, "matrix_destiny": {}},
                {"zodiac": {}, "life_path": {}, "matrix_destiny": {}},
            )


if __name__ == "__main__":
    unittest.main()
