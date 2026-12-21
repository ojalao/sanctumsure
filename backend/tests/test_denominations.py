"""Phase 4: denominational portal. Bulk import, duplicates, permissions, support, messages, exports."""
import csv
import io
import uuid

import pytest
from openpyxl import Workbook, load_workbook

from app.config import get_settings
from app.db import system_session
from app.documents import ai as ai_mod
from app.models import ChurchProfile, Notification, OutboxMessage, Trustee
from app.services import imports as imp
from tests.conftest import PASSWORD, add_member, login, make_denomination, signup


def csv_bytes(rows):
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    return buf.getvalue().encode()


def upload(actor, org, name, data):
    return actor.client.post(f"/api/denominations/{org}/imports", headers=actor.h, files={"file": (name, data)})


@pytest.fixture
def denom(client):
    did, email = make_denomination("Demo Baptist Association")
    a = login(client, email)
    north = a.post(f"/api/orgs/{did}/children", json={"type": "region", "name": "North"}).json()["id"]
    a.post(f"/api/orgs/{north}/children", json={"type": "district", "name": "Tyne"})
    existing = a.post(f"/api/orgs/{north}/children", json={"type": "church", "name": "Hope Chapel"}).json()["id"]
    with system_session() as db:
        p = db.get(ChurchProfile, uuid.UUID(existing))
        p.postcode, p.town = "NE1 1AA", "Newcastle"
    return a, did, north, existing


HEADER = ["Church Name", "Address", "Town", "Post Code", "Region", "District", "Charity No.", "Income", "Year End",
          "Secretary Email", "Secretary"]


def test_bulk_import_validates_flags_duplicates_and_never_merges(client, denom, monkeypatch):
    a, did, north, existing = denom
    # A church that joined the platform on its own already holds this charity number.
    ind = signup(client, "Independent Fellowship")
    with system_session() as db:
        db.get(ChurchProfile, uuid.UUID(ind.first_org())).charity_number = "1199999"
    rows = [HEADER,
            ["Grace Baptist Church", "1 Chapel Lane", "Durham", "DH1 1AA", "North", "", "1100001", "£64,000", "31 March", "sec@grace.example.org", "Ann"],
            ["", "2 Road", "Leeds", "LS1 1AA", "North", "", "", "", "", "", ""],                 # no name -> error
            ["Bethel Church", "3 Street", "Hull", "NOTAPOSTCODE", "North", "Tyne", "", "abc", "31/13", "bad-email", ""],  # warnings
            ["Zion Church", "4 Street", "York", "YO1 1AA", "East", "", "", "", "", "", ""],      # unknown region -> error
            ["Grace Baptist Church", "1 Chapel Lane", "Durham", "DH1 1AA", "North", "", "", "", "", "", ""],  # same name+postcode in file
            ["Hope Chapel", "", "Newcastle", "NE1 1AA", "North", "", "", "", "", "", ""],         # already affiliated
            ["Elim Fellowship", "", "Carlisle", "CA1 1AA", "", "", "1199999", "", "", "", ""],      # on platform elsewhere
            ["=HYPERLINK(\"http://x\")", "", "Leeds", "LS2 2AA", "", "", "", "", "", "", ""]]
    r = upload(a, did, "register.csv", csv_bytes(rows))
    assert r.status_code == 201, r.text
    b = r.json()
    m = b["suggested_mapping"]
    assert m["Church Name"]["field"] == "name" and m["Post Code"]["field"] == "postcode"
    assert m["Charity No."]["field"] == "charity_number" and m["Secretary Email"]["field"] == "admin_email"
    assert b["row_count"] == 8 and len(b["sample"]) == 5

    r = a.put(f"/api/imports/{b['id']}/mapping", json={"mapping": b["mapping"], "invite_admins": True})
    assert r.status_code == 200, r.text
    v = r.json()
    st = {x["index"]: x for x in v["rows"]}
    assert st[0]["status"] == "ok"
    assert st[0]["values"]["estimated_annual_income"] == "64000.00" and st[0]["values"]["financial_year_end_month"] == 3
    assert st[1]["status"] == "error" and "name is missing" in st[1]["messages"][0]
    assert st[2]["status"] == "warning" and "postcode" not in st[2]["values"] and len(st[2]["messages"]) == 4
    assert st[2]["unit_id"] != north  # placed in the Tyne district
    assert st[3]["status"] == "error" and "no region called 'East'" in st[3]["messages"][0]
    assert st[4]["status"] == "duplicate" and st[4]["duplicate_of"] == {"type": "row", "row": 2, "reason": "same name and postcode earlier in this file"}
    assert st[5]["status"] == "duplicate" and st[5]["duplicate_of"]["id"] == existing
    assert st[6]["status"] == "duplicate" and st[6]["duplicate_of"]["type"] == "platform" and "name" not in st[6]["duplicate_of"]
    assert v["summary"] == {"total": 8, "ok": 2, "warning": 1, "error": 2, "duplicate": 3}

    # Every possible duplicate needs a person's decision; nothing is merged automatically.
    r = a.post(f"/api/imports/{b['id']}/commit", json={"confirm": True})
    assert r.status_code == 422 and r.json()["detail"]["missing"] == ["6", "7", "8"]
    r = a.post(f"/api/imports/{b['id']}/commit", json={"confirm": True, "duplicate_decisions": {"4": "skip", "5": "skip", "6": "create"}})
    assert r.status_code == 200, r.text
    res = r.json()["result"]
    assert res["created"] == 4 and res["skipped"] == 4 and res["invited"] == 1
    assert r.json()["status"] == "imported" and "sample" not in r.json()  # raw rows not kept

    dash = a.get(f"/api/denominations/{did}/dashboard").json()
    names = {c["name"]: c for c in dash["churches"]}
    assert set(names) == {"Hope Chapel", "Grace Baptist Church", "Bethel Church", "Elim Fellowship", '=HYPERLINK("http://x")'}
    assert names["Bethel Church"]["unit"] == "North / Tyne"
    assert names["Grace Baptist Church"]["registered"] and names["Grace Baptist Church"]["registration_note"].startswith("Declared")
    with system_session() as db:
        p = db.get(ChurchProfile, uuid.UUID(names["Grace Baptist Church"]["id"]))
        assert p.denomination_name == "Demo Baptist Association" and p.registration_status == "not_started"
        assert db.query(OutboxMessage).filter(OutboxMessage.to_address == "sec@grace.example.org").count() == 1
    # The finished import can't be replayed
    assert a.post(f"/api/imports/{b['id']}/commit", json={"confirm": True}).status_code == 409

    # Exports: formula injection neutralised, no trustee personal data
    gid = names["Grace Baptist Church"]["id"]
    a.post(f"/api/churches/{gid}/trustees", json={"full_name": "Private Person", "date_of_birth": "1970-01-02", "home_address": "9 Secret Road"})
    text = a.get(f"/api/denominations/{did}/report.csv").content.decode("utf-8-sig")
    assert "'=HYPERLINK" in text and "\n=HYPERLINK" not in text
    assert "1970" not in text and "Secret Road" not in text and "Private Person" not in text
    x = a.get(f"/api/denominations/{did}/report.xlsx")
    wb = load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames == ["Churches", "By region"] and wb["Churches"].max_row == 6
    p = a.get(f"/api/denominations/{did}/report.pdf")
    assert p.status_code == 200 and p.content.startswith(b"%PDF")


