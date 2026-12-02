import asyncio
import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from cryptography.fernet import Fernet

import main
from chat_encryption import (
    ENCRYPTED_MESSAGE_PREFIX,
    ChatEncryptionError,
    LegacyChatMessageError,
    decrypt_message,
    encrypt_message,
)


class ChatRequest:
    def __init__(self, role="user", message=None):
        self.session = {"user": {"id": 7, "username": "member", "role": role}}
        self.message = message

    async def json(self):
        return {"message": self.message}


class ChatCursor:
    def __init__(self, stored_messages=None):
        self.query = ""
        self.queries = []
        self.parameters = []
        self.stored_messages = stored_messages or []

    def execute(self, query, params=None):
        self.query = query
        self.queries.append(query)
        self.parameters.append(params)

    def fetchone(self):
        if "FROM user_matches" in self.query:
            return {
                "id": 12,
                "match_status": "TRIAL",
                "connection_type": "trial",
                "trial_expires_at": datetime.now(timezone.utc) + timedelta(hours=1),
                "candidate_user_id": 8,
            }
        return None

    def fetchall(self):
        if "FROM chat_messages" in self.query:
            return self.stored_messages
        return []

    def close(self):
        pass


class ChatConnection:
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


class ChatEncryptionTests(unittest.TestCase):
    def setUp(self):
        self.key = Fernet.generate_key().decode("ascii")

    def test_encrypted_message_round_trips_and_hides_plaintext(self):
        with patch.dict(os.environ, {"CHAT_ENCRYPTION_KEY": self.key}):
            encrypted = encrypt_message("pesan rahasia")
            self.assertTrue(encrypted.startswith(ENCRYPTED_MESSAGE_PREFIX))
            self.assertNotIn("pesan rahasia", encrypted)
            self.assertEqual(decrypt_message(encrypted), "pesan rahasia")

    def test_missing_key_and_legacy_rows_fail_closed(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ChatEncryptionError):
                encrypt_message("pesan")
        with patch.dict(os.environ, {"CHAT_ENCRYPTION_KEY": self.key}):
            with self.assertRaises(LegacyChatMessageError):
                decrypt_message("pesan lama")
        with patch.dict(os.environ, {"CHAT_ENCRYPTION_KEY": "invalid"}):
            with self.assertRaises(ChatEncryptionError):
                encrypt_message("pesan")

    def test_post_chat_persists_ciphertext_only(self):
        cursor = ChatCursor()
        connection = ChatConnection(cursor)
        with patch.dict(os.environ, {"CHAT_ENCRYPTION_KEY": self.key}), \
             patch("main.purge_expired_chats"), \
             patch("main.get_db", return_value=connection):
            response = asyncio.run(
                main.post_chat_message(12, ChatRequest(message="pesan rahasia"))
            )

        self.assertEqual(response.status_code, 200)
        insert = next(
            (params for query, params in zip(cursor.queries, cursor.parameters)
             if "INSERT INTO chat_messages" in query),
            None,
        )
        self.assertIsNotNone(insert)
        self.assertNotIn("pesan rahasia", insert)
        with patch.dict(os.environ, {"CHAT_ENCRYPTION_KEY": self.key}):
            self.assertEqual(decrypt_message(insert[2]), "pesan rahasia")

    def test_chat_history_returns_decrypted_messages_to_participant(self):
        with patch.dict(os.environ, {"CHAT_ENCRYPTION_KEY": self.key}):
            encrypted = encrypt_message("pesan rahasia")
            cursor = ChatCursor(stored_messages=[{
                "sender_role": "user",
                "sender_user_id": 7,
                "message": encrypted,
                "encryption_version": 1,
                "time": "12:30",
            }])
            connection = ChatConnection(cursor)
            with patch("main.purge_expired_chats"), \
                 patch("main.get_db", return_value=connection):
                response = asyncio.run(main.get_chat_history(12, ChatRequest()))

        self.assertEqual(response.status_code, 200)
        body = json.loads(response.body)
        self.assertEqual(body["messages"][0]["message"], "pesan rahasia")
        self.assertEqual(body["messages"][0]["sender_role"], "me")

    def test_chat_history_does_not_expose_unmigrated_plaintext(self):
        cursor = ChatCursor(stored_messages=[{
            "sender_role": "user",
            "sender_user_id": 7,
            "message": "teks lama",
            "encryption_version": 0,
            "time": "12:30",
        }])
        connection = ChatConnection(cursor)
        with patch.dict(os.environ, {"CHAT_ENCRYPTION_KEY": self.key}), \
             patch("main.purge_expired_chats"), \
             patch("main.get_db", return_value=connection), \
             patch("main.logger.exception"):
            response = asyncio.run(main.get_chat_history(12, ChatRequest()))

        self.assertEqual(response.status_code, 503)
        self.assertNotIn(b"teks lama", response.body)

    def test_chat_write_without_key_returns_error_without_database_access(self):
        with patch.dict(os.environ, {}, clear=True), \
             patch("main.logger.exception"), \
             patch("main.get_db", side_effect=AssertionError("must fail before DB access")):
            response = asyncio.run(
                main.post_chat_message(12, ChatRequest(message="pesan rahasia"))
            )

        self.assertEqual(response.status_code, 503)


if __name__ == "__main__":
    unittest.main()
