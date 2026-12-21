"""Phase 6: regulatory assistant, knowledge base, source monitoring, updates and church review flags."""
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

from tests.conftest import login, make_platform_user, signup, unique_email


@pytest.fixture
def reg_admins(client):
    e1, e2 = unique_email("reg1"), unique_email("reg2")
    make_platform_user(e1, "regulatory_admin")
    make_platform_user(e2, "regulatory_admin")
    return login(client, e1), login(client, e2)


def _source_id(actor, key):
    return next(s["id"] for s in actor.get("/api/regulatory/sources").json() if s["key"] == key)


def _page(body, updated="2026-09-16T08:00:03+01:00", note=None, at=None):
    history = [{"public_timestamp": "2013-05-22T23:00:00Z", "note": "First published."}]
    if note:
        history.insert(0, {"public_timestamp": at or "2027-01-10T09:00:00Z", "note": note})
    return {"title": "How to register your charity (CC21b)", "description": "Guidance", "public_updated_at": updated,
            "details": {"body": f'<div class="govspeak"><p>{body}</p><ul><li>Point one</li></ul></div>',
                        "change_history": history}}


def test_parse_content_item_reads_body_parts_and_latest_note():
    from app.services.regulatory import content_api_url, parse_content_item
    assert content_api_url("https://www.gov.uk/guidance/prepare-a-charity-annual-return") == \
        "https://www.gov.uk/api/content/guidance/prepare-a-charity-annual-return"
    assert content_api_url("https://www.legislation.gov.uk/ukpga/2011/25/section/30") is None
    item = _page("You must register if income is over &pound;5,000.", note="Updated thresholds.")
    item["details"]["parts"] = [{"title": "Trustees", "body": "<p>Each trustee confirms.</p>"}]
    got = parse_content_item(item)
    assert "over £5,000" in got["text"] and "Point one" in got["text"] and "Each trustee confirms." in got["text"]
    assert got["change_note"] == "Updated thresholds."
    assert got["publisher_updated_at"].year == 2026


