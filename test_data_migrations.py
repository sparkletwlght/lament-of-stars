import os
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from chat_encryption import (
    ENCRYPTED_MESSAGE_PREFIX,
    ChatEncryptionError,
    decrypt_message,
    encrypt_message,
)
import migrate_chat_encryption
import migrate_match_scores


class MigrationCursor:
    def __init__(self, rows):
        self.rows = rows
        self.queries = []

    def execute(self, query, params=None):
        self.queries.append((query, params))

    def fetchall(self):
        return self.rows

    def close(self):
        pass


class MigrationConnection:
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


class DataMigrationTests(unittest.TestCase):
    def test_chat_migration_encrypts_plaintext_and_verifies_existing_ciphertext(self):
        key = Fernet.generate_key().decode("ascii")
        with patch.dict(os.environ, {"CHAT_ENCRYPTION_KEY": key}):
            already_encrypted = encrypt_message("pesan tersimpan")
            cursor = MigrationCursor([
                {"id": 1, "message": "pesan lama", "encryption_version": 0},
                {"id": 2, "message": already_encrypted, "encryption_version": 1},
            ])
            connection = MigrationConnection(cursor)
            with patch("migrate_chat_encryption.get_db", return_value=connection):
                migrated = migrate_chat_encryption.migrate_chat_messages()

            update = next(
                params for query, params in cursor.queries
                if query.startswith("UPDATE chat_messages")
            )
            self.assertEqual(migrated, 1)
            self.assertTrue(update[0].startswith(ENCRYPTED_MESSAGE_PREFIX))
            self.assertEqual(decrypt_message(update[0]), "pesan lama")
            self.assertEqual(update[1], 1)
            self.assertTrue(connection.committed)
            self.assertFalse(connection.rolled_back)

    def test_chat_migration_rolls_back_if_existing_ciphertext_uses_another_key(self):
        old_key = Fernet.generate_key().decode("ascii")
        new_key = Fernet.generate_key().decode("ascii")
        with patch.dict(os.environ, {"CHAT_ENCRYPTION_KEY": old_key}):
            encrypted = encrypt_message("pesan")
        cursor = MigrationCursor([{
            "id": 1,
            "message": encrypted,
            "encryption_version": 1,
        }])
        connection = MigrationConnection(cursor)

        with patch.dict(os.environ, {"CHAT_ENCRYPTION_KEY": new_key}), \
             patch("migrate_chat_encryption.get_db", return_value=connection):
            with self.assertRaises(ChatEncryptionError):
                migrate_chat_encryption.migrate_chat_messages()

        self.assertTrue(connection.rolled_back)
        self.assertFalse(connection.committed)

    def test_score_migration_updates_reconstructable_rows_and_counts_unavailable_ones(self):
        rows = [
            {
                "id": 3,
                "tanggal_lahir": "01-01-2000",
                "mbti": "INFJ",
                "golongan_darah": "A",
                "hobi": "membaca",
                "ekspektasi": "suka musik",
                "partner_tanggal_lahir": "02-02-2001",
                "partner_hobi": "musik",
                "partner_bio": "suka musik",
                "partner_ekspektasi": "",
                "matched_partner_name": "Partner",
                "matched_partner_mbti": "ENFJ",
                "matched_partner_goldar": "O",
            },
            {
                "id": 4,
                "tanggal_lahir": "01-01-2000",
                "mbti": "INFJ",
                "golongan_darah": "A",
                "hobi": "membaca",
                "ekspektasi": "suka musik",
                "partner_tanggal_lahir": None,
            },
        ]
        cursor = MigrationCursor(rows)
        connection = MigrationConnection(cursor)
        with patch("migrate_match_scores.get_db", return_value=connection), \
             patch("migrate_match_scores.predict_match_percentage", return_value=67.89):
            result = migrate_match_scores.migrate_match_scores()

        update = next(
            params for query, params in cursor.queries
            if query.startswith("UPDATE user_matches")
        )
        self.assertEqual(result, (1, 1))
        self.assertEqual(update, (67.89, 3))
        self.assertTrue(connection.committed)
        self.assertFalse(connection.rolled_back)


if __name__ == "__main__":
    unittest.main()
