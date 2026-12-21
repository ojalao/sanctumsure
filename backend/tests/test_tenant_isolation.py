"""Tenant isolation at API and database level (spec sections 4 and 28.6)."""
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

from app.db import user_session
from tests.conftest import PASSWORD, login, make_denomination, signup


def test_church_cannot_see_other_church_via_api(client):
    a = signup(client, "Church A")
    b = signup(client, "Church B")
    b_id = b.first_org()
    b.post(f"/api/churches/{b_id}/trustees", json={"full_name": "Secret Trustee", "date_of_birth": "1970-01-01"})
    for url in [f"/api/orgs/{b_id}", f"/api/churches/{b_id}/dashboard", f"/api/churches/{b_id}/onboarding",
                f"/api/churches/{b_id}/assessments", f"/api/orgs/{b_id}/members", f"/api/orgs/{b_id}/audit"]:
        assert a.get(url).status_code == 404, url
    assert a.get(f"/api/churches/{b_id}/trustees").status_code == 404
    assert a.patch(f"/api/churches/{b_id}/onboarding", json={"legal_name": "Hijack"}).status_code == 404
    assert a.post(f"/api/orgs/{b_id}/invitations", json={"email": "x@test.example.org", "role": "church_admin"}).status_code == 404
    assert [o["name"] for o in a.get("/api/orgs").json()] == ["Church A"]


ORG_TABLES = ["organisations", "church_profiles", "trustees", "financial_years", "registration_assessments",
              "invitations", "memberships", "audit_logs"]


def test_database_rls_blocks_cross_tenant_rows_even_without_app_filters(client):
    a = signup(client, "RLS Church A")
    b = signup(client, "RLS Church B")
    b_id = uuid.UUID(b.first_org())
    b.post(f"/api/churches/{b_id}/trustees", json={"full_name": "Hidden Person"})
    b.put(f"/api/churches/{b_id}/financial-years", json={"year_end": "2025-12-31", "gross_income": 1000})
    b.post(f"/api/orgs/{b_id}/invitations", json={"email": "hidden@test.example.org", "role": "treasurer"})
    db = user_session(uuid.UUID(a.user_id))
    try:
        for t in ORG_TABLES:
            col = "id" if t == "organisations" else "organisation_id"
            n = db.execute(text(f"SELECT count(*) FROM {t} WHERE {col} = :b"), {"b": b_id}).scalar()
            assert n == 0, f"{t} leaked {n} rows"
        # Raw unfiltered select sees only own tenant's trustees (none) and own org.
        assert db.execute(text("SELECT count(*) FROM trustees")).scalar() == 0
        assert db.execute(text("SELECT count(*) FROM users WHERE email = :e"), {"e": b.email}).scalar() == 0
    finally:
        db.rollback()
        db.close()


def test_database_rls_blocks_cross_tenant_writes(client):
    a = signup(client, "Writer A")
    b = signup(client, "Writer B")
    db = user_session(uuid.UUID(a.user_id))
    try:
        with pytest.raises(Exception) as e:
            db.execute(text("INSERT INTO trustees (id, organisation_id, full_name, status, created_at, updated_at) "
                            "VALUES (gen_random_uuid(), :o, 'Injected', 'active', now(), now())"),
                       {"o": b.first_org()})
            db.flush()
        assert "row-level security" in str(e.value)
        db.rollback()
        # Granting oneself a role in another tenant is blocked by the database.
        with pytest.raises(Exception):
            db.execute(text("INSERT INTO memberships (id, user_id, organisation_id, role, cascades, status, created_at, updated_at) "
                            "VALUES (gen_random_uuid(), :u, :o, 'church_admin', false, 'active', now(), now())"),
                       {"u": a.user_id, "o": b.first_org()})
        db.rollback()
        n = db.execute(text("UPDATE church_profiles SET legal_name = 'x' WHERE organisation_id = :o"),
                       {"o": b.first_org()}).rowcount
        assert n == 0
    finally:
        db.rollback()
        db.close()


def test_no_context_sees_nothing(client):
    signup(client, "Context church")
    db = user_session(None)
    try:
        for t in ORG_TABLES + ["users"]:
            assert db.execute(text(f"SELECT count(*) FROM {t}")).scalar() == 0, t
    finally:
        db.close()


