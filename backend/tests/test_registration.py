"""Phase 3: the end-to-end Baptist church journey from the spec (section 24), plus the safeguards
around declarations, drafting, approvals, submission and outcome."""
import io
from datetime import UTC, datetime
import uuid
import zipfile

import pytest
from sqlalchemy import text

from app.config import get_settings
from app.db import user_session
from app.documents import ai as ai_mod
from app.seed import sample_documents as samples
from tests.conftest import PASSWORD, add_member, login, signup

TRUSTEES = ["Adaeze Demo", "Ben Example", "Carys Sample", "Dev Placeholder", "Esther Test"]
CLEAR = {"willing_to_act": True}


def upload(actor, cid, name, data):
    r = actor.client.post(f"/api/churches/{cid}/documents", headers=actor.h, files=[("files", (name, data))])
    assert r.status_code == 200, r.text
    return r.json()["results"][0]["document_id"]


def verify_document(actor, doc_id):
    d = actor.get(f"/api/documents/{doc_id}").json()
    for f in d["extraction"]["fields"]:
        assert actor.patch(f"/api/extracted-fields/{f['id']}", json={"action": "confirm"}).status_code == 200
    assert actor.post(f"/api/documents/{doc_id}/mark-verified").status_code == 200
    return {f["key"]: f for f in d["extraction"]["fields"]}


def trustee_actor(admin, cid, trustee_id, name):
    r = admin.post(f"/api/churches/{cid}/trustees/{trustee_id}/invite")
    assert r.status_code == 201, r.text
    acc = admin.client.post("/api/auth/invitations/accept", json={"token": r.json()["dev_token"], "password": PASSWORD, "full_name": name})
    assert acc.status_code == 200, acc.text
    return login(admin.client, r.json()["email"])


def trustee_completes_tasks(t, name, dob="1970-05-01", eligibility=CLEAR):
    [task] = t.get("/api/me/trustee-tasks").json()
    tid = task["trustee"]["id"]
    assert task["tasks"]["confirm_details"] and task["tasks"]["eligibility_declaration"]
    r = t.post(f"/api/trustees/{tid}/confirm", json={"full_name": name, "date_of_birth": dob, "home_address": "1 Example Street, Demo Town, ZZ1 1ZZ",
                                                     "country_of_residence": "United Kingdom"})
    assert r.status_code == 200, r.text
    r = t.post(f"/api/trustees/{tid}/declarations", json={"kind": "eligibility", "answers": eligibility, "signed_name": name, "agree": True})
    assert r.status_code == 201, r.text
    r = t.post(f"/api/trustees/{tid}/declarations", json={"kind": "conflicts_of_interest", "answers": {}, "signed_name": name, "agree": True})
    assert r.status_code == 201, r.text
    return tid


@pytest.fixture
def baptist(client):
    """Stages 1 to 5: onboarding, documents, verification and five trustees."""
    a = signup(client, "Grace Baptist Church, Demo Town")
    cid = a.first_org()
    r = a.patch(f"/api/churches/{cid}/onboarding", json={
        "legal_name": "Grace Baptist Church, Demo Town", "address_line1": "1 Chapel Lane", "town": "Demo Town", "postcode": "ZZ1 1ZZ",
        "country": "england", "email": "office@grace.example.org", "is_independent": False, "denomination_name": "Baptist Union of Great Britain",
        "denomination_body_key": "baptist_union_gb", "affiliation_condition": "public_worship", "legal_structure": "unincorporated_association",
        "wholly_or_mainly_religion": True, "separate_charity": "yes", "already_registered": False, "estimated_annual_income": 64000,
        "financial_year_end_month": 12, "financial_year_end_day": 31, "number_of_trustees": 5})
    assert r.status_code == 200, r.text
    assert a.post(f"/api/churches/{cid}/assessments", json={}).status_code == 201
    docs = {}
    for name in ["constitution.docx", "accounts-2025.pdf", "safeguarding-policy.pdf", "trustee-minutes-2026-03-12.txt"]:
        docs[name] = upload(a, cid, name, samples.ALL[name]())
        verify_document(a, docs[name])
    acc = a.get(f"/api/documents/{docs['accounts-2025.pdf']}").json()["extraction"]["fields"]
    for f in acc:
        if f["key"] in ("total_income", "total_expenditure"):
            assert a.post(f"/api/extracted-fields/{f['id']}/apply").status_code == 200
    trustees = {}
    for i, n in enumerate(TRUSTEES):
        r = a.post(f"/api/churches/{cid}/trustees", json={"full_name": n, "email": f"t{i}.{uuid.uuid4().hex[:6]}@test.example.org",
                                                         "trustee_role": "Chair" if i == 0 else "Trustee"})
        trustees[n] = r.json()["id"]
    return a, cid, docs, trustees


