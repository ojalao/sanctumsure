"""Phase 5: annual compliance journey (spec section 13, stage 11 of section 24), reminders and governance."""
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.db import system_session
from app.engines.compliance import Duty, return_requirements
from app.models import ComplianceYear, Notification, OutboxMessage, ReminderLog
from app.seed import sample_documents as samples
from app.services import reminders
from tests.conftest import add_member, login, signup
from tests.test_registration import trustee_actor, upload, verify_document

NAMES = ["Adaeze Demo", "Ben Example"]


def onboard(a, cid, *, registered=True, income=64000, structure="unincorporated_association"):
    body = {"legal_name": "Grace Baptist Church, Demo Town", "address_line1": "1 Chapel Lane", "town": "Demo Town", "postcode": "ZZ1 1ZZ",
            "country": "england", "email": "office@grace.example.org", "is_independent": False,
            "denomination_name": "Baptist Union of Great Britain", "denomination_body_key": "baptist_union_gb",
            "affiliation_condition": "public_worship", "legal_structure": structure, "wholly_or_mainly_religion": True,
            "separate_charity": "yes", "already_registered": registered, "estimated_annual_income": income,
            "financial_year_end_month": 12, "financial_year_end_day": 31, "number_of_trustees": 2}
    if registered:
        body["charity_number"] = "1234567"
    r = a.patch(f"/api/churches/{cid}/onboarding", json=body)
    assert r.status_code == 200, r.text


def add_trustees(a, cid):
    actors = {}
    for i, n in enumerate(NAMES):
        r = a.post(f"/api/churches/{cid}/trustees", json={"full_name": n, "email": f"ct{i}.{uuid.uuid4().hex[:6]}@test.example.org"})
        assert r.status_code == 201, r.text
        t = trustee_actor(a, cid, r.json()["id"], n)
        [task] = t.get("/api/me/trustee-tasks").json()
        tid = task["trustee"]["id"]
        assert t.post(f"/api/trustees/{tid}/confirm", json={"full_name": n, "date_of_birth": "1970-05-01", "home_address": "1 Example Street, Demo Town, ZZ1 1ZZ", "country_of_residence": "United Kingdom"}).status_code == 200
        assert t.post(f"/api/trustees/{tid}/declarations", json={"kind": "conflicts_of_interest", "answers": {}, "signed_name": n,
                                                                 "agree": True}).status_code == 201
        actors[n] = t
    return actors


def step(view, key):
    return next(s for s in view["steps"] if s["key"] == key)


def do(a, yid, key, **body):
    r = a.post(f"/api/compliance-years/{yid}/steps/{key}", json=body)
    assert r.status_code == 200, (key, r.text)
    return r.json()


@pytest.fixture
def registered_church(client):
    a = signup(client, "Grace Baptist Church, Demo Town")
    cid = a.first_org()
    onboard(a, cid)
    actors = add_trustees(a, cid)
    acc = upload(a, cid, "accounts-2025.pdf", samples.ALL["accounts-2025.pdf"]())
    verify_document(a, acc)
    for f in a.get(f"/api/documents/{acc}").json()["extraction"]["fields"]:
        if f["key"] in ("total_income", "total_expenditure"):
            assert a.post(f"/api/extracted-fields/{f['id']}/apply").status_code == 200
    return a, cid, actors, acc