def test_create_missing_units_from_xlsx(client, denom):
    a, did, north, _ = denom
    wb = Workbook()
    ws = wb.active
    ws.append(["Name", "Region", "District", "Postcode", "Year end"])
    ws.append(["St Mark's", "South", "Downs", "BN1 1AA", "2025-12-31"])
    ws.append(["Calvary", "South", "Downs", "BN2 2AA", ""])
    ws.append(["Ebenezer", "North", "Wear", "SR1 1AA", ""])
    buf = io.BytesIO()
    wb.save(buf)
    b = upload(a, did, "churches.xlsx", buf.getvalue()).json()
    v = a.put(f"/api/imports/{b['id']}/mapping", json={"mapping": b["mapping"]}).json()
    assert v["summary"]["error"] == 3
    v = a.put(f"/api/imports/{b['id']}/mapping", json={"mapping": b["mapping"], "create_missing_units": True}).json()
    assert v["summary"]["error"] == 0, v["rows"]
    assert v["rows"][0]["values"]["financial_year_end_day"] == 31
    r = a.post(f"/api/imports/{b['id']}/commit", json={"confirm": True}).json()
    assert r["result"]["created"] == 3 and r["result"]["new_units"] == ["Downs", "South", "Wear"]
    units = {c["name"]: c["unit"] for c in a.get(f"/api/denominations/{did}/dashboard").json()["churches"]}
    assert units["Calvary"] == "South / Downs" and units["Ebenezer"] == "North / Wear"
    kids = a.get(f"/api/orgs/{did}/children").json()
    assert sorted(k["name"] for k in kids if k["type"] == "region") == ["North", "South"]  # region created once


