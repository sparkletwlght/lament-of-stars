import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from cryptography.fernet import Fernet

from chat_encryption import decrypt_message
from migrate_mysql_to_neon import (
    _chat_row_for_neon,
    _legacy_datetime_timezone,
    _row_values,
)


class NeonMigrationTests(unittest.TestCase):
    def test_mysql_integer_flags_are_converted_to_postgres_booleans(self):
        row = {"is_searching": 1, "identity_edit_used": 0}
        values = _row_values(
            "user_profiles",
            ("is_searching", "identity_edit_used"),
            row,
            timezone.utc,
        )

        self.assertEqual(values, (True, False))

    def test_mysql_datetime_expirations_keep_the_configured_local_timezone(self):
        naive_expiry = datetime(2026, 12, 2, 12, 0)
        naive_created_at = datetime(2026, 12, 2, 5, 0)
        row = {
            "trial_expires_at": naive_expiry,
            "created_at": naive_created_at,
        }

        with patch.dict(os.environ, {"MYSQL_DATETIME_TIMEZONE": "+07:00"}):
            local_timezone = _legacy_datetime_timezone()
            values = _row_values(
                "user_matches",
                ("trial_expires_at", "created_at"),
                row,
                local_timezone,
            )

        self.assertEqual(values[0].utcoffset(), timedelta(hours=7))
        self.assertEqual(values[1].tzinfo, timezone.utc)
        self.assertEqual(values[0].hour, 12)

    def test_legacy_plaintext_chats_are_encrypted_as_they_are_imported(self):
        row = {"id": 9, "message": "legacy message"}
        existing_columns = ("id", "message")

        key = Fernet.generate_key().decode("ascii")
        with patch.dict(
            os.environ,
            {"CHAT_ENCRYPTION_KEY": key},
        ):
            migrated = _chat_row_for_neon(
                "chat_messages",
                row,
                existing_columns,
            )

        self.assertEqual(migrated["encryption_version"], 1)
        self.assertNotEqual(migrated["message"], row["message"])
        with patch.dict(os.environ, {"CHAT_ENCRYPTION_KEY": key}):
            self.assertEqual(decrypt_message(migrated["message"]), row["message"])

if __name__ == "__main__":
    unittest.main()
