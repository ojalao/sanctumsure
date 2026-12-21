import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, get_db
from app.api.schemas import (AcceptInviteIn, CodeIn, LoginIn, MeOut, MembershipOut, MfaSetupOut, MfaVerifyIn,
                             PasswordResetConfirmIn, PasswordResetRequestIn, RefreshIn, SignupIn, TokenOut)
from app.config import get_settings
from app.db import system_session
from app.models import (ChurchProfile, Invitation, Trustee, LoginEvent, Membership, Organisation, OrgType, OutboxMessage,
                        RefreshToken, User, UserStatus)
from app.security.crypto import decrypt_field, encrypt_field
from app.security.passwords import hash_password, new_token, token_digest, validate_password_strength, verify_password
from app.security.ratelimit import limiter
from app.security.rbac import CASCADING_ROLES, Role
from app.security.tokens import create_mfa_challenge_token, decode_token
from app.services import audit, billing
from app.services.auth import issue_tokens, platform_root, rotate_refresh

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _tokens(response: Response, access: str, refresh: str) -> TokenOut:
    """The refresh token goes in an httpOnly, SameSite=Strict cookie scoped to /api/auth, so page
    scripts (and any injected script) never see it. The short-lived access token is kept in memory."""
    s = get_settings()
    response.set_cookie(s.refresh_cookie_name, refresh, max_age=s.refresh_token_days * 86400, path="/api/auth",
                        httponly=True, secure=s.is_production, samesite="strict")
    return TokenOut(access_token=access, refresh_token=refresh if s.refresh_token_in_body else None)


def _refresh_from(request: Request, body: RefreshIn | None) -> str | None:
    return (body.refresh_token if body and body.refresh_token else None) or request.cookies.get(get_settings().refresh_cookie_name)


def _check_password(pw: str) -> None:
    problems = validate_password_strength(pw)
    if problems:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, {"password": problems})


@router.post("/signup", response_model=TokenOut, status_code=201)
def signup(body: SignupIn, request: Request, response: Response) -> TokenOut:
    if not body.accept_terms:
        raise HTTPException(422, "You must accept the terms and privacy notice")
    if not limiter.allow(f"signup:{client_ip(request)}", 5, 3600):
        raise HTTPException(429, "Too many sign-ups from this address. Try again later.")
    _check_password(body.password)
    with system_session() as db:
        if db.scalars(select(User).where(User.email == body.email)).first():
            # Same response shape as success would leak nothing more; we still refuse.
            raise HTTPException(409, "An account with this email already exists. Sign in or reset your password.")
        user = User(email=body.email, full_name=body.full_name, password_hash=hash_password(body.password))
        db.add(user)
        db.flush()
        if body.church_name:
            church = Organisation(type=OrgType.church, name=body.church_name, parent_id=platform_root(db).id)
            db.add(church)
            db.flush()
            db.add(ChurchProfile(organisation_id=church.id, legal_name=body.church_name, is_independent=True))
            db.add(Membership(user_id=user.id, organisation_id=church.id, role=Role.church_admin.value))
            billing.start_trial(db, church.id, get_settings().trial_plan_code)
            audit.record(db, action="church.created", entity_type="organisation", entity_id=church.id,
                         organisation_id=church.id, actor_user_id=user.id, after={"name": church.name},
                         ip=client_ip(request))
        audit.record(db, action="user.signup", entity_type="user", entity_id=user.id, actor_user_id=user.id,
                     ip=client_ip(request))
        access, refresh = issue_tokens(db, user.id, mfa=False)
    return _tokens(response, access, refresh)


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, request: Request, response: Response) -> TokenOut:
    s = get_settings()
    ip = client_ip(request)
    ua = (request.headers.get("user-agent") or "")[:400]
    if not limiter.allow(f"login:{ip}:{body.email.lower()}", s.login_rate_limit_per_minute):
        raise HTTPException(429, "Too many attempts. Wait a minute and try again.")
    generic = HTTPException(status.HTTP_401_UNAUTHORIZED, "Email or password is incorrect")
    with system_session() as db:
        user = db.scalars(select(User).where(User.email == body.email)).first()
        now = datetime.now(UTC)

        def event(success: bool, reason: str) -> None:
            db.add(LoginEvent(user_id=user.id if user else None, email=body.email, success=success, reason=reason,
                              ip=ip, user_agent=ua))

        if not user:
            verify_password(body.password, None)
            event(False, "unknown_email")
            db.commit()
            raise generic
        if user.locked_until and user.locked_until > now:
            event(False, "locked")
            db.commit()
            raise HTTPException(423, "This account is temporarily locked after repeated failed attempts.")
        if not verify_password(body.password, user.password_hash):
            user.failed_login_count += 1
            if user.failed_login_count >= s.max_failed_logins:
                user.locked_until = now + timedelta(minutes=s.lockout_minutes)
                user.failed_login_count = 0
            event(False, "bad_password")
            db.commit()
            raise generic
        if user.status != UserStatus.active:
            event(False, f"status_{user.status.value}")
            db.commit()
            raise HTTPException(403, "This account is not active. Contact your administrator.")
        user.failed_login_count = 0
        if user.mfa_enabled:
            event(True, "password_ok_mfa_pending")
            return TokenOut(mfa_required=True, challenge_token=create_mfa_challenge_token(user.id))
        user.last_login_at = now
        event(True, "ok")
        access, refresh = issue_tokens(db, user.id, mfa=False)
    return _tokens(response, access, refresh)


