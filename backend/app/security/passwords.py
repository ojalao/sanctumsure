import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_ph = PasswordHasher()  # Argon2id with library defaults (OWASP-aligned)

# Minimal deny-list; production should also check breached-password corpora (k-anonymity API).
_COMMON = {"password", "password123", "12345678", "123456789", "qwerty123", "churchchurch", "letmein123"}


def validate_password_strength(pw: str) -> list[str]:
    problems = []
    if len(pw) < 12:
        problems.append("Use at least 12 characters.")
    if pw.lower() in _COMMON:
        problems.append("This password is too common.")
    if len(set(pw)) < 5:
        problems.append("Use a more varied password.")
    return problems


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, hashed: str | None) -> bool:
    if not hashed:
        _ph.hash("timing-equaliser")
        return False
    try:
        return _ph.verify(hashed, pw)
    except (VerificationError, InvalidHashError):
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