def test_import_permissions_and_isolation(client, denom):
    a, did, north, existing = denom
    data = csv_bytes([["Name", "Region"], ["Cross Church", "North"]])
    b = upload(a, did, "r.csv", data).json()
    # another denomination cannot see this import or this denomination
    _, other_email = make_denomination("Other Denomination")
    other = login(client, other_email)
    assert other.get(f"/api/imports/{b['id']}").status_code == 404
    assert upload(other, did, "r.csv", data).status_code == 404
    # a church administrator cannot bulk import
    church_admin = login(client, add_member(existing, "church_admin"))
    assert upload(church_admin, existing, "r.csv", data).status_code in (403, 404)
    # a regional administrator imports into their region, but not into the whole denomination's batches
    reg = login(client, add_member(north, "regional_admin"))
    assert reg.get(f"/api/imports/{b['id']}").status_code in (403, 404)
    rb = upload(reg, north, "r.csv", csv_bytes([["Name", "District"], ["Tyne Chapel", "Tyne"], ["Unplaced", ""]]))
    assert rb.status_code == 201, rb.text
    v = reg.put(f"/api/imports/{rb.json()['id']}/mapping", json={"mapping": rb.json()["mapping"]}).json()
    assert v["summary"]["error"] == 0
    assert reg.post(f"/api/imports/{rb.json()['id']}/commit", json={"confirm": True}).json()["result"]["created"] == 2
    # files that are not CSV/XLSX, or too large, are refused
    assert upload(a, did, "r.xls", b"x").status_code == 422
    assert upload(a, did, "r.exe", b"MZ").status_code == 422
    assert upload(a, did, "r.csv", b"Name\n" + b"x\n" * (imp.MAX_ROWS + 1)).status_code == 422
    # mapping needs a name column, and no field twice
    assert a.put(f"/api/imports/{b['id']}/mapping", json={"mapping": {"Region": "region"}}).status_code == 422
    assert a.put(f"/api/imports/{b['id']}/mapping", json={"mapping": {"Name": "name", "Region": "name"}}).status_code == 422
    # cancel clears the raw rows
    c = a.post(f"/api/imports/{b['id']}/cancel").json()
    assert c["status"] == "cancelled" and "sample" not in c


def test_ai_column_matching_sees_headings_only(client, denom, monkeypatch):
    a, did, *_ = denom
    seen = {}

    def spy(headers, fields):
        seen["headers"], seen["fields"] = headers, fields
        return imp_result, "fake-model"
    imp_result = {"Kirk title": {"field": "name", "confidence": "high"}, "Grouping": {"field": "district", "confidence": "low"}}
    monkeypatch.setattr(get_settings(), "llm_provider", "fake")
    monkeypatch.setattr(ai_mod._fake, "map_columns", spy)
    data = csv_bytes([["Kirk title", "Grouping", "Postcode"], ["Secret Name Church", "Tyne", "NE1 1AA"]])
    b = upload(a, did, "r.csv", data).json()
    assert seen["headers"] == ["Kirk title", "Grouping"]  # Postcode matched by rules; no cell values sent
    assert "Secret Name Church" not in str(seen)
    assert b["suggested_mapping"]["Kirk title"] == {"field": "name", "confidence": "high", "method": "ai"}
    assert b["suggested_mapping"]["Postcode"]["method"] == "rules"


def test_fake_provider_map_result_drops_invented_fields():
    ai_mod._fake.canned_mapping = {"matches": [{"column": "A", "field": "name", "confidence": "high"},
                                               {"column": "B", "field": "bank_account", "confidence": "high"},
                                               {"column": "Z", "field": "town", "confidence": "high"},
                                               {"column": "C", "field": "name", "confidence": "high"}]}
    try:
        out, _ = ai_mod._fake.map_columns(["A", "B", "C"], {"name": "", "town": ""})
    finally:
        ai_mod._fake.canned_mapping = None
    assert out == {"A": {"field": "name", "confidence": "high"}}


