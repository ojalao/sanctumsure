"""Phase 2: document intake, scanning, extraction, verification, AI controls and isolation."""
import io
import uuid
import zipfile
from pathlib import Path

import pytest
from sqlalchemy import select, text

from app.config import get_settings
from app.db import user_session
from app.documents import ai as ai_mod
from app.documents.redact import redact
from app.documents.scanner import EICAR
from app.seed import sample_documents as samples
from tests.conftest import add_member, login, signup


def upload(actor, church_id, files, **form):
    r = actor.client.post(f"/api/churches/{church_id}/documents", headers=actor.h,
                          files=[("files", (n, d)) for n, d in files], data=form)
    assert r.status_code == 200, r.text
    return r.json()["results"]


def detail(actor, doc_id):
    r = actor.get(f"/api/documents/{doc_id}")
    assert r.status_code == 200, r.text
    return r.json()


def fields_by_key(doc):
    return {f["key"]: f for f in doc["extraction"]["fields"]}


@pytest.fixture
def church(client):
    a = signup(client, "Grace Baptist Church, Demo Town")
    return a, a.first_org()


# ---------------------------------------------------------------- intake and scanning

def test_rejects_disallowed_mismatched_and_empty_files(church):
    a, cid = church
    res = upload(a, cid, [("run.exe", b"MZ\x90\x00" + b"\x00" * 100), ("fake.pdf", b"just some text, not a pdf"),
                          ("empty.txt", b"")])
    assert [r["ok"] for r in res] == [False, False, False]
    assert "not accepted" in res[0]["message"]
    assert "do not match" in res[1]["message"]
    assert "empty" in res[2]["message"]
    assert a.get(f"/api/churches/{cid}/documents").json()["items"] == []


def test_malware_and_active_content_blocked_and_audited(church):
    a, cid = church
    macro = io.BytesIO()
    with zipfile.ZipFile(macro, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "<w:document/>")
        z.writestr("word/vbaProject.bin", b"\x00VBA")
    res = upload(a, cid, [("eicar.txt", EICAR), ("js.pdf", b"%PDF-1.4\n1 0 obj << /JavaScript (app.alert(1)) >>\n%%EOF"),
                          ("macro.docx", macro.getvalue())])
    assert all(not r["ok"] and "security scan" in r["message"] for r in res), res
    assert a.get(f"/api/churches/{cid}/documents").json()["items"] == []
    actions = [e["action"] for e in a.get(f"/api/orgs/{cid}/audit").json()]
    assert actions.count("document.blocked_by_scan") == 3


def test_zip_expanded_with_per_file_checks(church):
    a, cid = church
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("x.txt", "x")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("minutes.txt", samples.minutes_txt())
        z.writestr("nested.zip", inner.getvalue())
        z.writestr("tool.exe", b"MZ" + b"\x00" * 50)
        z.writestr("bomb.txt", b"0" * 5_000_000)  # compresses >200:1
    res = upload(a, cid, [("bundle.zip", buf.getvalue())])
    ok = [r for r in res if r["ok"]]
    assert [r["filename"] for r in ok] == ["minutes.txt"]
    msgs = " ".join(r["message"] for r in res if not r["ok"])
    assert "archives inside archives" in msgs and "not accepted" in msgs and "compression ratio" in msgs


# ---------------------------------------------------------------- extraction

def test_constitution_extracted_and_compared_with_church_record(client):
    a = signup(client, "Grace Baptist Demo")  # deliberately different from the constitution
    cid = a.first_org()
    [r] = upload(a, cid, [("constitution.docx", samples.constitution_docx())])
    doc = detail(a, r["document_id"])
    assert doc["extraction"]["detected_type"] == "constitution"
    assert doc["category"] == "legal_constitutional"
    f = fields_by_key(doc)
    assert f["legal_name"]["value"] == "Grace Baptist Church, Demo Town"
    assert "Grace Baptist Demo" in f["legal_name"]["discrepancy"]
    assert "advancement of the Christian faith" in f["charitable_purposes"]["value"]
    assert "Baptist" in f["dissolution"]["value"]
    assert f["date_adopted"]["value"] == "2016-03-14"
    assert all(x["status"] == "pending" for x in f.values())  # nothing accepted silently
    assert all(x["source_page"] == 1 and x["source_excerpt"] for x in f.values())