def test_full_baptist_journey(baptist):
    a, cid, docs, trustees = baptist
    # Stage 6: registration assessment and missing information
    r = a.post(f"/api/churches/{cid}/applications")
    assert r.status_code == 201, r.text
    app = r.json()
    ans, src = app["answers"], app["sources"]
    assert ans["legal_name"] == "Grace Baptist Church, Demo Town"
    assert "advancement of the Christian faith" in ans["objects"]
    assert src["objects"]["type"] == "document" and src["objects"]["verified"]
    assert ans["latest_income"] == 64000 and src["latest_income"]["verified"] is True
    assert ans["governing_document_type"] == "Constitution"
    assert ans["safeguarding_lead"] == "Carys Sample"
    msgs = " ".join(c["message"] for c in app["checks"] if c["severity"] == "blocking")
    assert "has not confirmed their details" in msgs and "eligibility declaration" in msgs
    assert "List at least one activity" in msgs
    classes = {c["classification"] for c in app["checks"]}
    assert {"legal_requirement", "platform"} <= classes  # requirement types are kept distinct
    assert a.post(f"/api/applications/{app['id']}/request-approval").status_code == 409
    assert a.post(f"/api/churches/{cid}/applications").status_code == 409  # one open application at a time

    # Stage 5: trustees confirm their details and make declarations themselves
    actors = {}
    for n, tid in trustees.items():
        actors[n] = trustee_actor(a, cid, tid, n)
        trustee_completes_tasks(actors[n], n)

    # Stage 7: application preparation with evidence-bound drafting
    for act in [{"name": "Sunday worship", "frequency": "Weekly", "description": "Services of Christian worship and preaching",
                 "who_benefits": "anyone who wishes to attend", "open_to_public": True},
                {"name": "Parent and toddler group", "frequency": "Weekly", "who_benefits": "local families with young children", "open_to_public": True}]:
        assert a.post(f"/api/churches/{cid}/activities", json=act).status_code == 201
    app = a.patch(f"/api/applications/{app['id']}/answers", json={"answers": {
        "area_of_operation": "Demo Town and the surrounding villages", "has_bank_account": True, "bank_name": "Example Bank",
        "owns_or_occupies_property": True, "property_held_by": "Baptist Union Corporation as custodian trustee",
        "trustee_benefits": False, "works_with_vulnerable_people": True, "required_checks_done": True, "conflicts_policy": True}}).json()
    for key in ["purpose_description", "activities_description", "public_benefit"]:
        r = a.post(f"/api/applications/{app['id']}/drafts", json={"section_key": key})
        assert r.status_code == 201, r.text
        d = next(x for x in r.json()["drafts"] if x["section_key"] == key and x["status"] == "draft")
        assert d["sentences"] and all(s["evidence"] for s in d["sentences"])  # every sentence cites its evidence
        app = a.post(f"/api/narrative-drafts/{d['id']}/approve").json()
    assert "Parent and toddler group is open to the public for local families with young children." in app["answers"]["public_benefit"]
    assert "youth club" not in app["answers"]["activities_description"].lower()  # nothing invented
    assert app["blocking"] == 0, [c for c in app["checks"] if c["severity"] == "blocking"]

    # Stage 8: trustee approval (majority, bound to this exact revision)
    app = a.post(f"/api/applications/{app['id']}/request-approval").json()
    assert app["status"] == "awaiting_approval" and app["approvals"]["needed"] == 3
    a_only = a.post(f"/api/applications/{app['id']}/approvals", json={"decision": "approved", "signed_name": "Church Admin", "revision": app["revision"]})
    assert a_only.status_code == 403  # the administrator is not a trustee
    t0 = actors[TRUSTEES[0]]
    assert t0.get("/api/me/trustee-tasks").json()[0]["tasks"]["approve_application"] is True
    bad_name = t0.post(f"/api/applications/{app['id']}/approvals", json={"decision": "approved", "signed_name": "Someone Else", "revision": app["revision"]})
    assert bad_name.status_code == 422
    for n in TRUSTEES[:2]:
        r = actors[n].post(f"/api/applications/{app['id']}/approvals", json={"decision": "approved", "signed_name": n, "revision": app["revision"]})
        assert r.status_code == 201 and r.json()["status"] == "awaiting_approval"
    # A change after approvals started sends it back to draft and the earlier approvals no longer count
    app = a.patch(f"/api/applications/{app['id']}/answers", json={"answers": {"bank_name": "Other Bank"}}).json()
    assert app["status"] == "draft"
    stale = actors[TRUSTEES[2]].post(f"/api/applications/{app['id']}/approvals", json={"decision": "approved", "signed_name": TRUSTEES[2], "revision": app["revision"] - 1})
    assert stale.status_code == 409
    app = a.post(f"/api/applications/{app['id']}/request-approval").json()
    for n in TRUSTEES[:3]:
        app = actors[n].post(f"/api/applications/{app['id']}/approvals", json={"decision": "approved", "signed_name": n, "revision": app["revision"]}).json()
    assert app["status"] == "approved" and app["approvals"]["approved"] == 3

    # Application pack for manual submission
    pack = a.client.get(f"/api/applications/{app['id']}/pack", headers=a.h)
    assert pack.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(pack.content))
    names = z.namelist()
    assert {"01-application-summary.pdf", "02-outstanding-matters-and-checklist.pdf", "03-trustee-details-CONFIDENTIAL.pdf",
            "application-data.json"} <= set(names)
    assert any(n.startswith("documents/constitution-") for n in names) and any(n.startswith("documents/annual_accounts-") for n in names)

    # Stage 9: submission is recorded by the church, never performed by the platform
    assert a.post(f"/api/applications/{app['id']}/outcome", json={"outcome": "registered", "decision_date": "2026-12-20", "charity_number": "1234567"}).status_code == 409
    r = a.post(f"/api/applications/{app['id']}/submission", json={"submitted_on": "2026-12-01", "reference": "REG-0001", "confirm_submitted_by_church": True})
    assert r.status_code == 200 and r.json()["status"] == "submitted"
    dash = a.get(f"/api/churches/{cid}/dashboard").json()
    assert dash["registration_status"] == "application_submitted"

    # Stage 10: outcome needs the charity number AND the Commission's confirmation as evidence
    no_ev = a.post(f"/api/applications/{app['id']}/outcome", json={"outcome": "registered", "decision_date": "2026-12-20", "charity_number": "1234567"})
    assert no_ev.status_code == 422
    letter = upload(a, cid, "commission-decision.txt", b"Charity Commission\nYour charity has been entered in the register. Registered charity number 1234567.")
    r = a.post(f"/api/applications/{app['id']}/outcome", json={"outcome": "registered", "decision_date": "2026-12-20",
                                                              "charity_number": "1234567", "evidence_document_id": letter})
    assert r.status_code == 200 and r.json()["status"] == "registered"
    dash = a.get(f"/api/churches/{cid}/dashboard").json()
    assert dash["registration_status"] == "registered"
    assert next(i for i in dash["items"] if i["key"] == "application")["status"] == "done"
    # Stage 11: annual compliance switches on once registered
    assert "Annual return" in next(i for i in dash["items"] if i["key"] == "annual_compliance")["detail"]
    actions = [e["action"] for e in a.get(f"/api/orgs/{cid}/audit").json()]
    for act in ["application.started", "application.draft_approved", "application.approval_requested", "application.returned_to_draft",
                "application.approved_by_trustees", "application.pack_downloaded", "application.submission_recorded",
                "application.outcome.registered", "trustee.declaration.eligibility"]:
        assert act in actions, act


