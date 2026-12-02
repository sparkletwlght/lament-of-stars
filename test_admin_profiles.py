import asyncio
import io
import unittest
from unittest.mock import mock_open, patch

from fastapi import BackgroundTasks

import main


class AdminRequest:
    def __init__(self, role="admin"):
        self.session = {"user": {"id": 1, "username": "admin", "role": role}}


class ProfileCursor:
    def __init__(self, profile=None, target=None):
        self.profile = profile or {"user_id": 2, "username": "member"}
        self.target = target or {"id": 2, "username": "member"}
        self.query = ""
        self.executed = []

    def execute(self, query, params=None):
        self.query = query
        self.executed.append((query, params))

    def fetchone(self):
        if "FROM users WHERE id = %s AND role = 'user'" in self.query:
            return self.target
        if "FROM user_profiles WHERE user_id = %s" in self.query:
            return None
        if "SELECT user_id FROM user_profiles" in self.query:
            return {"user_id": 2}
        if "SELECT up.user_id, u.username" in self.query:
            return self.profile
        return None

    def fetchall(self):
        if "FROM mbti_types" in self.query:
            return [{"code": value} for value in ("INFJ", "ENFJ", "INTJ")]
        return []

    def close(self):
        pass


class ProfileConnection:
    def __init__(self, cursor):
        self.fake_cursor = cursor
        self.committed = False
        self.rolled_back = False

    def cursor(self, dictionary=False):
        return self.fake_cursor

    def start_transaction(self):
        pass

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        pass


class AdminProfileCrudTests(unittest.TestCase):
    def test_create_profile_for_user_without_one(self):
        cursor = ProfileCursor()
        connection = ProfileConnection(cursor)
        upload = type("Upload", (), {
            "filename": "portrait.png",
            "size": 4,
            "file": io.BytesIO(b"image"),
        })()
        tasks = BackgroundTasks()

        with patch("main.get_db", return_value=connection), \
             patch("main.log_security_event"), \
             patch("builtins.open", mock_open()):
            response = asyncio.run(main.admin_create_profile(
                AdminRequest(), tasks, 2, "Member", "01-01-2000", "INFJ",
                "A", "Membaca", "Menyukai cerita hangat.", upload
            ))

        self.assertEqual(response.status_code, 201)
        self.assertTrue(connection.committed)
        self.assertTrue(any("INSERT INTO user_profiles" in query for query, _ in cursor.executed))
        self.assertEqual(len(tasks.tasks), 1)

    def test_update_profile_fields(self):
        cursor = ProfileCursor()
        connection = ProfileConnection(cursor)
        tasks = BackgroundTasks()

        with patch("main.get_db", return_value=connection), patch("main.log_security_event"):
            response = asyncio.run(main.admin_update_profile(
                7, main.AdminProfilePatch(nama="Nama baru", is_searching=False),
                AdminRequest(), tasks
            ))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(connection.committed)
        update_query, update_values = cursor.executed[-1]
        self.assertIn("UPDATE user_profiles SET nama = %s, is_searching = %s", update_query)
        self.assertEqual(update_values, ("Nama baru", False, 7))
        self.assertEqual(len(tasks.tasks), 1)

    def test_delete_profile_without_deleting_account(self):
        cursor = ProfileCursor(profile={"user_id": 2, "username": "member"})
        connection = ProfileConnection(cursor)

        with patch("main.get_db", return_value=connection), patch("main.log_security_event"):
            response = asyncio.run(main.admin_delete_profile(7, AdminRequest()))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(connection.committed)
        self.assertTrue(any("DELETE FROM user_profiles" in query for query, _ in cursor.executed))

    def test_non_admin_cannot_mutate_user_profiles(self):
        request = AdminRequest(role="user")
        with patch("main.get_db", side_effect=AssertionError("unauthorized requests must not access the database")):
            update_response = asyncio.run(main.admin_update_profile(
                7, main.AdminProfilePatch(nama="Nama baru"), request, BackgroundTasks()
            ))
            delete_response = asyncio.run(main.admin_delete_profile(7, request))
            create_response = asyncio.run(main.admin_create_profile(
                request, BackgroundTasks(), 2, "Member", "01-01-2000", "INFJ",
                "A", "Membaca", "Menyukai cerita hangat.", None
            ))

        self.assertEqual(
            [update_response.status_code, delete_response.status_code, create_response.status_code],
            [403, 403, 403],
        )

    def test_profile_validation_rejects_bad_birth_dates_and_empty_data(self):
        self.assertEqual(
            main.validate_admin_profile_values({"tanggal_lahir": "31-02-2000"}).status_code,
            422,
        )
        self.assertEqual(
            main.validate_admin_profile_values({"nama": "  "}).status_code,
            422,
        )