def test_assistant_without_ai_shows_cited_official_entries(client):
    a = signup(client, "Assistant Church")
    r = a.post("/api/assistant/ask", json={"question": "When is the annual return due and who has to file one?"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["mode"] == "excerpts" and d["coverage"] == "partial"
    assert d["paragraphs"] and all(p["source_ids"] for p in d["paragraphs"])
    cited = [s for s in d["sources"] if s["cited"]]
    assert any("10 months" in s["excerpt"] for s in cited)
    assert all(s["url"].startswith("https://www.") or s["url"].startswith("https://ico.org.uk") for s in d["sources"])
    assert "not legal advice" in d["disclaimer"]
    assert any("switched off" in n for n in d["notes"])


def test_assistant_says_when_it_cannot_answer(client):
    a = signup(client, "Bread Church")
    d = a.post("/api/assistant/ask", json={"question": "How long should sourdough prove overnight?"}).json()
    assert d["coverage"] == "not_covered" and d["paragraphs"] == []
    assert "does not cover this question" in d["warnings"][0]


def test_ai_answer_keeps_only_paragraphs_backed_by_supplied_sources(client, monkeypatch):
    from app.documents import ai
    from app.services import assistant
    fake = ai.FakeProvider()
    fake.canned_answer = {
        "coverage": "supported",
        "paragraphs": [
            {"text": "The annual return is due within 10 months of the year end.", "source_ids": ["K1", "K99"]},
            {"text": "You will also need to send a bank statement.", "source_ids": []},
            {"text": "Invented point.", "source_ids": ["Z7"]},
        ],
        "conflicts": [],
    }
    monkeypatch.setattr(assistant.ai, "provider", lambda: fake)
    a = signup(client, "AI Church")
    cid = a.first_org()
    d = a.post("/api/assistant/ask", json={"question": "When is our annual return due? Email me at jo.bloggs@example.org",
                                           "organisation_id": cid}).json()
    assert d["mode"] == "ai"
    assert [p["text"] for p in d["paragraphs"]] == ["The annual return is due within 10 months of the year end."]
    assert d["paragraphs"][0]["source_ids"] == ["K1"]
    assert d["coverage"] == "partial"  # downgraded because unsupported content was removed
    assert any("removed" in n for n in d["notes"])
    # Personal details are removed before the question leaves the platform, and only our sources are sent.
    assert "jo.bloggs@example.org" not in fake.last_answer_prompt and "[EMAIL]" in fake.last_answer_prompt
    assert '<source id="K1"' in fake.last_answer_prompt
    # The log holds counts and ids, never the question.
    from app.db import system_session
    from app.models import AssistantQuery
    with system_session() as db:
        q = db.scalars(select(AssistantQuery).where(AssistantQuery.organisation_id == uuid.UUID(cid))).one()
        assert q.mode == "ai" and q.dropped_citations == 3 and q.redactions == {"email": 1}
        assert q.question_chars > 10 and len(q.cited_chunk_ids) == 1
        cols = {c["column_name"] for c in db.execute(text(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'assistant_queries'")).mappings()}
        assert not {"question", "answer", "text"} & cols


def test_assistant_log_is_private_to_the_asker(client):
    a, b = signup(client, "Log A"), signup(client, "Log B")
    a.post("/api/assistant/ask", json={"question": "What are the duties of charity trustees?"})
    from app.db import user_session
    from app.models import AssistantQuery
    db = user_session(uuid.UUID(b.user_id))
    try:
        assert db.scalars(select(AssistantQuery).where(AssistantQuery.user_id == uuid.UUID(a.user_id))).all() == []
    finally:
        db.close()
    assert b.get("/api/assistant/usage").status_code == 403


def test_only_regulatory_admins_change_the_knowledge_base(client, reg_admins):
    r1, _ = reg_admins
    church = signup(client, "KB Church")
    sid = _source_id(church, "annual_return_guidance")
    src = church.get(f"/api/regulatory/sources/{sid}").json()
    entry = next(e for e in src["entries"] if e["key"] == "ar_deadline")
    new = {"heading": "Annual return deadline", "body": "A registered charity must send its annual return within 10 "
           "months of its financial year end.", "classification": "commission_guidance"}
    assert church.post(f"/api/regulatory/entries/{entry['id']}/revise", json=new).status_code == 403
    assert r1.post(f"/api/regulatory/entries/{entry['id']}/revise",
                   json={**new, "anchor_url": "https://example.com/elsewhere"}).status_code == 422
    r = r1.post(f"/api/regulatory/entries/{entry['id']}/revise", json=new)
    assert r.status_code == 201 and r.json()["version"] == 2
    src = church.get(f"/api/regulatory/sources/{sid}").json()
    assert [e["version"] for e in src["entries"] if e["key"] == "ar_deadline"] == [2]
    assert [e["version"] for e in src["history"] if e["key"] == "ar_deadline"] == [1]
    # The database refuses a direct write from a church user too.
    from app.db import user_session
    from app.models import KnowledgeChunk
    db = user_session(uuid.UUID(church.user_id))
    try:
        db.add(KnowledgeChunk(source_id=uuid.UUID(sid), key="sneaky", version=1, heading="x" * 6, body="y" * 30,
                              classification="good_practice", verified_on=datetime.now(UTC).date()))
        with pytest.raises(Exception, match="row-level security"):
            db.flush()
    finally:
        db.rollback()
        db.close()


def test_monitor_change_review_rule_proposal_and_church_flags(client, reg_admins):
    r1, r2 = reg_admins
    a, b = signup(client, "Flag Church A"), signup(client, "Flag Church B")
    cid_a, cid_b = a.first_org(), b.first_org()
    from app.db import system_session
    from app.models import RegulatorySource
    from app.services import regulatory
    with system_session() as db:
        src = db.scalars(select(RegulatorySource).where(RegulatorySource.key == "cc21b_register")).one()
        sid = src.id
    pages = {"v": _page("You must register if income is over £5,000.")}
    fetch = lambda url: regulatory.parse_content_item(pages["v"])  # noqa: E731
    now = datetime.now(UTC)
    with system_session() as db:
        assert regulatory.run_monitor(db, fetch, now, only=[sid]) == {"baseline": 1}
    with system_session() as db:
        assert regulatory.run_monitor(db, fetch, now + timedelta(days=1), only=[sid]) == {"unchanged": 1}
    pages["v"] = _page("You must register if income is over £5,000. New: trustees must give previous names.",
                       updated="2027-01-10T09:00:00+00:00", note="Added a section on previous names.")
    with system_session() as db:
        assert regulatory.run_monitor(db, fetch, now + timedelta(days=2), only=[sid]) == {"changed": 1}

    # Church users can't see the update queue; regulatory admins can, and were notified.
    assert a.get("/api/regulatory/updates").status_code == 403
    ups = [u for u in r1.get("/api/regulatory/updates", params={"status": "new"}).json() if u["source"]["key"] == "cc21b_register"]
    assert len(ups) == 1
    u = ups[0]
    assert u["publisher_note"] == "Added a section on previous names." and u["publication_date"] == "2027-01-10"
    assert "+You must register" in u["diff_excerpt"] or "previous names" in u["diff_excerpt"]
    assert u["affected_church_count"] >= 2 and "registration" in u["affected_workflows"]
    assert any(n["kind"] == "regulatory_update" for n in r1.get("/api/me/notifications").json()["items"])

    # Until someone reviews it, answers that use this source say it may be out of date.
    d = a.post("/api/assistant/ask", json={"question": "Who needs to register with the Charity Commission?"}).json()
    assert any("has changed since SanctumSure last reviewed it" in w for w in d["warnings"])
    assert r1.post(f"/api/regulatory/sources/{sid}/reviewed").status_code == 409

    # Reviewing needs an explanation; telling churches needs a review.
    assert r1.post(f"/api/regulatory/updates/{u['id']}/notify-churches").status_code == 409
    assert r1.patch(f"/api/regulatory/updates/{u['id']}", json={"status": "reviewed"}).status_code == 422
    assert a.patch(f"/api/regulatory/updates/{u['id']}", json={"explanation": "x" * 30}).status_code == 403
    ok = r1.patch(f"/api/regulatory/updates/{u['id']}", json={
        "explanation": "The Commission now asks for trustees' previous names when you register.",
        "effective_date": "2027-02-01", "affected_workflows": ["registration", "trustees"], "status": "reviewed"})
    assert ok.status_code == 200 and ok.json()["status"] == "reviewed"

    # A rule change prompted by the update still needs a second administrator.
    prop = {"key": "test.previous_names", "title": "Previous names", "effective_from": "2027-02-01",
            "change_summary": "Ask for trustees' previous names.", "source_update_id": u["id"],
            "rules": [{"key": "collect_previous_names", "value": True, "description": "Collect previous names",
                       "classification": "commission_guidance", "citation_title": "CC21b",
                       "citation_url": "https://www.gov.uk/guidance/how-to-register-your-charity-cc21b"}]}
    p = r1.post("/api/rules/proposals", json=prop).json()
    assert p["status"] == "pending_approval" and p["source_update_id"] == u["id"]
    linked = next(x for x in r1.get("/api/regulatory/updates").json() if x["id"] == u["id"])
    assert linked["rule_proposals"] == [{"id": p["id"], "key": "test.previous_names", "version": 1, "status": "pending_approval"}]
    assert r1.post(f"/api/rules/{p['id']}/approve").status_code == 403
    assert r2.post(f"/api/rules/{p['id']}/approve").json()["status"] == "active"

    # Tell churches: each affected church gets one flag, and only sees its own.
    n = r1.post(f"/api/regulatory/updates/{u['id']}/notify-churches")
    assert n.status_code == 200 and n.json()["flagged"] >= 2
    assert r1.post(f"/api/regulatory/updates/{u['id']}/notify-churches").status_code == 409
    assert r1.patch(f"/api/regulatory/updates/{u['id']}", json={"explanation": "changed later" * 3}).status_code == 409
    fa = a.get(f"/api/churches/{cid_a}/regulatory-flags").json()
    fb = b.get(f"/api/churches/{cid_b}/regulatory-flags").json()
    assert len(fa) == 1 and len(fb) == 1 and fa[0]["id"] != fb[0]["id"]
    assert fa[0]["workflow_labels"] == ["Registration application", "Trustees"]
    assert a.get(f"/api/churches/{cid_b}/regulatory-flags").status_code in (403, 404)
    assert a.post(f"/api/churches/{cid_b}/regulatory-flags/{fb[0]['id']}/reviewed", json={"note": "Checked it"}).status_code in (403, 404)
    assert a.post(f"/api/churches/{cid_a}/regulatory-flags/{fb[0]['id']}/reviewed", json={"note": "Checked it"}).status_code == 404
    done = a.post(f"/api/churches/{cid_a}/regulatory-flags/{fa[0]['id']}/reviewed",
                  json={"note": "Added previous names for two trustees."})
    assert done.status_code == 200 and done.json()["status"] == "reviewed"
    assert any(x["kind"] == "regulatory_update" for x in a.get("/api/me/notifications").json()["items"])

    # Once the change is dealt with, the source can be marked reviewed and the warning goes.
    assert r1.post(f"/api/regulatory/sources/{sid}/reviewed").status_code == 200
    d = a.post("/api/assistant/ask", json={"question": "Who needs to register with the Charity Commission?"}).json()
    assert not any("has changed since" in w for w in d["warnings"])


def test_monitor_records_errors_without_guessing(client):
    from app.db import system_session
    from app.models import RegulatorySource, RegulatoryUpdate
    from app.services import regulatory

    def broken(url):
        raise ConnectionError("proxy refused www.gov.uk")
    with system_session() as db:
        sid = db.scalars(select(RegulatorySource.id).where(RegulatorySource.key == "pb1_public_benefit")).one()
        before = db.scalar(select(text("count(*)")).select_from(RegulatoryUpdate))
        assert regulatory.run_monitor(db, broken, only=[sid]) == {"error": 1}
    with system_session() as db:
        s = db.get(RegulatorySource, sid)
        assert s.last_check_status == "error" and "proxy refused" in s.last_check_error
        assert db.scalar(select(text("count(*)")).select_from(RegulatoryUpdate)) == before


def test_manual_sources_cannot_be_auto_checked_and_people_can_record_updates(client, reg_admins):
    r1, _ = reg_admins
    sid = _source_id(r1, "exception_regs_2021")
    assert r1.post(f"/api/regulatory/sources/{sid}/check").status_code == 422
    r = r1.post("/api/regulatory/updates", json={"source_id": sid, "publication_date": "2027-03-01",
                                                 "explanation": "Test: a person recorded a change to the regulations.",
                                                 "affected_workflows": ["eligibility", "nonsense"]})
    assert r.status_code == 422
    r = r1.post("/api/regulatory/updates", json={"source_id": sid, "publication_date": "2027-03-01",
                                                 "explanation": "Test: a person recorded a change to the regulations."})
    assert r.status_code == 201 and r.json()["detected_by"] == "person"
    assert r1.patch(f"/api/regulatory/updates/{r.json()['id']}", json={"status": "dismissed"}).json()["status"] == "dismissed"