@router.post("/mfa/verify", response_model=TokenOut)
def mfa_verify(body: MfaVerifyIn, request: Request, response: Response) -> TokenOut:
    try:
        payload = decode_token(body.challenge_token, "mfa_challenge")
    except jwt.PyJWTError:
        raise HTTPException(401, "Sign-in step expired. Start again.") from None
    uid = uuid.UUID(payload["sub"])
    if not limiter.allow(f"mfa:{uid}", 5):
        raise HTTPException(429, "Too many attempts. Wait a minute and try again.")
    with system_session() as db:
        user = db.get(User, uid)
        if not user or not user.mfa_enabled or not pyotp.TOTP(decrypt_field(user.mfa_secret, "mfa_secret")).verify(body.code, valid_window=1):
            db.add(LoginEvent(user_id=uid, email=user.email if user else "", success=False, reason="bad_mfa",
                              ip=client_ip(request)))
            db.commit()
            raise HTTPException(401, "That code is not correct")
        user.last_login_at = datetime.now(UTC)
        db.add(LoginEvent(user_id=uid, email=user.email, success=True, reason="ok_mfa", ip=client_ip(request)))
        access, refresh = issue_tokens(db, uid, mfa=True)
    return _tokens(response, access, refresh)


@router.post("/refresh", response_model=TokenOut)
def refresh(request: Request, response: Response, body: RefreshIn | None = None) -> TokenOut:
    raw = _refresh_from(request, body)
    if not raw:
        raise HTTPException(401, "Please sign in again")
    with system_session() as db:
        out = rotate_refresh(db, raw)
        if not out:
            db.commit()
            raise HTTPException(401, "Please sign in again")
        _, access, new_raw = out
    return _tokens(response, access, new_raw)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, body: RefreshIn | None = None) -> None:
    """Holding the refresh token is the proof, so signing out works even after the access token expires.
    The whole token family (this browser's session) is revoked."""
    raw = _refresh_from(request, body)
    if raw:
        with system_session() as db:
            tok = db.scalars(select(RefreshToken).where(RefreshToken.token_hash == token_digest(raw))).first()
            if tok:
                db.execute(update(RefreshToken).where(RefreshToken.family_id == tok.family_id, RefreshToken.revoked_at.is_(None))
                           .values(revoked_at=datetime.now(UTC)))
    response.delete_cookie(get_settings().refresh_cookie_name, path="/api/auth")


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(current_user), db: Session = Depends(get_db, scope="function")) -> MeOut:
    rows = db.execute(select(Membership, Organisation).join(Organisation, Organisation.id == Membership.organisation_id)
                      .where(Membership.user_id == user.id, Membership.status == "active")).all()
    return MeOut(id=user.id, email=user.email, full_name=user.full_name, mfa_enabled=user.mfa_enabled,
                 product_name=get_settings().product_name,
                 memberships=[MembershipOut(id=m.id, organisation_id=o.id, organisation_name=o.name,
                                            organisation_type=o.type.value, role=m.role, status=m.status,
                                            expires_at=m.expires_at) for m, o in rows])


@router.post("/mfa/setup", response_model=MfaSetupOut)
def mfa_setup(user: User = Depends(current_user), db: Session = Depends(get_db, scope="function")) -> MfaSetupOut:
    if user.mfa_enabled:
        raise HTTPException(409, "Two-step verification is already on")
    secret = pyotp.random_base32()
    user.mfa_secret = encrypt_field(secret, "mfa_secret")
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name=get_settings().product_name)
    return MfaSetupOut(secret=secret, otpauth_uri=uri)