def test_annual_compliance_journey(registered_church):
    a, cid, actors, acc = registered_church
    lst = a.get(f"/api/churches/{cid}/compliance/years").json()
    assert lst["registered"] and lst["suggested_year_end"] == "2025-12-31"
    r = a.post(f"/api/churches/{cid}/compliance/years", json={"year_end": "2025-12-31"})
    assert r.status_code == 201, r.text
    v = r.json()
    yid = v["id"]
    assert a.post(f"/api/churches/{cid}/compliance/years", json={"year_end": "2025-12-31"}).status_code == 409
    # Deadline: 10 months after the year end, from the rules engine
    assert v["deadline"] == "2026-10-31"
    keys = {d["key"] for d in v["duties"]["duties"] if d["required"]}
    # Year ended before 30 Sep 2026: old thresholds, so £64k needs an independent examination
    assert v["duties"]["rule_set_version"] == 1
    assert {"annual_return", "submit_accounts_tar", "independent_examination", "examiner_report", "serious_incident_declaration"} <= keys
    assert v["duties"]["basis"] == "verified_accounts"
    assert step(v, "open")["status"] == "done" and len(v["steps"]) == 16

    # Trustee approval is blocked until steps 2-12 are complete
    assert a.post(f"/api/compliance-years/{yid}/request-approval").status_code == 409
    do(a, yid, "confirm_details")
    do(a, yid, "confirm_trustees")
    assert a.post(f"/api/compliance-years/{yid}/steps/governing_document", json={}).status_code == 422
    r = a.post(f"/api/compliance-years/{yid}/steps/governing_document", json={"changed": True, "note": "Clause 5 amended"})
    assert r.status_code == 422  # a change needs evidence
    do(a, yid, "governing_document", changed=False)

    # Accounts and examiner's report
    v = a.put(f"/api/compliance-years/{yid}/documents", json={"accounts_document_id": acc}).json()
    assert step(v, "upload_accounts")["status"] == "blocked"
    assert step(v, "extract_financials")["status"] == "done"
    assert step(v, "extract_financials")["data"]["gross_income"] == 64000
    r = a.post(f"/api/compliance-years/{yid}/steps/validate_figures", json={})
    assert r.status_code == 409 and any("examiner" in m for m in r.json()["detail"]["missing"])
    ex = upload(a, cid, "examiner-report-2025.txt", b"Independent examiner's report to the trustees of Grace Baptist Church for the year ended 31 December 2025.")
    v = a.put(f"/api/compliance-years/{yid}/documents", json={"examiner_report_document_id": ex}).json()
    assert step(v, "upload_accounts")["status"] == "done"
    do(a, yid, "validate_figures")

    # Trustees' annual report: drafted from records, never invented
    v = a.post(f"/api/compliance-years/{yid}/tar/draft").json()
    tar = step(v, "tar")["data"]
    assert tar["has_placeholders"]
    secs = {s["key"]: s for s in tar["sections"]}
    assert "Adaeze Demo" in secs["reference"]["text"] and "Registered charity number: 1234567" in secs["reference"]["text"]
    assert "£64,000" in secs["financial_review"]["text"]
    assert secs["achievements"]["placeholder"]
    assert a.post(f"/api/compliance-years/{yid}/tar/reviewed").status_code == 409
    edits = [{"key": s["key"], "text": s["text"].replace("[", "").replace("]", "") + " (checked by the trustees)"} for s in tar["sections"]]
    assert a.put(f"/api/compliance-years/{yid}/tar", json={"sections": edits}).status_code == 200
    v = a.post(f"/api/compliance-years/{yid}/tar/reviewed").json()
    assert step(v, "tar")["status"] == "done"
    docx = a.get(f"/api/compliance-years/{yid}/tar.docx")
    assert docx.status_code == 200 and docx.content[:2] == b"PK"

    rp = step(v, "annual_return")["data"]
    assert rp["kind"] == "annual_return" and rp["serious_incident_declaration"]
    assert "Independent examiner's or auditor's report" in rp["documents_to_upload"]
    do(a, yid, "annual_return", answers={"volunteers": 25})
    assert a.post(f"/api/compliance-years/{yid}/steps/safeguarding", json={}).status_code == 422
    do(a, yid, "safeguarding", reviewed_on="2026-03-12", note="Reviewed at the March trustee meeting")
    v = do(a, yid, "conflicts")

    # Serious incidents: an undecided matter blocks the step; the platform never decides
    inc = a.post(f"/api/churches/{cid}/serious-incidents", json={"became_aware_on": "2025-06-01", "category": "financial_loss",
                                                                  "summary": "Collection money found to be short after a service"})
    assert inc.status_code == 201 and "does not make that decision" in inc.json()["guidance"]
    r = a.post(f"/api/compliance-years/{yid}/steps/serious_incidents", json={"reviewed_on": "2026-03-12", "declaration_confirmed": True})
    assert r.status_code == 409
    assert a.patch(f"/api/serious-incidents/{inc.json()['id']}", json={"status": "decided_not_reportable"}).status_code == 422
    assert a.patch(f"/api/serious-incidents/{inc.json()['id']}", json={
        "status": "decided_not_reportable", "decision_reason": "Small counting error, corrected the same week; not a significant loss"}).status_code == 200
    r = a.post(f"/api/compliance-years/{yid}/steps/serious_incidents", json={"reviewed_on": "2026-03-12"})
    assert r.status_code == 422  # the annual return declaration must be confirmed
    v = do(a, yid, "serious_incidents", reviewed_on="2026-03-12", declaration_confirmed=True)
    assert v["ready_for_approval"]

    # Trustee approval, bound to this revision of the records
    v = a.post(f"/api/compliance-years/{yid}/request-approval").json()
    assert v["status"] == "awaiting_approval"
    assert a.put(f"/api/churches/{cid}/financial-years", json={"year_end": "2025-12-31", "gross_income": 1}).status_code == 409
    assert a.post(f"/api/compliance-years/{yid}/steps/conflicts", json={}).status_code == 409
    t0, t1 = actors[NAMES[0]], actors[NAMES[1]]
    inbox = t0.get("/api/me/notifications").json()  # trustees are notified in the app
    note = next(i for i in inbox["items"] if i["kind"] == "compliance_approval")
    assert inbox["unread"] >= 1 and t0.post(f"/api/me/notifications/{note['id']}/read").status_code == 200
    assert a.post(f"/api/me/notifications/{note['id']}/read").status_code == 404  # someone else's notification
    rev = v["revision"]
    assert t0.post(f"/api/compliance-years/{yid}/approvals", json={"decision": "approved", "signed_name": "Someone Else", "revision": rev}).status_code == 422
    r = t0.post(f"/api/compliance-years/{yid}/approvals", json={"decision": "approved", "signed_name": NAMES[0], "revision": rev})
    assert r.status_code == 201 and r.json()["status"] == "awaiting_approval"  # majority of 2 is 2
    assert a.post(f"/api/compliance-years/{yid}/approvals", json={"decision": "approved", "signed_name": "x y", "revision": rev}).status_code == 403
    r = t1.post(f"/api/compliance-years/{yid}/approvals", json={"decision": "approved", "signed_name": NAMES[1], "revision": rev})
    assert r.json()["status"] == "approved"
    assert step(r.json(), "trustee_approval")["status"] == "done"

    # Filing is recorded, never performed, and must be after approval
    assert a.post(f"/api/compliance-years/{yid}/archive").status_code == 409
    bad = a.post(f"/api/compliance-years/{yid}/submission", json={"submitted_on": "2026-10-15", "reference": "AR-123456", "confirm_filed_by_church": False})
    assert bad.status_code == 422
    v = a.post(f"/api/compliance-years/{yid}/submission", json={"submitted_on": "2026-10-15", "reference": "AR-123456",
                                                                 "confirm_filed_by_church": True}).json()
    assert v["status"] == "submitted" and step(v, "record_submission")["status"] == "done"
    r = a.post(f"/api/compliance-years/{yid}/archive")
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["status"] == "archived" and v["progress"] == 100
    assert all(s["status"] in ("done", "not_required") for s in v["steps"])
    # Step 16: next year opened automatically, under the new thresholds
    nxt = a.get(f"/api/compliance-years/{v['next_year_id']}").json()
    assert nxt["year_end"] == "2026-12-31" and nxt["deadline"] == "2027-10-31"
    assert nxt["duties"]["rule_set_version"] == 2
    assert a.post(f"/api/compliance-years/{yid}/steps/conflicts", json={}).status_code == 409
    s = a.get(f"/api/compliance-years/{yid}/summary.docx")
    assert s.status_code == 200 and s.content[:2] == b"PK"
    dash = a.get(f"/api/churches/{cid}/dashboard").json()
    item = next(i for i in dash["items"] if i["key"] == "annual_compliance")
    assert "2026" in item["detail"]


