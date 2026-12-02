import unittest
from unittest.mock import patch

import main
from model.matching_features import FEATURE_COLUMNS


class MatchModelRuntimeTests(unittest.TestCase):
    def test_inference_uses_v2_feature_order_and_positive_class_probability(self):
        owner = {
            "tanggal_lahir": "29-02-1996",
            "mbti": "INFJ",
            "golongan_darah": "A",
            "hobi": "membaca, musik",
            "ekspektasi": "suka membaca dan musik",
        }
        partner = {
            "tanggal_lahir": "01-01-2000",
            "mbti": "ENFJ",
            "golongan_darah": "O",
            "hobi": "musik",
            "bio": "suka musik dan berbagi cerita",
        }
        class FakeModel:
            classes_ = [0, 1]

            def predict_proba(self, frame):
                self.feature_columns = list(frame.columns)
                self.feature_values = frame.iloc[0].to_dict()
                return [[0.27, 0.73]]

        model = FakeModel()

        with patch("main.model_ai", model):
            percentage = main.predict_match_percentage(owner, partner)

        self.assertAlmostEqual(percentage, 73.0)
        self.assertEqual(model.feature_columns, list(FEATURE_COLUMNS))
        self.assertEqual(model.feature_values["goldar_compat"], 7)
        self.assertEqual(list(FEATURE_COLUMNS), [
            "mbti_compat",
            "goldar_compat",
            "zodiac_compat",
            "lifepath_compat",
            "matrix_diff",
            "hobi_sim",
            "ideal_type_sim",
        ])

    def test_trained_v2_artifact_returns_a_valid_percentage(self):
        self.assertEqual(tuple(main.model_ai.feature_names_in_), FEATURE_COLUMNS)
        percentage = main.predict_match_percentage(
            {
                "tanggal_lahir": "29-02-1996",
                "mbti": "INFJ",
                "golongan_darah": "A",
                "hobi": "membaca, musik",
                "ekspektasi": "suka membaca dan musik",
            },
            {
                "tanggal_lahir": "01-01-2000",
                "mbti": "ENFJ",
                "golongan_darah": "O",
                "hobi": "musik",
                "bio": "suka musik dan berbagi cerita",
            },
        )

        self.assertGreaterEqual(percentage, 0)
        self.assertLessEqual(percentage, 100)


if __name__ == "__main__":
    unittest.main()