class AdminPendingCardListTests(unittest.TestCase):
    def test_non_admin_cannot_open_pending_card_list(self):
        request = AdminRequest(role="user")
        with patch("main.get_db", side_effect=AssertionError("unauthorized requests must not access the database")):
            response = asyncio.run(main.admin_pending_cards_page(request))

        self.assertEqual(response.status_code, 303)
        self.assertIn("/login", response.headers["location"])

    def test_admin_page_loads_pending_cards_and_latest_profile_values(self):
        pending_cards = [{"match_id": 41, "username": "member", "nama": "Latest name"}]

        class PendingCursor:
            def __init__(self):
                self.query = ""
                self.closed = False

            def execute(self, query, params=None):
                self.query = query

            def fetchall(self):
                return pending_cards

            def close(self):
                self.closed = True

        class PendingConnection:
            def __init__(self, cursor):
                self.fake_cursor = cursor
                self.closed = False

            def cursor(self, dictionary=False):
                return self.fake_cursor

            def close(self):
                self.closed = True

        cursor = PendingCursor()
        connection = PendingConnection(cursor)
        with patch("main.get_db", return_value=connection), \
             patch("main.nav_context", return_value={}), \
             patch("main.templates.TemplateResponse", return_value=object()) as render:
            response = asyncio.run(main.admin_pending_cards_page(AdminRequest()))

        self.assertIsNotNone(response)
        self.assertIn("WHERE um.match_status = 'PENDING' AND u.role = 'user'", cursor.query)
        self.assertIn("COALESCE(up.nama, um.nama)", cursor.query)
        self.assertEqual(render.call_args.args[1], "card_list.html")
        self.assertEqual(render.call_args.args[2]["pending_cards"], pending_cards)
        self.assertTrue(cursor.closed)
        self.assertTrue(connection.closed)


class AdminProfileDirectoryTests(unittest.TestCase):
    def test_directory_lists_user_profiles_separately_from_match_cards(self):
        profiles = [
            {"id": 11, "user_id": 2, "username": "member_one", "nama": "Satu"},
            {"id": 12, "user_id": 3, "username": "member_two", "nama": "Dua"},
        ]
        users_without_profile = [{"id": 4, "username": "member_three"}]

        class DirectoryCursor:
            def __init__(self):
                self.query = ""
                self.queries = []
                self.closed = False

            def execute(self, query, params=None):
                self.query = query
                self.queries.append(query)

            def fetchall(self):
                if "SELECT up.*" in self.query:
                    return profiles
                if "LEFT JOIN user_profiles up" in self.query:
                    return users_without_profile
                if "FROM mbti_types" in self.query:
                    return [{"code": "INFJ"}]
                return []

            def close(self):
                self.closed = True

        class DirectoryConnection:
            def __init__(self, cursor):
                self.fake_cursor = cursor
                self.closed = False

            def cursor(self, dictionary=False):
                return self.fake_cursor

            def close(self):
                self.closed = True

        cursor = DirectoryCursor()
        connection = DirectoryConnection(cursor)
        with patch("main.get_db", return_value=connection), \
             patch("main.nav_context", return_value={}), \
             patch("main.templates.TemplateResponse", return_value=object()) as render:
            response = asyncio.run(main.admin_profiles_page(AdminRequest()))

        context = render.call_args.args[2]
        self.assertIsNotNone(response)
        self.assertEqual(render.call_args.args[1], "admin_profiles.html")
        self.assertEqual(context["profiles"], profiles)
        self.assertEqual(context["users_without_profile"], users_without_profile)
        profile_query = cursor.queries[0]
        self.assertIn("SELECT up.*", profile_query)
        self.assertIn("FROM user_profiles up", profile_query)
        self.assertIn("WHERE u.role = 'user'", profile_query)
        self.assertTrue(cursor.closed)
        self.assertTrue(connection.closed)


if __name__ == "__main__":
    unittest.main()