def test_withdraw_and_changed_records_invalidate_approval(registered_church):
    a, cid, actors, acc = registered_church
    yid = a.post(f"/api/churches/{cid}/compliance/years", json={"year_end": "2025-12-31"}).json()["id"]
    ex = upload(a, cid, "examiner.txt", b"Independent examiner's report for the year ended 31 December 2025.")
    a.put(f"/api/compliance-years/{yid}/documents", json={"accounts_document_id": acc, "examiner_report_document_id": ex})
    for k in ("confirm_details", "confirm_trustees", "validate_figures", "annual_return", "conflicts"):
        do(a, yid, k)
    do(a, yid, "governing_document", changed=False)
    do(a, yid, "safeguarding", reviewed_on="2026-03-12")
    do(a, yid, "serious_incidents", reviewed_on="2026-03-12", declaration_confirmed=True)
    tar = upload(a, cid, "trustees-report.txt", b"Trustees' annual report for the year ended 31 December 2025.")
    a.put(f"/api/compliance-years/{yid}/documents", json={"tar_document_id": tar})
    v = a.post(f"/api/compliance-years/{yid}/request-approval").json()
    rev = v["revision"]
    t0 = actors[NAMES[0]]
    assert t0.post(f"/api/compliance-years/{yid}/approvals", json={"decision": "changes_requested", "signed_name": NAMES[0], "revision": rev}).status_code == 422
    v = a.post(f"/api/compliance-years/{yid}/withdraw-approval").json()
    assert v["status"] == "open" and v["revision"] == rev + 1
    a.post(f"/api/compliance-years/{yid}/request-approval")
    # The old revision can no longer be approved
    r = t0.post(f"/api/compliance-years/{yid}/approvals", json={"decision": "approved", "signed_name": NAMES[0], "revision": rev})
    assert r.status_code == 409