def test_declarations_only_by_the_trustee_and_flagged_when_disqualified(baptist):
    a, cid, _, trustees = baptist
    tid = trustees[TRUSTEES[1]]
    # The administrator cannot declare on a trustee's behalf
    r = a.post(f"/api/trustees/{tid}/declarations", json={"kind": "eligibility", "answers": CLEAR, "signed_name": TRUSTEES[1], "agree": True})
    assert r.status_code == 404
    t = trustee_actor(a, cid, tid, TRUSTEES[1])
    trustee_completes_tasks(t, TRUSTEES[1], eligibility={"willing_to_act": True, "bankruptcy": True, "details": "Discharged next year"})
    rows = {r["full_name"]: r for r in a.get(f"/api/churches/{cid}/declarations").json()}
    assert rows[TRUSTEES[1]]["eligibility"]["outcome"] == "needs_review"
    assert rows[TRUSTEES[1]]["eligibility"]["answers"]["bankruptcy"] is True  # visible to roles with private access only
    # Declarations are signed records: the app role cannot change them
    db = user_session(uuid.UUID(a.user_id))
    try:
        with pytest.raises(Exception):
            db.execute(text("UPDATE trustee_declarations SET outcome='clear'"))
            db.flush()
    finally:
        db.rollback()
        db.close()
    app = a.post(f"/api/churches/{cid}/applications").json()
    assert any("needs review" in c["message"] and c["classification"] == "legal_requirement" for c in app["checks"])
    # The audit trail records the outcome, never the answers
    ev = [e for e in a.get(f"/api/orgs/{cid}/audit").json() if e["action"] == "trustee.declaration.eligibility"]
    assert ev and "bankruptcy" not in str(ev[0])