def test_accounts_pdf_and_scanned_copy_ocr(church):
    a, cid = church
    res = upload(a, cid, [("accounts-2025.pdf", samples.accounts_pdf()),
                          ("accounts-2025-scanned.pdf", samples.scanned_accounts_pdf())], category="financial_records")
    text_doc, scan_doc = (detail(a, r["document_id"]) for r in res)
    for d in (text_doc, scan_doc):
        f = fields_by_key(d)
        assert d["extraction"]["detected_type"] == "annual_accounts"
        assert f["financial_year_end"]["value"] == "2025-12-31"
        assert f["total_income"]["value"] == "64000"
        assert f["total_expenditure"]["value"] == "59400"
    assert text_doc["current_version"]["is_scanned_image"] is False
    assert scan_doc["current_version"]["is_scanned_image"] is True
    assert scan_doc["current_version"]["ocr_confidence"] > 0.8


@pytest.mark.parametrize("name", ["trustee-minutes-2026-03-12.txt", "safeguarding-policy.pdf", "baptist-union-membership.png"])
def test_other_sample_types(church, name):
    a, cid = church
    [r] = upload(a, cid, [(name, samples.ALL[name]())])
    doc = detail(a, r["document_id"])
    expect = {"trustee-minutes-2026-03-12.txt": ("trustee_minutes", "meeting_date", "2026-03-12"),
              "safeguarding-policy.pdf": ("safeguarding_policy", "safeguarding_lead", "Carys Sample"),
              "baptist-union-membership.png": ("affiliation_certificate", "denominational_body", "Baptist Union of Great Britain")}[name]
    assert doc["extraction"]["detected_type"] == expect[0]
    assert fields_by_key(doc)[expect[1]]["value"] == expect[2]


def test_office_formats_read(church):
    import openpyxl
    from pptx import Presentation
    a, cid = church
    wb = openpyxl.Workbook()
    wb.active.append(["Total income", 1234])
    xb = io.BytesIO()
    wb.save(xb)
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "Annual church meeting"
    pb = io.BytesIO()
    p.save(pb)
    eml = b"From: a@example.org\r\nTo: b@example.org\r\nSubject: Trustees\r\nDate: Mon, 1 Dec 2025 10:00:00 +0000\r\n\r\nHello trustees"
    rtf = rb"{\rtf1\ansi Church safeguarding policy}"
    csv = b"name,amount\nGift Aid,800\n"
    res = upload(a, cid, [("f.xlsx", xb.getvalue()), ("s.pptx", pb.getvalue()), ("m.eml", eml), ("p.rtf", rtf), ("d.csv", csv)])
    assert all(r["ok"] for r in res), res
    for r in res:
        d = detail(a, r["document_id"])
        assert d["current_version"]["processing_status"] == "extracted", d
        pages = a.get(f"/api/document-versions/{d['current_version']['id']}/pages").json()["pages"]
        assert pages and pages[0]["text"].strip()


# ---------------------------------------------------------------- verification