def test_excepted_church_has_no_filing_steps(client):
    a = signup(client, "Hope Chapel")
    cid = a.first_org()
    onboard(a, cid, registered=False, income=30000)
    assert a.put(f"/api/churches/{cid}/financial-years", json={"year_end": "2026-12-31", "gross_income": 30000, "total_expenditure": 28000}).status_code == 200
    v = a.post(f"/api/churches/{cid}/compliance/years", json={"year_end": "2026-12-31"}).json()
    assert v["deadline"] is None and not v["registered"]
    assert step(v, "annual_return")["status"] == "not_required"
    assert step(v, "record_submission")["status"] == "not_required"
    assert step(v, "extract_financials")["status"] == "ready"  # hand-typed figures need a note
    assert a.post(f"/api/compliance-years/{v['id']}/steps/extract_financials", json={}).status_code == 422
    assert any(c["key"] == "excepted_tar" for c in step(v, "tar")["checks"])


def test_compliance_year_tenant_isolation(registered_church, client):
    a, cid, _, _ = registered_church
    yid = a.post(f"/api/churches/{cid}/compliance/years", json={"year_end": "2025-12-31"}).json()["id"]
    other = signup(client, "Another Church")
    assert other.get(f"/api/compliance-years/{yid}").status_code in (403, 404)
    assert other.post(f"/api/compliance-years/{yid}/steps/confirm_details", json={}).status_code in (403, 404)
    assert other.get(f"/api/churches/{cid}/governance").status_code in (403, 404)
    # A read-only user in the same church can see the year but not change it, and cannot see the incident log
    ro = login(client, add_member(cid, "read_only"))
    assert ro.get(f"/api/churches/{cid}/governance").json()["incidents"] is None
    assert ro.post(f"/api/compliance-years/{yid}/steps/confirm_details", json={}).status_code == 403


def test_reminders_once_latest_milestone_and_recipients(registered_church):
    a, cid, _, _ = registered_church
    v = a.post(f"/api/churches/{cid}/compliance/years", json={"year_end": "2025-12-31"}).json()
    deadline = date.fromisoformat(v["deadline"])
    oid = uuid.UUID(cid)

    def run(on):
        with system_session() as db:
            return reminders.run(db, today=on)

    def logged():
        with system_session() as db:
            return [r.offset_days for r in db.execute(select(ReminderLog).where(ReminderLog.organisation_id == oid)).scalars()]

    assert run(deadline - timedelta(days=120)) == 0
    assert run(deadline - timedelta(days=30)) >= 1
    assert 30 in logged() and 90 not in logged()  # only the latest milestone, no backlog burst
    assert run(deadline - timedelta(days=30)) == 0  # never twice
    run(deadline)
    run(deadline + timedelta(days=8))
    assert {30, 0, -7} <= set(logged())
    with system_session() as db:
        notes = db.execute(select(Notification).where(Notification.organisation_id == oid, Notification.kind == "reminder.compliance_year")).scalars().all()
        assert any(n.title.startswith("Overdue") for n in notes) and any(n.title.startswith("Due today") for n in notes)
        assert db.execute(select(OutboxMessage).where(OutboxMessage.organisation_id == oid,
                                                      OutboxMessage.template_key == "reminder_compliance_year")).first()
    # Custom recipients: only the chosen person
    tre = add_member(cid, "treasurer")
    people = a.get(f"/api/churches/{cid}/compliance/settings").json()["people"]
    tre_id = next(p["user_id"] for p in people if p["role"] == "treasurer")
    assert a.put(f"/api/churches/{cid}/compliance/settings", json={"recipient_user_ids": [str(uuid.uuid4())]}).status_code == 422
    assert a.put(f"/api/churches/{cid}/compliance/settings", json={"recipient_user_ids": [tre_id], "email_reminders": False}).status_code == 200
    with system_session() as db:
        assert [u.email for u in reminders.recipients(db, oid, finance=True)] == [tre]
    # Submitted years stop reminding
    with system_session() as db:
        db.get(ComplianceYear, uuid.UUID(v["id"])).status = "submitted"
    assert run(deadline + timedelta(days=60)) == 0