def test_drafting_refuses_without_evidence_and_ai_cannot_invent(baptist, monkeypatch):
    a, cid, _, _ = baptist
    app = a.post(f"/api/churches/{cid}/applications").json()
    r = a.post(f"/api/applications/{app['id']}/drafts", json={"section_key": "public_benefit"})
    assert r.status_code == 409  # no activities recorded: nothing to base a statement on
    act = a.post(f"/api/churches/{cid}/activities", json={"name": "Food bank", "who_benefits": "people in financial hardship", "open_to_public": True}).json()
    assert a.post(f"/api/applications/{app['id']}/drafts", json={"section_key": "public_benefit", "method": "ai"}).status_code == 409  # AI off
    a.put(f"/api/churches/{cid}/ai-settings", json={"enabled": True})
    monkeypatch.setattr(get_settings(), "llm_provider", "fake")
    monkeypatch.setattr(ai_mod._fake, "canned_reword", {"sentences": [
        {"text": "The church runs a food bank that anyone in hardship can use.", "evidence_ids": [act["id"]]},
        {"text": "It also runs a large youth club.", "evidence_ids": ["made-up"]},
        {"text": "It is the biggest church in the county.", "evidence_ids": []}]})
    r = a.post(f"/api/applications/{app['id']}/drafts", json={"section_key": "public_benefit", "method": "ai"})
    assert r.status_code == 201
    d = next(x for x in r.json()["drafts"] if x["section_key"] == "public_benefit" and x["status"] == "draft")
    assert d["method"] == "ai" and d["text"] == "The church runs a food bank that anyone in hardship can use."
    log = a.get(f"/api/churches/{cid}/ai-settings").json()["log"]
    assert log[0]["purpose"] == "narrative_drafting:public_benefit" and log[0]["outcome"] == "ok"
    # A narrative cannot be typed straight into the answers: it must go through an approved draft
    assert a.patch(f"/api/applications/{app['id']}/answers", json={"answers": {"public_benefit": "Anything"}}).status_code == 422


def test_permissions_and_isolation(baptist, client):
    a, cid, _, _ = baptist
    app = a.post(f"/api/churches/{cid}/applications").json()
    other = signup(client, "Other Church")
    for call in [lambda: other.get(f"/api/churches/{cid}/applications/current"),
                 lambda: other.patch(f"/api/applications/{app['id']}/answers", json={"answers": {"bank_name": "x"}}),
                 lambda: other.client.get(f"/api/applications/{app['id']}/pack", headers=other.h),
                 lambda: other.get(f"/api/churches/{cid}/activities")]:
        assert call().status_code == 404
    treasurer = login(client, add_member(cid, "treasurer"))
    assert treasurer.get(f"/api/churches/{cid}/applications/current").status_code == 200
    assert treasurer.patch(f"/api/applications/{app['id']}/answers", json={"answers": {"bank_name": "x"}}).status_code == 403
    assert treasurer.post(f"/api/applications/{app['id']}/submission", json={"submitted_on": "2026-12-01", "reference": "X-1", "confirm_submitted_by_church": True}).status_code == 403
    denom_like = login(client, add_member(cid, "compliance_officer"))
    assert denom_like.client.get(f"/api/applications/{app['id']}/pack", headers=denom_like.h).status_code == 403  # no private trustee access
    db = user_session(uuid.UUID(other.user_id))
    try:
        for t in ["registration_applications", "trustee_declarations", "church_activities", "narrative_drafts", "application_approvals"]:
            assert db.execute(text(f"SELECT count(*) FROM {t} WHERE organisation_id = :o"), {"o": cid}).scalar() == 0, t
    finally:
        db.rollback()
        db.close()


