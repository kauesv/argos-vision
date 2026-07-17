from cryptography.fernet import Fernet, InvalidToken

from config import get_settings


ENCRYPTED_VALUE_PREFIX = "fernet:"


class EncryptionConfigurationError(RuntimeError):
    """Raised when encryption is requested without a configured key."""


def generate_encryption_key() -> str:
    return Fernet.generate_key().decode("ascii")


def _get_fernet() -> Fernet:
    encryption_key = get_settings().api_key_encryption_key
    if not encryption_key:
        raise EncryptionConfigurationError(
            "API_KEY_ENCRYPTION_KEY is required to store or read AI provider API keys."
        )
    try:
        return Fernet(encryption_key.encode("ascii"))
    except ValueError as exc:
        raise EncryptionConfigurationError(
            "API_KEY_ENCRYPTION_KEY must be a valid Fernet key."
        ) from exc


def is_encrypted_value(value: str) -> bool:
    return value.startswith(ENCRYPTED_VALUE_PREFIX)


def encrypt_secret(value: str) -> str:
    token = _get_fernet().encrypt(value.encode("utf-8")).decode("ascii")
    return f"{ENCRYPTED_VALUE_PREFIX}{token}"


def decrypt_secret(value: str) -> str:
    if not is_encrypted_value(value):
        return value

    token = value.removeprefix(ENCRYPTED_VALUE_PREFIX)
    try:
        return _get_fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise EncryptionConfigurationError(
            "Could not decrypt AI provider API key. Check API_KEY_ENCRYPTION_KEY."
        ) from exc