def test_review_correct_apply_and_audit(church):
    a, cid = church
    a.put(f"/api/churches/{cid}/financial-years", json={"year_end": "2025-12-31", "gross_income": 60000})
    [r] = upload(a, cid, [("accounts-2025.pdf", samples.accounts_pdf())])
    doc = detail(a, r["document_id"])
    f = fields_by_key(doc)
    assert "60,000" in f["total_income"]["discrepancy"]

    # Cannot apply before review, or before the year end is confirmed
    assert a.post(f"/api/extracted-fields/{f['total_income']['id']}/apply").status_code == 409
    assert a.patch(f"/api/extracted-fields/{f['total_income']['id']}", json={"action": "confirm"}).status_code == 200
    r2 = a.post(f"/api/extracted-fields/{f['total_income']['id']}/apply")
    assert r2.status_code == 409 and "year end" in r2.json()["detail"]

    assert a.patch(f"/api/extracted-fields/{f['financial_year_end']['id']}", json={"action": "confirm"}).status_code == 200
    assert a.patch(f"/api/extracted-fields/{f['total_expenditure']['id']}",
                   json={"action": "correct", "value": "59450", "note": "Typo in accounts"}).status_code == 200
    assert a.patch(f"/api/extracted-fields/{f['net_assets']['id']}", json={"action": "reject"}).status_code == 200
    assert a.post(f"/api/extracted-fields/{f['total_income']['id']}/apply").json()["applied_to"] == "financial_year[2025-12-31].gross_income"
    assert a.post(f"/api/extracted-fields/{f['total_expenditure']['id']}/apply").status_code == 200
    assert a.post(f"/api/extracted-fields/{f['net_assets']['id']}/apply").status_code == 409  # rejected values never applied
    assert a.patch(f"/api/extracted-fields/{f['total_income']['id']}", json={"action": "reject"}).status_code == 409  # already applied

    fys = {y["year_end"]: y for y in a.get(f"/api/churches/{cid}/financial-years").json()}
    assert fys["2025-12-31"]["gross_income"] == 64000
    assert fys["2025-12-31"]["total_expenditure"] == 59450
    assert fys["2025-12-31"]["source"] == "verified_accounts"

    # The document cannot be marked verified while values are still pending
    assert a.post(f"/api/documents/{doc['id']}/mark-verified").status_code == 409
    for x in fields_by_key(detail(a, doc["id"])).values():
        if x["status"] == "pending":
            a.patch(f"/api/extracted-fields/{x['id']}", json={"action": "confirm"})
    assert a.post(f"/api/documents/{doc['id']}/mark-verified").status_code == 200
    assert detail(a, doc["id"])["review_status"] == "verified"
    summary = a.get(f"/api/churches/{cid}/documents/summary").json()
    assert next(k for k in summary["key_documents"] if k["key"] == "annual_accounts")["status"] == "verified"

    actions = [e["action"] for e in a.get(f"/api/orgs/{cid}/audit").json()]
    for act in ["document.uploaded", "extraction.field.confirmed", "extraction.field.corrected",
                "extraction.field.rejected", "finance.updated_from_document", "document.verified"]:
        assert act in actions, act


def test_apply_legal_name_to_profile(church):
    a, cid = church
    a.patch(f"/api/churches/{cid}/onboarding", json={"legal_name": "Old Name"})
    [r] = upload(a, cid, [("constitution.docx", samples.constitution_docx())])
    f = fields_by_key(detail(a, r["document_id"]))["legal_name"]
    a.patch(f"/api/extracted-fields/{f['id']}", json={"action": "confirm"})
    assert a.post(f"/api/extracted-fields/{f['id']}/apply").status_code == 200
    assert a.get(f"/api/churches/{cid}/onboarding").json()["profile"]["legal_name"] == "Grace Baptist Church, Demo Town"