def test_audit_log_is_append_only(client):
    a = signup(client, "Audit church")
    db = user_session(uuid.UUID(a.user_id))
    try:
        with pytest.raises(Exception) as e:
            db.execute(text("UPDATE audit_logs SET action = 'tampered'"))
        assert "permission denied" in str(e.value)
        db.rollback()
        with pytest.raises(Exception):
            db.execute(text("DELETE FROM audit_logs"))
    finally:
        db.rollback()
        db.close()


def test_denomination_hierarchy_access(client):
    d1, d1_email = make_denomination("Denomination One")
    d2, d2_email = make_denomination("Denomination Two")
    admin1 = login(client, d1_email)
    admin2 = login(client, d2_email)
    region = admin1.post(f"/api/orgs/{d1}/children", json={"type": "region", "name": "North"}).json()
    district = admin1.post(f"/api/orgs/{region['id']}/children", json={"type": "district", "name": "Tyne"}).json()
    church = admin1.post(f"/api/orgs/{district['id']}/children", json={"type": "church", "name": "Tyne Chapel"}).json()
    indep = signup(client, "Independent Elsewhere")
    # Cascading access to descendants
    assert admin1.get(f"/api/churches/{church['id']}/dashboard").status_code == 200
    names = {o["name"] for o in admin1.get(f"/api/orgs/{d1}/children").json()}
    assert names == {"North", "Tyne", "Tyne Chapel"}
    # No access to other denominations or independent churches
    assert admin2.get(f"/api/churches/{church['id']}/dashboard").status_code == 404
    assert admin1.get(f"/api/churches/{indep.first_org()}/dashboard").status_code == 404
    assert admin1.get(f"/api/orgs/{d2}").status_code == 404
    # Cannot create structures of the wrong shape
    assert admin1.post(f"/api/orgs/{church['id']}/children", json={"type": "region", "name": "x"}).status_code in (403, 422)
    # Church admin of the new church does not see the denomination
    inv = admin1.post(f"/api/orgs/{church['id']}/invitations", json={"email": "tyne.admin@test.example.org",
                                                                      "role": "church_admin"}).json()
    r = client.post("/api/auth/invitations/accept", json={"token": inv["dev_token"], "full_name": "Tyne Admin",
                                                          "password": PASSWORD})
    tyne = login(client, "tyne.admin@test.example.org")
    assert tyne.get(f"/api/orgs/{d1}").status_code == 404
    assert tyne.get(f"/api/churches/{church['id']}/dashboard").status_code == 200
    # Consolidated dashboard
    dash = admin1.get(f"/api/denominations/{d1}/dashboard").json()
    assert dash["totals"]["total"] == 1 and dash["totals"]["not_onboarded"] == 1
    assert "North / Tyne" in dash["breakdown"]
    assert admin2.get(f"/api/denominations/{d1}/dashboard").status_code == 404


def test_suspended_user_loses_access_at_database_level(client):
    from app.db import system_session
    from app.models import User
    a = signup(client, "Suspend church")
    cid = a.first_org()
    with system_session() as db:
        u = db.get(User, uuid.UUID(a.user_id))
        u.status = "suspended"
    # Existing access token no longer works at API level...
    assert a.get(f"/api/churches/{cid}/dashboard").status_code == 401
    # ...and RLS returns nothing for that user even if a token were accepted.
    db = user_session(uuid.UUID(a.user_id))
    try:
        assert db.execute(text("SELECT count(*) FROM organisations")).scalar() == 0
    finally:
        db.close()


def test_adviser_access_expires(client):
    from app.db import system_session
    from app.models import Membership
    church = signup(client, "Client church")
    cid = church.first_org()
    expiry = (datetime.now(UTC) + timedelta(days=30)).isoformat()
    inv = church.post(f"/api/orgs/{cid}/invitations", json={"email": "adviser@test.example.org",
                                                            "role": "external_adviser", "expires_at": expiry}).json()
    client.post("/api/auth/invitations/accept", json={"token": inv["dev_token"], "full_name": "Ada Adviser",
                                                      "password": PASSWORD})
    adv = login(client, "adviser@test.example.org")
    assert adv.get(f"/api/churches/{cid}/dashboard").status_code == 200
    with system_session() as db:
        m = db.scalars(select(Membership).where(Membership.role == "external_adviser",
                                                Membership.organisation_id == uuid.UUID(cid))).one()
        assert m.expires_at is not None
        m.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    assert adv.get(f"/api/churches/{cid}/dashboard").status_code == 404
