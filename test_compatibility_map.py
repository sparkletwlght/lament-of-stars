import unittest

import main


class CompatibilityMapTests(unittest.TestCase):
    def test_profile_insights_keep_life_path_masters_and_matrix_components(self):
        profile = main.build_profile_insights("29-02-1996")

        self.assertEqual(profile["life_path"]["number"], 11)
        self.assertIn("prompt", profile["life_path"]["guide"])
        self.assertEqual(profile["zodiac"]["sign"], "Pisces")
        self.assertEqual(profile["matrix_destiny"]["number"], 12)
        self.assertEqual(
            [component["number"] for component in profile["matrix_destiny"]["components"]],
            [7, 2, 3, 12],
        )
        self.assertIsNone(main.build_profile_insights("31-02-2000"))

    def test_all_life_path_numbers_have_reflection_guides(self):
        self.assertEqual(set(main.LIFE_PATH_GUIDES), {1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 22, 33})
        self.assertIn("target besar", main.LIFE_PATH_GUIDES[22]["growth"])

    def test_mbti_reflection_returns_four_preferences_and_rejects_invalid_values(self):
        reflection = main.build_mbti_reflection("infj")

        self.assertEqual([axis["letter"] for axis in reflection], list("INFJ"))
        self.assertEqual(len(reflection), 4)
        self.assertIsNone(main.build_mbti_reflection("ABCD"))

    def test_profile_identity_can_be_corrected_once_then_is_locked(self):
        stored = {
            "nama": "Aurel",
            "tanggal_lahir": "29-02-1996",
            "golongan_darah": "A",
            "identity_edit_used": False,
        }
        changed = {
            "nama": "Aurel Baru",
            "tanggal_lahir": "29-02-1996",
            "golongan_darah": "A",
        }

        self.assertEqual(main.profile_identity_edit_state(stored, changed), (True, True))
        stored["identity_edit_used"] = True
        self.assertEqual(main.profile_identity_edit_state(stored, changed), (False, True))
        self.assertEqual(
            main.profile_identity_edit_state(stored, {**changed, "nama": "Aurel"}),
            (True, True),
        )

    def test_compatibility_map_compares_all_five_profile_aspects(self):
        owner_insights = main.build_profile_insights("29-02-1996")
        partner_insights = main.build_profile_insights("01-01-2000")
        compatibility = main.build_compatibility_map(
            {"mbti": "INFJ", "blood_type": "A", "insights": owner_insights},
            {"mbti": "ENTP", "blood_type": "O", "insights": partner_insights},
        )
        aspects = compatibility["aspects"]

        self.assertEqual(
            [aspect["title"] for aspect in aspects],
            ["Zodiak", "MBTI", "Golongan darah", "Life Path", "Matrix Destiny"],
        )
        self.assertEqual(len(aspects[1]["rows"]), 4)
        self.assertIn("1 dari 4", aspects[1]["summary"])
        self.assertEqual(len(aspects[4]["rows"]), 4)
        self.assertIn("INFJ", aspects[1]["pair"])
        self.assertIn("ENTP", aspects[1]["pair"])
        self.assertIn("bukti ilmiah yang kuat", aspects[2]["note"])

    def test_missing_birth_date_keeps_other_aspects_available(self):
        owner_insights = main.build_profile_insights("29-02-1996")
        compatibility = main.build_compatibility_map(
            {"mbti": "INFJ", "blood_type": "A", "insights": owner_insights},
            {"mbti": "ESTP", "blood_type": "O", "insights": None},
        )

        self.assertEqual(len(compatibility["aspects"]), 5)
        self.assertEqual(compatibility["aspects"][0]["pair"], "Data belum lengkap")
        self.assertEqual(len(compatibility["aspects"][1]["rows"]), 4)
        self.assertIn("Data belum lengkap", compatibility["aspects"][4]["pair"])

    def test_blood_type_compatibility_explains_the_model_score_and_archetypes(self):
        aspect = main.build_blood_type_compatibility("A", "B")

        self.assertIn("Skor fitur golongan darah untuk model: 5", aspect["summary"])
        self.assertIn("The Harmonizer / Perfectionist", aspect["you"])
        self.assertIn("overthinking", aspect["you"])
        self.assertIn("The Free Spirit / Maverick", aspect["partner"])
        self.assertIn("tidak didukung bukti ilmiah yang kuat", aspect["note"])


if __name__ == "__main__":
    unittest.main()