def test_governance_policies_templates_and_safeguarding(client):
    a = signup(client, "St Example's")
    cid = a.first_org()
    g = a.get(f"/api/churches/{cid}/governance").json()
    types = {t["key"]: t for t in g["policy_types"]}
    assert types["safeguarding"]["classification"] == "commission_guidance"
    assert types["financial_controls"]["classification"] == "good_practice"
    t = a.get(f"/api/churches/{cid}/policy-templates/safeguarding.docx")
    assert t.status_code == 200 and t.content[:2] == b"PK"
    import io
    from docx import Document
    text = "\n".join(p.text for p in Document(io.BytesIO(t.content)).paragraphs)
    assert "EXAMPLE TEMPLATE" in text and "St Example's" in text

    p = a.post(f"/api/churches/{cid}/policies", json={"policy_type": "safeguarding", "from_template": True}).json()
    assert p["status"] == "draft"
    assert a.post(f"/api/policies/{p['id']}/adopt", json={"adopted_on": "2026-01-10"}).status_code == 422  # needs the final document
    doc = upload(a, cid, "safeguarding-policy.pdf", samples.ALL["safeguarding-policy.pdf"]())
    p = a.post(f"/api/policies/{p['id']}/adopt", json={"adopted_on": "2026-01-10", "document_id": doc}).json()
    assert p["status"] == "adopted" and p["review_due"] == "2027-01-10"  # Commission guidance: at least yearly
    p = a.post(f"/api/policies/{p['id']}/reviews", json={"reviewed_on": "2026-12-01", "outcome": "no_change"}).json()
    assert p["review_due"] == "2027-12-01" and len(p["reviews"]) == 1
    assert a.post(f"/api/policies/{p['id']}/reviews", json={"reviewed_on": "2026-12-01", "outcome": "updated"}).status_code == 422

    # Safeguarding oversight holds no case details
    r = a.post(f"/api/churches/{cid}/safeguarding/actions", json={"text": "Call parent on 07700 900123 about the incident"})
    assert r.status_code == 422
    r = a.post(f"/api/churches/{cid}/safeguarding/actions", json={"text": "Book refresher training for youth team", "due": "2027-02-01"})
    assert r.status_code == 201
    aid = r.json()["actions"][0]["id"]
    assert a.post(f"/api/churches/{cid}/safeguarding/actions/{aid}/done").json()["actions"][0]["done_on"]
    assert a.put(f"/api/churches/{cid}/safeguarding", json={"lead_name": "Safeguarding Lead", "last_training_on": "2026-05-01"}).status_code == 200
    assert a.put(f"/api/churches/{cid}/safeguarding", json={"last_training_on": "2099-01-01"}).status_code == 422

    r = a.post(f"/api/churches/{cid}/risks", json={"title": "Roof repairs exceed reserves", "category": "property", "likelihood": 4, "impact": 4})
    assert r.status_code == 201 and r.json()["level"] == "high"
    r = a.post(f"/api/churches/{cid}/insurance", json={"cover_type": "Buildings", "starts_on": "2026-04-01", "expires_on": "2027-03-31"})
    assert r.status_code == 201 and r.json()["state"] == "current"
    assert a.post(f"/api/churches/{cid}/serious-incidents", json={"became_aware_on": "2026-06-01", "category": "made_up",
                                                                   "summary": "Something"}).status_code == 422


def test_return_requirements_engine():
    rules = {"serious_incident_declaration_income_over": 25000, "examiner_report_with_accounts": True}
    ie = [Duty("independent_examination", "", True, ""), Duty("submit_accounts_tar", "", True, "")]
    out = {d.key for d in return_requirements(registered=True, gross_income=Decimal(30000), duties=ie, return_rules=rules)}
    assert out == {"serious_incident_declaration", "examiner_report"}
    assert return_requirements(registered=True, gross_income=Decimal(25000), duties=[], return_rules=rules) == []
    assert return_requirements(registered=False, gross_income=Decimal(90000), duties=ie, return_rules=rules) == []
