import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Organisation, OrgType, RefreshToken
from app.security.passwords import new_token, token_digest
from app.security.tokens import create_access_token


def platform_root(db: Session) -> Organisation:
    root = db.scalars(select(Organisation).where(Organisation.type == OrgType.platform)).first()
    if not root:
        raise RuntimeError("Platform root organisation missing; run the seed command")
    return root


def issue_tokens(db: Session, user_id: uuid.UUID, mfa: bool, family_id: uuid.UUID | None = None) -> tuple[str, str]:
    s = get_settings()
    raw = new_token()
    db.add(RefreshToken(user_id=user_id, token_hash=token_digest(raw), family_id=family_id or uuid.uuid4(), mfa=mfa,
                        expires_at=datetime.now(UTC) + timedelta(days=s.refresh_token_days)))
    return create_access_token(user_id, mfa), raw


def rotate_refresh(db: Session, raw: str) -> tuple[uuid.UUID, str, str] | None:
    """Rotate a refresh token. Reuse of a revoked token revokes the whole family."""
    now = datetime.now(UTC)
    tok = db.scalars(select(RefreshToken).where(RefreshToken.token_hash == token_digest(raw))).first()
    if not tok:
        return None
    if tok.revoked_at is not None:
        db.execute(update(RefreshToken).where(RefreshToken.family_id == tok.family_id, RefreshToken.revoked_at.is_(None))
                   .values(revoked_at=now))
        return None
    if tok.expires_at <= now:
        return None
    tok.revoked_at = now
    access, new_raw = issue_tokens(db, tok.user_id, mfa=tok.mfa, family_id=tok.family_id)
    return tok.user_id, access, new_raw
