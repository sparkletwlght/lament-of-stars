import os

from cryptography.fernet import Fernet, InvalidToken


ENCRYPTED_MESSAGE_PREFIX = "fernet:v1:"


class ChatEncryptionError(ValueError):
    pass


class LegacyChatMessageError(ChatEncryptionError):
    pass


def _get_fernet():
    key = os.getenv("CHAT_ENCRYPTION_KEY")
    if not key:
        raise ChatEncryptionError(
            "CHAT_ENCRYPTION_KEY is required to read or write chat messages."
        )
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as error:
        raise ChatEncryptionError(
            "CHAT_ENCRYPTION_KEY must be a valid Fernet key."
        ) from error


def validate_encryption_key():
    _get_fernet()


def encrypt_message(message):
    if not isinstance(message, str):
        raise TypeError("Chat messages must be strings.")
    token = _get_fernet().encrypt(message.encode("utf-8")).decode("ascii")
    return f"{ENCRYPTED_MESSAGE_PREFIX}{token}"


def decrypt_message(stored_message):
    if not isinstance(stored_message, str):
        raise TypeError("Stored chat messages must be strings.")
    if not stored_message.startswith(ENCRYPTED_MESSAGE_PREFIX):
        raise LegacyChatMessageError(
            "Plaintext chat rows must be migrated before they can be read."
        )
    token = stored_message[len(ENCRYPTED_MESSAGE_PREFIX):]
    try:
        return _get_fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeEncodeError) as error:
        raise ChatEncryptionError(
            "Could not decrypt chat message; verify CHAT_ENCRYPTION_KEY."
        ) from error