@router.post("/mfa/enable", response_model=TokenOut)
def mfa_enable(body: CodeIn, request: Request, response: Response, user: User = Depends(current_user),
               db: Session = Depends(get_db, scope="function")) -> TokenOut:
    """Turning MFA on proves the second factor, so the session is upgraded straight away (needed by
    administrators who must set up MFA before they can do anything else)."""
    if not user.mfa_secret or not pyotp.TOTP(decrypt_field(user.mfa_secret, "mfa_secret")).verify(body.code, valid_window=1):
        raise HTTPException(400, "That code is not correct")
    user.mfa_enabled = True
    audit.record(db, action="user.mfa_enabled", entity_type="user", entity_id=user.id, actor_user_id=user.id,
                 ip=client_ip(request))
    with system_session() as sdb:
        access, refresh = issue_tokens(sdb, user.id, mfa=True)
    return _tokens(response, access, refresh)


@router.post("/password-reset/request", status_code=202)
def password_reset_request(body: PasswordResetRequestIn, request: Request) -> dict:
    if not limiter.allow(f"pwreset:{client_ip(request)}", 5):
        raise HTTPException(429, "Too many requests")
    with system_session() as db:
        user = db.scalars(select(User).where(User.email == body.email)).first()
        if user and user.status == UserStatus.active:
            raw = new_token()
            user.password_reset_token_hash = token_digest(raw)
            user.password_reset_expires_at = datetime.now(UTC) + timedelta(hours=1)
            db.add(OutboxMessage(channel="email", to_address=user.email, template_key="password_reset",
                                 subject=f"Reset your {get_settings().product_name} password",
                                 body=f"Use this link within one hour: /reset-password?token={raw}",
                                 status="dev_held" if not get_settings().is_production else "queued"))
    # Identical response whether or not the account exists.
    return {"detail": "If an account exists for that email, we have sent reset instructions."}


@router.post("/password-reset/confirm", status_code=204)
def password_reset_confirm(body: PasswordResetConfirmIn, request: Request) -> None:
    _check_password(body.new_password)
    with system_session() as db:
        user = db.scalars(select(User).where(User.password_reset_token_hash == token_digest(body.token))).first()
        if not user or not user.password_reset_expires_at or user.password_reset_expires_at < datetime.now(UTC):
            raise HTTPException(400, "This reset link is invalid or has expired")
        user.password_hash = hash_password(body.new_password)
        user.password_reset_token_hash = None
        user.password_reset_expires_at = None
        user.failed_login_count = 0
        user.locked_until = None
        db.execute(update(RefreshToken).where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
                   .values(revoked_at=datetime.now(UTC)))
        audit.record(db, action="user.password_reset", entity_type="user", entity_id=user.id, actor_user_id=user.id,
                     ip=client_ip(request))


@router.post("/invitations/accept", response_model=TokenOut)
def accept_invitation(body: AcceptInviteIn, request: Request, response: Response) -> TokenOut:
    with system_session() as db:
        inv = db.scalars(select(Invitation).where(Invitation.token_hash == token_digest(body.token))).first()
        now = datetime.now(UTC)
        if not inv or inv.accepted_at or inv.revoked_at or inv.expires_at < now:
            raise HTTPException(400, "This invitation is invalid or has expired")
        user = db.scalars(select(User).where(User.email == inv.email)).first()
        if not user:
            if not body.password or not body.full_name:
                raise HTTPException(422, "Enter your name and choose a password to create your account")
            _check_password(body.password)
            user = User(email=inv.email, full_name=body.full_name, password_hash=hash_password(body.password))
            db.add(user)
            db.flush()
        elif not body.password or not verify_password(body.password, user.password_hash):
            raise HTTPException(401, "Enter your existing password to accept this invitation")
        role = Role(inv.role)
        existing = db.scalars(select(Membership).where(Membership.user_id == user.id,
                                                       Membership.organisation_id == inv.organisation_id,
                                                       Membership.role == role.value)).first()
        if existing:
            existing.status = "active"
        else:
            db.add(Membership(user_id=user.id, organisation_id=inv.organisation_id, role=role.value,
                              cascades=role in CASCADING_ROLES, granted_by=inv.invited_by,
                              expires_at=inv.access_expires_at))
        inv.accepted_at = now
        if inv.trustee_id:  # trustee portal invitation: link the account to the trustee record
            t = db.get(Trustee, inv.trustee_id)
            if t and t.organisation_id == inv.organisation_id and t.user_id is None:
                t.user_id = user.id
        audit.record(db, action="invitation.accepted", entity_type="invitation", entity_id=inv.id,
                     organisation_id=inv.organisation_id, actor_user_id=user.id, after={"role": role.value},
                     ip=client_ip(request))
        access, refresh = issue_tokens(db, user.id, mfa=False)
    return _tokens(response, access, refresh)
