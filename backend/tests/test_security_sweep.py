"""Phase 8 security sweep: checks that cover every table and every route, so a new table or
endpoint that forgets tenant isolation fails here even if its own tests don't look for it."""
import base64
import json
import re
import time
import uuid

import jwt
from sqlalchemy import text

from tests.conftest import signup

# Tables written once and never changed by the application (history can't be rewritten).
INSERT_ONLY = ["audit_logs", "application_approvals", "trustee_declarations", "compliance_approvals", "login_events"]


def _owner_sql(sql, **params):
    from app.db import system_session
    with system_session() as db:
        return db.execute(text(sql), params).all()


def test_every_table_has_row_level_security():
    rows = _owner_sql("""
        SELECT c.relname, c.relrowsecurity, (SELECT count(*) FROM pg_policies p WHERE p.schemaname = 'public' AND p.tablename = c.relname)
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relname <> 'alembic_version'""")
    assert len(rows) > 40
    missing = [name for name, rls, policies in rows if not rls or policies == 0]
    assert missing == [], f"Tables without row-level security or policies: {missing}"


def test_application_role_cannot_bypass_policies():
    from app.config import get_settings
    app_role = get_settings().database_url.split("//")[1].split(":")[0]
    (row,) = _owner_sql("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = :r", r=app_role)
    assert row == (False, False)
    owned = _owner_sql("""SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                          WHERE n.nspname = 'public' AND pg_get_userbyid(c.relowner) = :r""", r=app_role)
    assert owned == [], "The application role must not own tables (owners skip row-level security)"
    for t in INSERT_ONLY:
        (priv,) = _owner_sql("SELECT has_table_privilege(:r, :t, 'UPDATE'), has_table_privilege(:r, :t, 'DELETE')", r=app_role, t=t)
        assert priv == (False, False), f"{t} must be insert-only for the application"


def test_no_org_scoped_read_route_leaks_across_churches(client):
    """Every GET route whose path is scoped to an organisation is called by a user of another church."""
    from app.main import app
    a, b = signup(client, "Sweep Church A"), signup(client, "Sweep Church B")
    target = a.first_org()
    org_params = {"org_id", "church_id", "organisation_id", "denomination_id"}
    checked, leaks = 0, []
    for route_path, ops in app.openapi()["paths"].items():  # every mounted route, however it is included
        params = set(re.findall(r"{(\w+)}", route_path))
        if "get" not in ops or not params or not params <= org_params:
            continue
        path = route_path
        for p in params:
            path = path.replace("{" + p + "}", target)
        query = {q["name"]: _example(q.get("schema", {})) for q in ops["get"].get("parameters", [])
                 if q.get("in") == "query" and q.get("required")}
        r = b.get(path, params=query)
        checked += 1
        if r.status_code not in (403, 404):
            leaks.append((route_path, r.status_code))
        own = a.get(path, params=query)
        assert own.status_code < 500 and not isinstance(own.json().get("detail") if own.status_code == 422 else None, list), \
            f"{route_path} answered its own church with {own.status_code}"
    assert checked >= 25
    assert leaks == [], f"Routes that answered another church's request: {leaks}"


def _example(schema: dict):
    kinds = [schema] + schema.get("anyOf", [])
    if any(k.get("format") == "date" for k in kinds):
        return "2025-12-31"
    if any(k.get("type") in ("integer", "number") for k in kinds):
        return 1
    return "x"


def _forge(payload, alg="HS256", key="wrong-key"):
    return jwt.encode(payload, key, algorithm=alg)


def test_tampered_or_unsigned_tokens_are_rejected(client):
    from app.config import get_settings
    a = signup(client)
    claims = jwt.decode(a.token, options={"verify_signature": False})
    header = base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).rstrip(b"=").decode()
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    s = get_settings()
    expired = {**claims, "exp": int(time.time()) - 10}
    for bad in [f"{header}.{body}.", _forge(claims), _forge(expired, key=s.jwt_secret),
                _forge({**claims, "sub": str(uuid.uuid4())}, key=s.jwt_secret),
                _forge({**claims, "typ": "refresh"}, key=s.jwt_secret)]:
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {bad}"}).status_code == 401


def test_security_headers_and_cors(client):
    r = client.get("/api/meta")
    for h, v in {"x-content-type-options": "nosniff", "x-frame-options": "DENY", "cache-control": "no-store"}.items():
        assert r.headers.get(h) == v
    assert "default-src 'none'" in r.headers.get("content-security-policy", "")
    pre = client.options("/api/auth/login", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert pre.headers.get("access-control-allow-origin") != "https://evil.example"


def test_hostile_input_is_handled(client):
    a = signup(client)
    cid = a.first_org()
    for q in ["' OR 1=1 --", "<script>alert(1)</script>", "%00", "a" * 5000]:
        r = a.post("/api/assistant/ask", json={"question": q[:1000]})
        assert r.status_code < 500
        assert a.get(f"/api/churches/{cid}/documents", params={"q": q}).status_code < 500
    assert a.get("/api/churches/not-a-uuid/dashboard").status_code == 422