def test_small_income_and_jurisdiction_block_application(client):
    a = signup(client, "Tiny Chapel")
    cid = a.first_org()
    a.patch(f"/api/churches/{cid}/onboarding", json={"country": "scotland", "legal_structure": "trust"})
    a.put(f"/api/churches/{cid}/financial-years", json={"year_end": "2025-12-31", "gross_income": 3000})
    app = a.post(f"/api/churches/{cid}/applications").json()
    msgs = " ".join(c["message"] for c in app["checks"] if c["severity"] == "blocking")
    assert "England and Wales only" in msgs and "£5,000 or less" in msgs


def test_registered_application_has_nothing_outstanding_for_already_registered(baptist):
    """Regression: after recording registration, the application must not flag 'already registered' as a problem."""
    from app.services import registration as reg
    from app.models import RegistrationApplication, ChurchProfile
    a, cid, _, _ = baptist
    app_id = a.post(f"/api/churches/{cid}/applications").json()["id"]
    from app.db import system_session
    with system_session() as db:
        ap = db.get(RegistrationApplication, uuid.UUID(app_id))
        db.get(ChurchProfile, ap.organisation_id).registration_status = "registered"
        ap.status = "registered"
        assert not any("already registered" in c.message for c in reg.completeness(db, ap).checks)
        ap.status = "draft"
        assert any("already registered" in c.message for c in reg.completeness(db, ap).checks)
        db.rollback()


def test_trustee_corrections_and_resignation(client):
    from tests.conftest import add_member, login
    a = signup(client)
    cid = a.first_org()
    t = a.post(f"/api/churches/{cid}/trustees", json={"full_name": "Grace Corrected", "email": "grace@church.example.org",
                                                      "appointment_date": "2020-01-01", "date_of_birth": "1970-05-05"}).json()
    from app.db import system_session
    from app.models import Trustee
    with system_session() as db:
        db.get(Trustee, uuid.UUID(t["id"])).details_confirmed_at = datetime.now(UTC)
    r = a.patch(f"/api/churches/{cid}/trustees/{t['id']}", json={"email": "grace.new@church.example.org"})
    assert r.status_code == 200 and r.json()["email"] == "grace.new@church.example.org"
    assert r.json()["details_confirmed_at"] is None  # Commission details changed: the trustee confirms again
    assert a.patch(f"/api/churches/{cid}/trustees/{t['id']}", json={"resignation_date": "2019-01-01"}).status_code == 422
    r = a.patch(f"/api/churches/{cid}/trustees/{t['id']}", json={"resignation_date": "2026-06-30"})
    assert r.json()["status"] == "resigned" and r.json()["resignation_date"] == "2026-06-30"
    assert "0 recorded" in next(i for i in a.get(f"/api/churches/{cid}/dashboard").json()["items"] if i["key"] == "trustees")["detail"]
    sec = login(client, add_member(cid, "church_secretary"))
    assert sec.patch(f"/api/churches/{cid}/trustees/{t['id']}", json={"trustee_role": "Treasurer"}).status_code == 200
    # A denomination administrator manages trustees but can't see or change private details.
    from tests.conftest import make_denomination
    did, demail = make_denomination("Trustee Edit Denomination")
    d = login(client, demail)
    child = d.post(f"/api/orgs/{did}/children", json={"type": "church", "name": "Child Church"}).json()["id"]
    ct = d.post(f"/api/churches/{child}/trustees", json={"full_name": "Child Trustee"}).json()
    assert d.patch(f"/api/churches/{child}/trustees/{ct['id']}", json={"date_of_birth": "1971-01-01"}).status_code == 403
    assert d.patch(f"/api/churches/{child}/trustees/{ct['id']}", json={"trustee_role": "Chair"}).status_code == 200
    other = signup(client)
    assert other.patch(f"/api/churches/{cid}/trustees/{t['id']}", json={"trustee_role": "X"}).status_code in (403, 404)
    assert other.patch(f"/api/churches/{other.first_org()}/trustees/{t['id']}", json={"trustee_role": "X"}).status_code == 404