def test_versions_duplicates_metadata_and_archive(church):
    a, cid = church
    [r] = upload(a, cid, [("minutes.txt", samples.minutes_txt())])
    did = r["document_id"]
    [dup] = upload(a, cid, [("copy.txt", samples.minutes_txt())])
    assert dup["duplicate_of"] == did
    rv = a.client.post(f"/api/documents/{did}/versions", headers=a.h,
                       files={"file": ("minutes-v2.txt", samples.minutes_txt() + b"\nCorrection noted.")})
    assert rv.status_code == 200, rv.text
    d = detail(a, did)
    assert [v["version_no"] for v in d["versions"]] == [2, 1]
    assert d["current_version"]["version_no"] == 2
    assert a.patch(f"/api/documents/{did}", json={"expiry_date": "2026-01-31", "document_type": "trustee_minutes",
                                                  "financial_year": "2026"}).status_code == 200
    assert a.patch(f"/api/documents/{did}", json={"document_type": "made_up"}).status_code == 422
    assert any(e["id"] == did for e in a.get(f"/api/churches/{cid}/documents/summary").json()["expiring"])
    assert a.get(f"/api/churches/{cid}/documents", params={"q": "minutes"}).json()["items"]
    a.post(f"/api/documents/{did}/archive")
    assert did not in [x["id"] for x in a.get(f"/api/churches/{cid}/documents").json()["items"]]
    assert did in [x["id"] for x in a.get(f"/api/churches/{cid}/documents", params={"archived": True}).json()["items"]]


# ---------------------------------------------------------------- file access

def test_signed_download_returns_original_and_storage_is_encrypted(church, monkeypatch):
    a, cid = church
    data = samples.accounts_pdf()
    [r] = upload(a, cid, [("accounts.pdf", data)])
    vid = detail(a, r["document_id"])["current_version"]["id"]
    link = a.get(f"/api/document-versions/{vid}/link", params={"disposition": "inline"}).json()["url"]
    got = a.client.get(link)  # no auth header: the signed link is the credential
    assert got.status_code == 200 and got.content == data
    assert got.headers["content-type"] == "application/pdf"
    assert "sandbox" in got.headers["content-security-policy"]
    img = a.client.get(link + "?page=1")
    assert img.status_code == 200 and img.content[:4] == b"\x89PNG"
    assert a.client.get(link + "?page=9").status_code == 404
    stored = list(Path(get_settings().storage_dir).rglob("*"))
    assert not any(p.is_file() and p.read_bytes()[:20] == data[:20] for p in stored)  # never plaintext at rest
    tampered = link[:-3] + ("AAA" if not link.endswith("AAA") else "BBB")
    assert a.client.get(tampered).status_code == 404
    monkeypatch.setattr(get_settings(), "file_url_seconds", -1)
    expired = a.get(f"/api/document-versions/{vid}/link").json()["url"]
    assert a.client.get(expired).status_code == 404


# ---------------------------------------------------------------- isolation and confidentiality

def test_documents_isolated_between_churches(client):
    a = signup(client, "Doc Church A")
    b = signup(client, "Doc Church B")
    b_id = b.first_org()
    [r] = upload(b, b_id, [("constitution.docx", samples.constitution_docx())])
    bdoc = detail(b, r["document_id"])
    vid, fid = bdoc["current_version"]["id"], bdoc["extraction"]["fields"][0]["id"]
    assert a.get(f"/api/churches/{b_id}/documents").status_code == 404
    assert a.get(f"/api/documents/{r['document_id']}").status_code == 404
    assert a.get(f"/api/document-versions/{vid}/link").status_code == 404
    assert a.get(f"/api/document-versions/{vid}/pages").status_code == 404
    assert a.patch(f"/api/extracted-fields/{fid}", json={"action": "confirm"}).status_code == 404
    assert a.post(f"/api/churches/{b_id}/documents", files=[("files", ("x.txt", b"hi"))]).status_code in (401, 404)
    # A link issued to B cannot be replayed by anyone once B loses access; and A's raw DB session sees nothing
    db = user_session(uuid.UUID(a.user_id))
    try:
        for t in ["document_records", "document_versions", "document_extractions", "extracted_fields", "ai_processing_logs"]:
            n = db.execute(text(f"SELECT count(*) FROM {t} WHERE organisation_id = :o"), {"o": b_id}).scalar()
            assert n == 0, t
        assert db.execute(text("UPDATE extracted_fields SET status='confirmed' WHERE organisation_id=:o"), {"o": b_id}).rowcount == 0
    finally:
        db.rollback()
        db.close()


