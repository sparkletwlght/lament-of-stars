import asyncio
import unittest
from unittest.mock import patch

from fastapi import BackgroundTasks

import main


class SessionRequest:
    def __init__(self, role):
        self.session = {"user": {"id": 1, "username": "admin", "role": role}}


class AdminSeparationTests(unittest.TestCase):
    def setUp(self):
        self.request = SessionRequest("admin")

    def test_admin_user_pages_and_profile_submission_return_to_dashboard(self):
        responses = [
            asyncio.run(main.match_page(self.request, None)),
            asyncio.run(main.profile_page(self.request)),
            asyncio.run(main.chat_page(self.request, None)),
            asyncio.run(main.create_match(
                self.request, None, "Admin", "01-01-2000", "INFJ", "A", "Baca", "Ideal", None
            )),
        ]

        for response in responses:
            self.assertEqual(response.status_code, 303)
            self.assertEqual(response.headers["location"], "/admin")

    def test_admin_cannot_use_user_chat_or_connection_actions(self):
        responses = [
            asyncio.run(main.get_chat_history(1, self.request)),
            asyncio.run(main.post_chat_message(1, self.request)),
            asyncio.run(main.promote_match(1, self.request)),
            asyncio.run(main.reveal_match_contact(1, self.request)),
        ]

        self.assertEqual([response.status_code for response in responses], [403] * 4)

    def test_admin_navigation_context_does_not_load_a_user_profile(self):
        with patch("main.get_db", side_effect=AssertionError("admin navigation must not query user data")):
            self.assertEqual(
                main.nav_context(self.request.session["user"]),
                {"chat_count": 0, "unread_notifications": 0, "nav_profile": None},
            )

    def test_admin_cannot_create_a_card_for_an_admin_account(self):
        class FakeCursor:
            def __init__(self):
                self.queries = []

            def execute(self, query, params):
                self.queries.append((query, params))

            def fetchone(self):
                return {"id": 2, "username": "another-admin", "email": "admin@example.com", "role": "admin"}

            def close(self):
                pass

        class FakeConnection:
            def __init__(self):
                self.fake_cursor = FakeCursor()
                self.rolled_back = False

            def cursor(self, dictionary=False):
                return self.fake_cursor

            def start_transaction(self):
                pass

            def rollback(self):
                self.rolled_back = True

            def close(self):
                pass

        connection = FakeConnection()
        with patch("main.get_db", return_value=connection):
            response = asyncio.run(main.admin_create_card(
                self.request,
                BackgroundTasks(),
                2,
                "Nama",
                "01-01-2000",
                "INFJ",
                "A",
                "Baca",
                "Ideal",
                "Pasangan",
                "01-01-2000",
                "ENFJ",
                "O",
                "Musik",
                "Suka musik dan obrolan hangat.",
            ))

        self.assertEqual(response.status_code, 303)
        self.assertTrue(response.headers["location"].startswith("/admin?error="))
        self.assertTrue(connection.rolled_back)
        self.assertEqual(len(connection.fake_cursor.queries), 1)

    def test_dashboard_summarizes_connection_status_without_loading_chat_messages(self):
        matches = [
            {"match_status": "TRIAL"},
            {"match_status": "FIXED"},
            {"match_status": "PENDING"},
            {"match_status": "EXPIRED"},
        ]

        class FakeCursor:
            def __init__(self):
                self.query = ""
                self.queries = []

            def execute(self, query, params=None):
                self.query = query
                self.queries.append(query)

            def fetchall(self):
                if "FROM user_matches um" in self.query:
                    return matches
                return []

            def close(self):
                pass

        class FakeConnection:
            def __init__(self):
                self.fake_cursor = FakeCursor()

            def cursor(self, dictionary=False):
                return self.fake_cursor

            def close(self):
                pass

        connection = FakeConnection()
        with patch("main.get_db", return_value=connection), \
             patch("main.purge_expired_chats"), \
             patch("main.nav_context", return_value={}), \
             patch("main.templates.TemplateResponse", return_value=object()) as render:
            response = asyncio.run(main.admin_dashboard(self.request))

        self.assertIsNotNone(response)
        context = render.call_args.args[2]
        self.assertEqual(context["trial_match_count"], 1)
        self.assertEqual(context["fixed_match_count"], 1)
        self.assertFalse(any("chat_messages" in query for query in connection.fake_cursor.queries))
        self.assertFalse(any("security_logs" in query for query in connection.fake_cursor.queries))

    def test_admin_created_card_uses_model_prediction_not_submitted_score(self):
        class FakeCursor:
            def __init__(self):
                self.queries = []
                self.lastrowid = 51
                self.query = ""

            def execute(self, query, params=None):
                self.query = query
                self.queries.append((query, params))

            def fetchone(self):
                if "FROM users WHERE id = %s FOR UPDATE" in self.query:
                    return {"id": 2, "username": "member", "email": "member@example.com", "role": "user"}
                if "COUNT(DISTINCT" in self.query:
                    return {"total": 0}
                if "FROM user_profiles WHERE user_id = %s" in self.query:
                    return {"id": 9}
                if "INSERT INTO user_matches" in self.query:
                    return {"id": self.lastrowid}
                return None

            def close(self):
                pass

        class FakeConnection:
            def __init__(self):
                self.fake_cursor = FakeCursor()
                self.committed = False

            def cursor(self, dictionary=False):
                return self.fake_cursor

            def start_transaction(self):
                pass

            def commit(self):
                self.committed = True

            def rollback(self):
                pass

            def close(self):
                pass

        connection = FakeConnection()
        with patch("main.get_db", return_value=connection), \
             patch("main.predict_match_percentage", return_value=81.23) as predict, \
             patch("main.log_security_event"):
            response = asyncio.run(main.admin_create_card(
                self.request,
                BackgroundTasks(),
                2,
                "Nama",
                "01-01-2000",
                "INFJ",
                "A",
                "Membaca",
                "Suka musik",
                "Pasangan",
                "02-02-2001",
                "ENFJ",
                "O",
                "Musik",
                "Menyukai musik dan obrolan hangat",
            ))

        insert = next(
            params for query, params in connection.fake_cursor.queries
            if "INSERT INTO user_matches" in query
        )
        self.assertEqual(insert[-1], 81.23)
        self.assertEqual(predict.call_count, 1)
        self.assertTrue(connection.committed)
        self.assertEqual(response.status_code, 303)


if __name__ == "__main__":
    unittest.main()
