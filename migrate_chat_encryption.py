from chat_encryption import (
    ChatEncryptionError,
    decrypt_message,
    encrypt_message,
    validate_encryption_key,
)
from main import get_db


def migrate_chat_messages():
    validate_encryption_key()
    connection = get_db()
    cursor = connection.cursor()
    try:
        cursor.execute(
            "SELECT id, message, encryption_version FROM chat_messages FOR UPDATE"
        )
        rows = cursor.fetchall()
        migrated = 0
        for row in rows:
            if row["encryption_version"] == 1:
                decrypt_message(row["message"])
                continue
            if row["encryption_version"] != 0:
                raise ChatEncryptionError(
                    f"Unsupported chat encryption version on row {row['id']}."
                )
            cursor.execute(
                "UPDATE chat_messages SET message = %s, encryption_version = 1 "
                "WHERE id = %s AND encryption_version = 0",
                (encrypt_message(row["message"]), row["id"]),
            )
            migrated += 1
        connection.commit()
        return migrated
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


if __name__ == "__main__":
    print(f"Encrypted {migrate_chat_messages()} existing chat messages.")
