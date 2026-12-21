"""Field-level encryption for small secrets stored in the database (MFA secrets).

AES-256-GCM with a random nonce. The purpose string is bound as associated data, so a value
copied from one column can't be decrypted as another. Values written before encryption was
introduced (no prefix) are still read, and migration 0009 encrypts them.
In production FIELD_ENCRYPTION_KEY comes from the secrets manager (or a KMS data key).
"""
import base64
import hashlib
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import get_settings

PREFIX = "enc1:"


def _key() -> bytes:
    return hashlib.sha256(get_settings().field_encryption_key.encode()).digest()


def encrypt_field(value: str | None, purpose: str) -> str | None:
    if value is None:
        return None
    nonce = os.urandom(12)
    ct = AESGCM(_key()).encrypt(nonce, value.encode(), purpose.encode())
    return PREFIX + base64.urlsafe_b64encode(nonce + ct).decode()


def decrypt_field(value: str | None, purpose: str) -> str | None:
    if value is None or not value.startswith(PREFIX):
        return value
    blob = base64.urlsafe_b64decode(value[len(PREFIX):])
    return AESGCM(_key()).decrypt(blob[:12], blob[12:], purpose.encode()).decode()
