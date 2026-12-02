import asyncio
import unittest
from unittest.mock import patch

from fastapi import HTTPException

import main


class AdminRequest:
    def __init__(self, role="admin"):
        self.session = {"user": {"id": 1, "username": "admin", "role": role}}


class PredictionCursor:
    def __init__(self, profiles):
        self.profiles = profiles
        self.query = ""
        self.closed = False

    def execute(self, query, params=None):
        self.query = query

    def fetchall(self):
        return self.profiles

    def close(self):
        self.closed = True


class PredictionConnection:
    def __init__(self, cursor):
        self.fake_cursor = cursor
        self.closed = False

    def cursor(self, dictionary=False):
        return self.fake_cursor

    def close(self):
        self.closed = True


class AdminAIPredictionTests(unittest.TestCase):
    def setUp(self):
        self.profiles = [
            {
                "id": 2, "username": "member_a", "nama": "Aruna",
                "tanggal_lahir": "01-01-2000", "mbti": "INFJ",
                "golongan_darah": "A", "hobi": "Membaca", "ekspektasi": "Jujur",
            },
            {
                "id": 3, "username": "member_b", "nama": "Bima",
                "tanggal_lahir": "02-02-2000", "mbti": "ENFP",
                "golongan_darah": "O", "hobi": "Musik", "ekspektasi": "Hangat",
            },
            {
                "id": 4, "username": "member_c", "nama": "Citra",
                "tanggal_lahir": "03-03-2000", "mbti": "INTJ",
                "golongan_darah": "B", "hobi": "Film", "ekspektasi": "Terbuka",
            },
        ]

    def make_connection(self):
        cursor = PredictionCursor(self.profiles)
        return cursor, PredictionConnection(cursor)

    def test_ranks_active_profiles_using_model_percentages(self):
        cursor, connection = self.make_connection()
        with patch("main.get_db", return_value=connection), \
             patch("main.nav_context", return_value={}), \
             patch("main.templates.TemplateResponse", return_value=object()) as render, \
             patch(
                 "main.predict_match_percentage",
                 side_effect=lambda owner, candidate: 82 if candidate["id"] == 3 else 61,
             ) as predict:
            response = asyncio.run(
                main.admin_ai_predictions_page(AdminRequest(), user_id=2)
            )

        context = render.call_args.args[2]
        self.assertIsNotNone(response)
        self.assertEqual(render.call_args.args[1], "admin_ai_predictions.html")
        self.assertEqual(context["owner_profile"]["id"], 2)
        self.assertEqual(
            [item["id"] for item in context["predictions"]],
            [3, 4],
        )
        self.assertEqual(
            [item["percentage"] for item in context["predictions"]],
            [82, 61],
        )
        self.assertEqual(
            [item["goldar_feature_score"] for item in context["predictions"]],
            [7, 5],
        )
        predict.assert_any_call(self.profiles[0], self.profiles[1])
        self.assertIn("up.is_searching = TRUE", cursor.query)
        self.assertNotIn("chat_messages", cursor.query)
        self.assertTrue(cursor.closed)
        self.assertTrue(connection.closed)

    def test_non_admin_cannot_read_predictions(self):
        with patch(
            "main.get_db",
            side_effect=AssertionError("non-admin must not access profile data"),
        ):
            response = asyncio.run(
                main.admin_ai_predictions_page(AdminRequest(role="user"))
            )

        self.assertEqual(response.status_code, 303)

    def test_requested_profile_must_be_active_and_exist(self):
        cursor, connection = self.make_connection()
        with patch("main.get_db", return_value=connection):
            with self.assertRaises(HTTPException) as raised:
                asyncio.run(
                    main.admin_ai_predictions_page(AdminRequest(), user_id=999)
                )

        self.assertEqual(raised.exception.status_code, 404)
        self.assertTrue(cursor.closed)
        self.assertTrue(connection.closed)


if __name__ == "__main__":
    unittest.main()
