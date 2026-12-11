"""Encryption for connector secrets (passwords, API keys) stored in the platform database.

Secrets are encrypted with Fernet (AES-128-CBC + HMAC-SHA256). The key is derived
from CONNECTOR_SECRET_KEY, so any sufficiently long random string works.
Decrypted values are only used inside connector adapters and never returned by the API.
"""
import base64
import hashlib
import json

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.config import get_settings
from app.core.errors import AppError


def _key(raw: str) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"nexora-connector-secrets:" + raw.encode()).digest()))


def _fernet() -> MultiFernet:
    """Encrypts with CONNECTOR_SECRET_KEY; also decrypts with any key in CONNECTOR_SECRET_KEY_PREVIOUS."""
    s = get_settings()
    keys = [_key(s.connector_secret_key.get_secret_value())]
    if s.connector_secret_key_previous:
        keys += [_key(k.strip()) for k in s.connector_secret_key_previous.get_secret_value().split(",") if k.strip()]
    return MultiFernet(keys)


def rotate_token(token: str | None) -> str | None:
    """Re-encrypt a stored secret with the current key (it may have been written with an old one)."""
    if not token:
        return token
    try:
        return _fernet().rotate(token.encode()).decode()
    except InvalidToken:
        raise AppError("A stored secret could not be decrypted with the current or previous keys.",
                       code="secret_unreadable", status_code=409)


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
