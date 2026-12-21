import pyotp

from tests.conftest import PASSWORD, login, signup, unique_email


def test_signup_creates_independent_church_workspace(client):
    a = signup(client, "Hope Chapel")
    me = a.me()
    assert me["product_name"] == "SanctumSure"
    assert [(m["organisation_name"], m["role"]) for m in me["memberships"]] == [("Hope Chapel", "church_admin")]


def test_weak_password_rejected(client):
    r = client.post("/api/auth/signup", json={"full_name": "X Y", "email": unique_email(), "password": "short",
                                              "church_name": "C1", "accept_terms": True})
    assert r.status_code == 422


def test_terms_must_be_accepted(client):
    r = client.post("/api/auth/signup", json={"full_name": "X Y", "email": unique_email(), "password": PASSWORD,
                                              "accept_terms": False})
    assert r.status_code == 422


def test_duplicate_email(client):
    a = signup(client)
    r = client.post("/api/auth/signup", json={"full_name": "X Y", "email": a.email, "password": PASSWORD,
                                              "accept_terms": True})
    assert r.status_code == 409


def test_login_wrong_password_and_lockout(client):
    a = signup(client)
    for _ in range(5):
        assert client.post("/api/auth/login", json={"email": a.email, "password": "wrong-password-x"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": a.email, "password": PASSWORD})
    assert r.status_code == 423


def test_unknown_email_same_error(client):
    r = client.post("/api/auth/login", json={"email": unique_email(), "password": "whatever-123456"})
    assert r.status_code == 401 and r.json()["detail"] == "Email or password is incorrect"


def test_rate_limit(client):
    email = unique_email()
    codes = [client.post("/api/auth/login", json={"email": email, "password": "x" * 12}).status_code for _ in range(12)]
    assert 429 in codes


def test_unauthenticated_requests_rejected(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_mfa_enrol_and_login(client):
    a = signup(client)
    secret = a.post("/api/auth/mfa/setup").json()["secret"]
    assert a.post("/api/auth/mfa/enable", json={"code": "000000"}).status_code == 400
    assert a.post("/api/auth/mfa/enable", json={"code": pyotp.TOTP(secret).now()}).status_code == 200
    r = client.post("/api/auth/login", json={"email": a.email, "password": PASSWORD}).json()
    assert r["mfa_required"] and r["access_token"] is None
    bad = client.post("/api/auth/mfa/verify", json={"challenge_token": r["challenge_token"], "code": "123456"})
    assert bad.status_code == 401
    ok = client.post("/api/auth/mfa/verify", json={"challenge_token": r["challenge_token"],
                                                   "code": pyotp.TOTP(secret).now()})
    assert ok.status_code == 200 and ok.json()["access_token"]


def test_challenge_token_cannot_be_used_as_access_token(client):
    a = signup(client)
    secret = a.post("/api/auth/mfa/setup").json()["secret"]
    a.post("/api/auth/mfa/enable", json={"code": pyotp.TOTP(secret).now()})
    ch = client.post("/api/auth/login", json={"email": a.email, "password": PASSWORD}).json()["challenge_token"]
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {ch}"}).status_code == 401


def test_refresh_rotation_and_reuse_detection(client):
    a = signup(client)
    r1 = client.post("/api/auth/refresh", json={"refresh_token": a.refresh_token})
    assert r1.status_code == 200
    new = r1.cookies.get("ss_refresh")
    assert new and r1.json()["refresh_token"] is None
    # Reusing the old token revokes the whole family, including the new one.
    assert client.post("/api/auth/refresh", json={"refresh_token": a.refresh_token}).status_code == 401
    assert client.post("/api/auth/refresh", json={"refresh_token": new}).status_code == 401


def test_password_reset_flow(client):
    from sqlalchemy import select
    from app.db import system_session
    from app.models import OutboxMessage
    a = signup(client)
    assert client.post("/api/auth/password-reset/request", json={"email": a.email}).status_code == 202
    assert client.post("/api/auth/password-reset/request", json={"email": unique_email()}).status_code == 202
    with system_session() as db:
        msg = db.scalars(select(OutboxMessage).where(OutboxMessage.to_address == a.email,
                                                     OutboxMessage.template_key == "password_reset")).first()
        token = msg.body.split("token=")[1]
        assert msg.status == "dev_held"
    new_pw = "Another-Strong-Pass-42"
    assert client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": new_pw}).status_code == 204
    assert client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": new_pw}).status_code == 400
    login(client, a.email, new_pw)