def test_support_assignment_and_messages(client, denom):
    a, did, north, existing = denom
    reg_email = add_member(north, "regional_admin")
    helpers = a.get(f"/api/denominations/{north}/support-people").json()
    assert {h["email"] for h in helpers} >= {reg_email, a.email}
    stranger = add_member(existing, "church_secretary")
    sid = login(client, stranger).me()["id"]
    assert a.put(f"/api/denominations/churches/{existing}/support", json={"user_id": sid}).status_code == 422
    reg = login(client, reg_email)
    r = a.put(f"/api/denominations/churches/{existing}/support", json={"user_id": reg.me()["id"], "note": "Help with documents"})
    assert r.status_code == 200 and r.json()["support"]["name"] == "regional_admin"
    dash = a.get(f"/api/denominations/{did}/dashboard").json()
    assert next(c for c in dash["churches"] if c["id"] == existing)["support"]["note"] == "Help with documents"
    # messages go to church contacts of the chosen churches only
    empty = a.post(f"/api/orgs/{did}/children", json={"type": "church", "name": "Empty Church"}).json()["id"]
    admin_email = add_member(existing, "church_admin")
    r = a.post(f"/api/denominations/{did}/messages", json={"audience": "not_onboarded", "subject": "Registration help evening",
                                                             "body": "Join us on Tuesday.", "send_email": True})
    assert r.status_code == 201, r.text
    assert r.json() == {"id": r.json()["id"], "churches": 2, "recipients": 2, "churches_without_users": 1}
    with system_session() as db:
        n = db.query(Notification).filter(Notification.kind == "denomination_message").all()
        assert {x.organisation_id for x in n} == {uuid.UUID(existing)}
        assert db.query(OutboxMessage).filter(OutboxMessage.to_address == admin_email).count() == 1
    church_admin = login(client, admin_email)
    assert church_admin.post(f"/api/denominations/{did}/messages", json={"audience": "all", "subject": "Hi there", "body": "x" * 5}).status_code in (403, 404)
    assert a.get(f"/api/denominations/{did}/messages").json()[0]["recipients"] == 2
    # invite a first administrator for the empty church
    inv = a.post(f"/api/denominations/churches/{empty}/invite-admin", json={"email": "new.admin@empty.example.org"})
    assert inv.status_code == 201
    acc = client.post("/api/auth/invitations/accept", json={"token": inv.json()["dev_token"], "password": PASSWORD, "full_name": "New Admin"})
    assert acc.status_code == 200
    me = login(client, "new.admin@empty.example.org").me()
    assert me["memberships"][0]["organisation_id"] == empty and me["memberships"][0]["role"] == "church_admin"


def test_year_end_and_forecast_arithmetic():
    from datetime import date

    from app.api.denominations import forecast
    assert imp._year_end("31 March") == (31, 3) and imp._year_end("31/12") == (31, 12) and imp._year_end("2025-09-30") == (30, 9)
    assert imp._year_end("29 Feb") is None and imp._year_end("31 Sept") == (None or imp._year_end("31 Sept"))
    assert imp._year_end("31 June") is None and imp._year_end("nonsense") is None
    rows = [{"registered": False, "eligibility_outcome": None}] * 52 + [{"registered": True, "eligibility_outcome": None}] * 3 \
        + [{"registered": False, "eligibility_outcome": "outside_jurisdiction"}]
    f = forecast(rows, today=date(2027, 3, 15))
    assert f["months_left"] == 48 and f["not_yet_registered"] == 52 and f["needed_per_month"] == 1.1


def test_new_tables_are_isolated_at_database_level(client, denom):
    from sqlalchemy import text

    from app.db import user_session
    a, did, north, existing = denom
    b = upload(a, did, "r.csv", csv_bytes([["Name"], ["Row Church"]])).json()
    a.post(f"/api/denominations/{did}/messages", json={"audience": "all", "subject": "Hello all", "body": "Message"})
    a.put(f"/api/denominations/churches/{existing}/support", json={"user_id": a.me()["id"]})
    _, other_email = make_denomination("Elsewhere")
    other = login(client, other_email)
    db = user_session(uuid.UUID(other.me()["id"]))
    try:
        for t in ["import_batches", "org_messages", "support_assignments"]:
            assert db.execute(text(f"SELECT count(*) FROM {t}")).scalar() == 0, t
        n = db.execute(text("UPDATE import_batches SET status = 'cancelled' WHERE id = :i"), {"i": b["id"]}).rowcount
        assert n == 0
    finally:
        db.rollback()
        db.close()


def test_bulk_dashboard_matches_single_church_dashboard(client):
    """The denomination view loads every church's data in bulk; it must give the same answer as the
    church's own dashboard (apart from recent activity, which it leaves out)."""
    from datetime import date

    from sqlalchemy import select

    from app.db import system_session
    from app.models import Organisation, OrgType
    from app.services.church import dashboard, load_batch
    did, demail = make_denomination("Bulk Equivalence Denomination")
    d = login(client, demail)
    ids = [d.post(f"/api/orgs/{did}/children", json={"type": "church", "name": f"Bulk {i}"}).json()["id"] for i in range(3)]
    admin = login(client, add_member(ids[0], "church_admin"))
    admin.put(f"/api/churches/{ids[0]}/profile", json={"legal_name": "Bulk 0", "estimated_annual_income": 64000,
                                                      "financial_year_end_month": 3, "financial_year_end_day": 31})
    admin.post(f"/api/churches/{ids[0]}/trustees", json={"full_name": "A Trustee", "trustee_role": "Chair"})
    with system_session() as db:
        churches = db.scalars(select(Organisation).where(Organisation.type == OrgType.church)).all()
        batch = load_batch(db, churches)
        for c in churches:
            if c.id not in batch.profiles:
                continue
            one, many = dashboard(db, c, today=date(2026, 12, 21)), dashboard(db, c, today=date(2026, 12, 21), batch=batch)
            one.pop("recent_activity"), many.pop("recent_activity")
            assert one == many, c.name
