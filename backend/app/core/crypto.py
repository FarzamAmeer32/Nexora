"""Encryption for connector secrets (passwords, API keys) stored in the platform database.

Secrets are encrypted with Fernet (AES-128-CBC + HMAC-SHA256). The key is derived
from CONNECTOR_SECRET_KEY, so any sufficiently long random string works.
Decrypted values are only used inside connector adapters and never returned by the API.
"""
import base64
import hashlib
import json

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings
from app.core.errors import AppError


def _fernet() -> Fernet:
    raw = get_settings().connector_secret_key.get_secret_value().encode()
    key = base64.urlsafe_b64encode(hashlib.sha256(b"nexora-connector-secrets:" + raw).digest())
    return Fernet(key)


def encrypt_secrets(values: dict[str, str]) -> str | None:
    clean = {k: v for k, v in values.items() if v}
    if not clean:
        return None
    return _fernet().encrypt(json.dumps(clean).encode()).decode()


def decrypt_secrets(token: str | None) -> dict[str, str]:
    if not token:
        return {}
    try:
        return json.loads(_fernet().decrypt(token.encode()))
    except (InvalidToken, ValueError):
        raise AppError(
            "Stored connector credentials could not be decrypted. Re-enter them on the Integrations page.",
            code="secret_unreadable", status_code=409,
        )
