"""Integration test fixtures: a real PostgreSQL database with migrations and RLS applied.

Tests connect as the RLS-restricted app role, exactly like production.
"""
import os
import subprocess
import sys
import uuid

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://sanctumsure_app:devapp@localhost:5432/sanctumsure_test")
os.environ.setdefault("DATABASE_OWNER_URL", "postgresql+psycopg://sanctumsure_owner:devowner@localhost:5432/sanctumsure_test")
os.environ.setdefault("ENVIRONMENT", "test")
import tempfile  # noqa: E402
os.environ.setdefault("STORAGE_DIR", tempfile.mkdtemp(prefix="sanctumsure-test-storage-"))
os.environ.setdefault("LLM_PROVIDER", "none")

import pytest  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="session", autouse=True)
def database():
    owner = create_engine(os.environ["DATABASE_OWNER_URL"])
    with owner.begin() as c:
        c.execute(text("DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public"))
    owner.dispose()
    env = {**os.environ, "MIGRATION_DATABASE_URL": os.environ["DATABASE_OWNER_URL"]}
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env, check=True)
    from app.db import system_session
    from app.seed.seed import seed_platform, seed_rules
    with system_session() as db:
        seed_platform(db)
        seed_rules(db)
        from app.services.regulatory import seed_knowledge
        seed_knowledge(db)
        from app.services.billing import seed_plans
        seed_plans(db)
    yield


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    from app.security.ratelimit import limiter
    limiter.reset()
    yield


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


PASSWORD = "Correct-Horse-Battery-9"


def unique_email(prefix="user"):
    return f"{prefix}.{uuid.uuid4().hex[:10]}@test.example.org"


class Actor:
    def __init__(self, client, token, email, user_id=None):
        self.client, self.token, self.email, self.user_id = client, token, email, user_id

    @property
    def h(self):
        return {"Authorization": f"Bearer {self.token}"}

    def get(self, url, **kw):
        return self.client.get(url, headers=self.h, **kw)

    def post(self, url, json=None, **kw):
        return self.client.post(url, headers=self.h, json=json, **kw)

    def patch(self, url, json=None, **kw):
        return self.client.patch(url, headers=self.h, json=json, **kw)

    def put(self, url, json=None, **kw):
        return self.client.put(url, headers=self.h, json=json, **kw)

    def me(self):
        return self.get("/api/auth/me").json()

    def first_org(self, type_=None):
        ms = self.me()["memberships"]
        return next(m["organisation_id"] for m in ms if type_ is None or m["organisation_type"] == type_)


def signup(client, church_name="Test Church", name="Test Admin"):
    email = unique_email()
    r = client.post("/api/auth/signup", json={"full_name": name, "email": email, "password": PASSWORD,
                                              "church_name": church_name, "accept_terms": True})
    assert r.status_code == 201, r.text
    a = Actor(client, r.json()["access_token"], email)
    a.refresh_token = r.cookies.get("ss_refresh")  # httpOnly cookie, never in the body
    a.user_id = a.me()["id"]
    return a


def login(client, email, password=PASSWORD):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return Actor(client, r.json()["access_token"], email)


def make_platform_user(email, role, cascades=False):
    """Create a platform-level user directly (as an operator would at install time)."""
    from sqlalchemy import select
    from app.db import system_session
    from app.models import Membership, Organisation, OrgType, User
    from app.security.passwords import hash_password
    with system_session() as db:
        root = db.scalars(select(Organisation).where(Organisation.type == OrgType.platform)).first()
        u = User(email=email, full_name=role, password_hash=hash_password(PASSWORD))
        db.add(u)
        db.flush()
        db.add(Membership(user_id=u.id, organisation_id=root.id, role=role, cascades=cascades))
        return u.id, root.id


def make_denomination(name="Test Denomination"):
    """Create a denomination with an admin (platform onboarding of a denominational customer)."""
    from sqlalchemy import select
    from app.db import system_session
    from app.models import Membership, Organisation, OrgType, User
    from app.security.passwords import hash_password
    email = unique_email("denom")
    with system_session() as db:
        root = db.scalars(select(Organisation).where(Organisation.type == OrgType.platform)).first()
        d = Organisation(type=OrgType.denomination, name=name, parent_id=root.id)
        db.add(d)
        u = User(email=email, full_name="Denomination Admin", password_hash=hash_password(PASSWORD))
        db.add(u)
        db.flush()
        db.add(Membership(user_id=u.id, organisation_id=d.id, role="denomination_admin", cascades=True))
        did = d.id
    return str(did), email


def add_member(org_id, role, email=None):
    """Give a new user a role in an organisation directly (as an accepted invitation would)."""
    from app.db import system_session
    from app.models import Membership, User
    from app.security.passwords import hash_password
    email = email or unique_email(role)
    with system_session() as db:
        u = User(email=email, full_name=role, password_hash=hash_password(PASSWORD))
        db.add(u)
        db.flush()
        db.add(Membership(user_id=u.id, organisation_id=uuid.UUID(str(org_id)), role=role,
                          cascades=role in {"denomination_admin", "regional_admin", "platform_super_admin"}))
    return email
