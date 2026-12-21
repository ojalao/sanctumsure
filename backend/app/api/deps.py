import ipaddress
import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db import user_session
from app.models import User, UserStatus
from app.security.tokens import decode_token

bearer = HTTPBearer(auto_error=False)


@dataclass
class Principal:
    user_id: uuid.UUID
    mfa: bool


def get_principal(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Principal:
    if not creds:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    try:
        payload = decode_token(creds.credentials, "access")
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired or invalid") from None
    return Principal(uuid.UUID(payload["sub"]), bool(payload.get("mfa")))


def get_db(principal: Principal = Depends(get_principal)) -> Iterator[Session]:
    """One transaction per request. Always declare it with scope="function" so the commit happens
    before the response is sent: a client must never see success for a change that was not saved."""
    db = user_session(principal.user_id)
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def current_user(principal: Principal = Depends(get_principal), db: Session = Depends(get_db, scope="function")) -> User:
    user = db.get(User, principal.user_id)
    if not user or user.status != UserStatus.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account is not active")
    return user


def client_ip(request: Request) -> str | None:
    """Client IP for audit and rate limiting. Behind a proxy, configure uvicorn --proxy-headers."""
    host = request.client.host if request.client else None
    try:
        return str(ipaddress.ip_address(host)) if host else None
    except ValueError:
        return None
