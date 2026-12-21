import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog

SENSITIVE_KEYS = {"password_hash", "mfa_secret", "date_of_birth", "home_address", "token_hash",
                  "password_reset_token_hash"}


def _redact(d: dict | None) -> dict | None:
    if d is None:
        return None
    return {k: ("[redacted]" if k in SENSITIVE_KEYS else v) for k, v in d.items()}


def record(db: Session, *, action: str, entity_type: str, entity_id: Any = None, organisation_id: uuid.UUID | None = None,
           actor_user_id: uuid.UUID | None = None, before: dict | None = None, after: dict | None = None,
           ip: str | None = None) -> None:
    db.add(AuditLog(action=action, entity_type=entity_type, entity_id=str(entity_id) if entity_id else None,
                    organisation_id=organisation_id, actor_user_id=actor_user_id, before=_redact(before),
                    after=_redact(after), ip=ip))