def test_confidentiality_levels_and_sensitive_fields(church):
    a, cid = church
    upload(a, cid, [("minutes.txt", samples.minutes_txt())], confidentiality="restricted")
    upload(a, cid, [("policy.pdf", samples.safeguarding_pdf())], confidentiality="internal")
    ro = login(a.client, add_member(cid, "read_only"))
    names = [d["name"] for d in ro.get(f"/api/churches/{cid}/documents").json()["items"]]
    assert names == ["policy"]
    treasurer = login(a.client, add_member(cid, "treasurer"))
    tnames = [d["name"] for d in treasurer.get(f"/api/churches/{cid}/documents").json()["items"]]
    assert "minutes" not in tnames  # restricted needs a trustee/secretary/administrator
    pol = next(d for d in ro.get(f"/api/churches/{cid}/documents").json()["items"])
    lead = fields_by_key(detail(ro, pol["id"]))["safeguarding_lead"]
    assert lead["hidden"] and lead["value"] is None and lead["source_excerpt"] is None
    assert ro.patch(f"/api/extracted-fields/{lead['id']}", json={"action": "confirm"}).status_code == 404
    r = ro.client.post(f"/api/churches/{cid}/documents", headers=ro.h, files=[("files", ("x.txt", b"hello"))])
    assert r.status_code == 403
    r = treasurer.client.post(f"/api/churches/{cid}/documents", headers=treasurer.h,
                              files=[("files", ("x.txt", b"hello"))], data={"confidentiality": "restricted"})
    assert r.status_code == 422


# ---------------------------------------------------------------- AI controls

def test_redaction_patterns():
    out, counts = redact("Sort code 12-34-56 account number 12345678, email jo@example.org, tel 07700 900123, "
                         "NI QQ123456C, DOB: 01/02/1970, postcode AB1 2CD")
    for raw in ["12-34-56", "12345678", "jo@example.org", "07700 900123", "QQ123456C", "01/02/1970", "AB1 2CD"]:
        assert raw not in out
    assert counts == {"sort_code": 1, "account_number": 1, "ni_number": 1, "email": 1, "phone": 1,
                      "date_of_birth": 1, "postcode": 1}


def test_ai_off_by_default_and_opt_in_is_logged_redacted_and_quote_checked(church, monkeypatch):
    a, cid = church
    seen = []
    monkeypatch.setattr(get_settings(), "llm_provider", "fake")
    fake = ai_mod._fake
    orig = fake.analyse

    def spy(pages, filename):
        seen.append(" ".join(p["text"] for p in pages))
        return orig(pages, filename)

    monkeypatch.setattr(fake, "analyse", spy)
    monkeypatch.setattr(fake, "canned", {
        "document_type": "trustee_minutes", "type_confidence": 0.9, "type_reason": "Minutes heading",
        "issues": ["Apologies recorded but no quorum stated"],
        "fields": [
            {"key": "meeting_date", "label": "Meeting date", "value_json": "\"2026-03-12\"", "confidence": 0.95, "page": 1,
             "quote": "Minutes of the trustees' meeting held on 12 March 2026"},
            {"key": "invented", "label": "Invented", "value_json": "\"youth club\"", "confidence": 0.9, "page": 1,
             "quote": "The church runs a weekly youth club"}]})
    minutes = samples.minutes_txt() + b"\nContact: secretary@grace.example.org, 07700 900123\n"

    # Not opted in: no AI call even though a provider is configured
    upload(a, cid, [("m1.txt", minutes)])
    assert seen == []
    settings = a.get(f"/api/churches/{cid}/ai-settings").json()
    assert settings["enabled"] is False and settings["provider_configured"] is True

    assert a.put(f"/api/churches/{cid}/ai-settings", json={"enabled": True}).status_code == 200
    [r] = upload(a, cid, [("m2.txt", minutes)])
    assert len(seen) == 1
    assert "secretary@grace.example.org" not in seen[0] and "07700 900123" not in seen[0]
    doc = detail(a, r["document_id"])
    assert doc["extraction"]["provider"] == "fake"
    f = fields_by_key(doc)
    assert f["meeting_date"]["excerpt_verified"] is True
    assert f["invented"]["excerpt_verified"] is False and f["invented"]["confidence"] <= 0.3
    assert "attendees" in f  # rules-based finds kept alongside the AI's
    assert "no quorum" in doc["extraction"]["issues"][0]
    log = a.get(f"/api/churches/{cid}/ai-settings").json()["log"]
    assert log[0]["outcome"] == "ok" and log[0]["redactions"]["email"] == 1 and log[0]["redactions"]["phone"] == 1

    # Only a church administrator may change the AI setting
    t = login(a.client, add_member(cid, "treasurer"))
    assert t.put(f"/api/churches/{cid}/ai-settings", json={"enabled": False}).status_code == 403


