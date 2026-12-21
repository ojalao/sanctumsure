"""Phase 8: refresh-token cookie, encrypted MFA secrets, enforced MFA for administrators,
production configuration guards and the shared (Redis) rate limiter."""
import os
import uuid

import pyotp
import pytest
from sqlalchemy import text

from tests.conftest import PASSWORD, login, make_denomination, signup


def _cookie_header(resp):
    return [v for k, v in resp.headers.multi_items() if k.lower() == "set-cookie"]


def test_refresh_token_is_an_httponly_cookie_only(client):
    email = f"cookie-{uuid.uuid4().hex[:8]}@example.org"
    r = client.post("/api/auth/signup", json={"full_name": "Cookie Test", "email": email, "password": PASSWORD,
                                              "church_name": "Cookie Church", "accept_terms": True})
    assert r.json()["refresh_token"] is None
    (cookie,) = [c for c in _cookie_header(r) if c.startswith("ss_refresh=")]
    low = cookie.lower()
    assert "httponly" in low and "samesite=strict" in low and "path=/api/auth" in low
    # Refresh works from the cookie alone, and rotates it.
    old = r.cookies.get("ss_refresh")
    r2 = client.post("/api/auth/refresh")
    assert r2.status_code == 200 and r2.json()["access_token"] and r2.cookies.get("ss_refresh") != old
    # Signing out revokes this browser's session and clears the cookie.
    current = r2.cookies.get("ss_refresh")
    out = client.post("/api/auth/logout")
    assert out.status_code == 204 and any("ss_refresh=" in c and "max-age=0" in c.lower() for c in _cookie_header(out))
    client.cookies.clear()
    assert client.post("/api/auth/refresh", json={"refresh_token": current}).status_code == 401
    assert client.post("/api/auth/refresh").status_code == 401


def test_mfa_secret_is_encrypted_at_rest(client):
    from app.db import system_session
    a = signup(client)
    secret = a.post("/api/auth/mfa/setup").json()["secret"]
    with system_session() as db:
        stored = db.execute(text("SELECT mfa_secret FROM users WHERE id = :i"), {"i": a.user_id}).scalar()
    assert stored.startswith("enc1:") and secret not in stored
    r = a.post("/api/auth/mfa/enable", json={"code": pyotp.TOTP(secret).now()})
    assert r.status_code == 200 and r.json()["access_token"]
    ch = client.post("/api/auth/login", json={"email": a.email, "password": PASSWORD}).json()
    ok = client.post("/api/auth/mfa/verify", json={"challenge_token": ch["challenge_token"], "code": pyotp.TOTP(secret).now()})
    assert ok.status_code == 200


def test_legacy_plaintext_secret_still_works(client):
    from app.db import system_session
    a = signup(client)
    secret = pyotp.random_base32()
    with system_session() as db:
        db.execute(text("UPDATE users SET mfa_secret = :s, mfa_enabled = true WHERE id = :i"), {"s": secret, "i": a.user_id})
    ch = client.post("/api/auth/login", json={"email": a.email, "password": PASSWORD}).json()
    assert client.post("/api/auth/mfa/verify", json={"challenge_token": ch["challenge_token"],
                                                     "code": pyotp.TOTP(secret).now()}).status_code == 200


@pytest.fixture
def admin_mfa_required(monkeypatch):
    from app.config import get_settings
    monkeypatch.setenv("REQUIRE_MFA_FOR_ADMINS", "true")
    get_settings.cache_clear()
    yield
    monkeypatch.delenv("REQUIRE_MFA_FOR_ADMINS")
    get_settings.cache_clear()


def test_administrators_must_turn_on_mfa(client, admin_mfa_required):
    did, email = make_denomination("MFA Denomination")
    d = login(client, email)
    r = d.get(f"/api/orgs/{did}/billing")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "mfa_required"
    assert d.get("/api/auth/me").status_code == 200  # can still see who they are and set up MFA
    secret = d.post("/api/auth/mfa/setup").json()["secret"]
    up = d.post("/api/auth/mfa/enable", json={"code": pyotp.TOTP(secret).now()})
    assert up.status_code == 200
    d.token = up.json()["access_token"]
    assert d.get(f"/api/orgs/{did}/billing").status_code == 200
    # The second factor survives a session refresh (otherwise admins would be locked out every 15 minutes).
    r2 = client.post("/api/auth/refresh")
    assert r2.status_code == 200
    d.token = r2.json()["access_token"]
    assert d.get(f"/api/orgs/{did}/billing").status_code == 200
    # Church roles aren't in the required list by default.
    c = signup(client)
    assert c.get(f"/api/orgs/{c.first_org()}/billing").status_code == 200


def test_production_refuses_unsafe_settings(monkeypatch):
    from app.config import get_settings
    base = {"ENVIRONMENT": "production", "JWT_SECRET": "x" * 40, "STORAGE_ENCRYPTION_KEY": "y" * 40,
            "SCANNER": "clamav", "FIELD_ENCRYPTION_KEY": "z" * 40, "REQUIRE_MFA_FOR_ADMINS": "true",
            "REDIS_URL": "redis://localhost:6379/0"}
    try:
        for missing, message in [("FIELD_ENCRYPTION_KEY", "FIELD_ENCRYPTION_KEY"), ("REQUIRE_MFA_FOR_ADMINS", "MFA"),
                                 ("REDIS_URL", "REDIS_URL")]:
            for k, v in base.items():
                monkeypatch.setenv(k, v)
            monkeypatch.delenv(missing)
            get_settings.cache_clear()
            with pytest.raises(RuntimeError, match=message):
                get_settings()
        for k, v in base.items():
            monkeypatch.setenv(k, v)
        get_settings.cache_clear()
        assert get_settings().is_production
    finally:
        for k in base:
            monkeypatch.delenv(k, raising=False)
        get_settings.cache_clear()


def test_redis_rate_limiter_is_shared_and_fails_open():
    from app.security.ratelimit import RedisRateLimiter
    url = os.environ.get("REDIS_TEST_URL", "redis://127.0.0.1:6379/15")
    a, b = RedisRateLimiter(url, prefix=f"t{uuid.uuid4().hex[:6]}:"), None
    b = RedisRateLimiter(url, prefix=a._prefix)  # a second API instance
    try:
        a._r.ping()
    except Exception:
        pytest.fail(f"Redis is required for this test (set REDIS_TEST_URL); could not reach {url}")
    assert a.allow("login:x", 2) and b.allow("login:x", 2)
    assert not a.allow("login:x", 2) and not b.allow("login:x", 2)
    assert a.allow("login:y", 2)
    a.reset()
    assert b.allow("login:x", 2)
    a.reset()
    down = RedisRateLimiter("redis://127.0.0.1:1/0")
    assert down.allow("anything", 1) and down.allow("anything", 1)