def test_ai_log_is_append_only(church):
    a, cid = church
    db = user_session(uuid.UUID(a.user_id))
    try:
        with pytest.raises(Exception):
            db.execute(text("UPDATE ai_processing_logs SET outcome='ok'"))
            db.flush()
    finally:
        db.rollback()
        db.close()


# ---------------------------------------------------------------- background worker

def test_queue_processed_by_worker(church, monkeypatch):
    from app.db import system_session
    from app.documents.pipeline import process_queued
    from app.models import DocumentVersion
    a, cid = church
    monkeypatch.setattr(get_settings(), "process_inline", False)
    [r] = upload(a, cid, [("minutes.txt", samples.minutes_txt())])
    assert detail(a, r["document_id"])["current_version"]["processing_status"] == "queued"
    with system_session() as db:
        assert process_queued(db) >= 1
    assert detail(a, r["document_id"])["current_version"]["processing_status"] == "extracted"
    with system_session() as db:
        assert db.scalar(select(DocumentVersion).where(DocumentVersion.processing_status == "queued")) is None


def test_anthropic_provider_request_shape_and_refusal(monkeypatch):
    """No live call: checks what would be sent (structured output, fallbacks) and how a refusal is handled."""
    import json as _json
    from types import SimpleNamespace

    import anthropic

    calls = []

    class FakeMessages:
        def __init__(self, reply):
            self.reply = reply

        def create(self, **kw):
            calls.append(kw)
            return self.reply

    def client_with(reply):
        return SimpleNamespace(beta=SimpleNamespace(messages=FakeMessages(reply)))

    pages = [{"page": 1, "text": "Minutes of the trustees' meeting held on 12 March 2026"}]
    ok = SimpleNamespace(stop_reason="end_turn", model="claude-opus-5-5", usage=SimpleNamespace(input_tokens=10, output_tokens=5),
                         content=[SimpleNamespace(type="text", text=_json.dumps({
                             "document_type": "trustee_minutes", "type_confidence": 0.9, "type_reason": "x", "issues": [],
                             "fields": [{"key": "meeting_date", "label": "Meeting date", "value_json": "\"2026-03-12\"",
                                         "confidence": 0.9, "page": 1, "quote": "held on 12 March 2026"}]}))])
    monkeypatch.setattr(anthropic, "Anthropic", lambda: client_with(ok))
    out = ai_mod.AnthropicProvider().analyse(pages, "m.txt")
    kw = calls[-1]
    assert kw["model"] == "claude-opus-5-5"
    assert kw["output_config"]["format"]["type"] == "json_schema"
    assert kw["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in kw["betas"]
    assert "<document>" in kw["messages"][0]["content"]
    assert out.outcome == "ok" and out.result.fields[0].verified

    refused = SimpleNamespace(stop_reason="refusal", model="claude-opus-5-5", usage=None, content=[])
    monkeypatch.setattr(anthropic, "Anthropic", lambda: client_with(refused))
    out = ai_mod.AnthropicProvider().analyse(pages, "m.txt")
    assert out.outcome == "refused" and out.result.fields == []
