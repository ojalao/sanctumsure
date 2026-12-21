"""Phase 7: plans, trials, limits, Stripe webhooks, platform administration and support tickets."""
import hashlib
import hmac
import io
import json
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from tests.conftest import add_member, login, make_denomination, make_platform_user, signup, unique_email

WEBHOOK_SECRET = "whsec_test_secret"


def _sub(org_id):
    from app.db import system_session
    from app.models import Subscription
    with system_session() as db:
        return db.scalars(select(Subscription).where(Subscription.organisation_id == uuid.UUID(org_id))).first()


def _set_sub(org_id, **values):
    from app.db import system_session
    from app.models import Subscription
    with system_session() as db:
        db.execute(update(Subscription).where(Subscription.organisation_id == uuid.UUID(org_id)).values(**values))


def _set_plan_limit(code, **limits):
    from app.db import system_session
    from app.models import Plan
    with system_session() as db:
        p = db.scalars(select(Plan).where(Plan.code == code)).one()
        p.limits = {**p.limits, **limits}


@pytest.fixture
def stripe_on(monkeypatch):
    from app.config import get_settings
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_dummy")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", WEBHOOK_SECRET)
    get_settings.cache_clear()
    yield
    monkeypatch.delenv("STRIPE_SECRET_KEY")
    monkeypatch.delenv("STRIPE_WEBHOOK_SECRET")
    get_settings.cache_clear()


def _send(client, event, secret=WEBHOOK_SECRET):
    payload = json.dumps(event)
    t = int(time.time())
    sig = hmac.new(secret.encode(), f"{t}.{payload}".encode(), hashlib.sha256).hexdigest()
    return client.post("/api/billing/webhook", content=payload,
                       headers={"stripe-signature": f"t={t},v1={sig}", "content-type": "application/json"})


def _event(kind, obj):
    return {"id": f"evt_{uuid.uuid4().hex[:20]}", "object": "event", "type": kind, "data": {"object": obj}}


def test_signup_starts_a_trial_and_card_payments_say_they_are_not_set_up(client):
    a = signup(client, "Trial Church")
    cid = a.first_org()
    b = a.get(f"/api/orgs/{cid}/billing").json()
    assert b["status"] == "trialing" and b["plan"]["code"] == "starter" and b["in_good_standing"]
    assert b["covered_by_this_organisation"] and b["can_manage"] and b["card_payments_available"] is False
    assert b["usage"]["users"] == 1 and b["usage"]["churches"] == 1 and b["limits"]["users"] == 5
    ends = datetime.fromisoformat(b["subscription"]["trial_ends_at"])
    assert timedelta(days=29) < ends - datetime.now(UTC) <= timedelta(days=30)
    r = a.post(f"/api/orgs/{cid}/billing/checkout", json={"plan_code": "professional", "interval": "year"})
    assert r.status_code == 409 and "invoice" in r.json()["detail"]
    assert [p["code"] for p in a.get("/api/plans").json()] == ["starter", "professional", "denomination", "adviser"]
    # Customers can read, but not change, their own subscription.
    from app.db import user_session
    from app.models import Subscription
    db = user_session(uuid.UUID(a.user_id))
    try:
        db.execute(update(Subscription).where(Subscription.organisation_id == uuid.UUID(cid)).values(status="active"))
        db.commit()
    finally:
        db.close()
    assert _sub(cid).status == "trialing"


def test_plan_limits_and_lapsed_subscriptions(client):
    a = signup(client, "Limits Church")
    cid = a.first_org()
    for i in range(4):  # the admin plus 4 invitations fill the Starter plan's 5 places
        assert a.post(f"/api/orgs/{cid}/invitations", json={"email": unique_email(f"p{i}"), "role": "read_only"}).status_code == 201
    r = a.post(f"/api/orgs/{cid}/invitations", json={"email": unique_email("p5"), "role": "read_only"})
    assert r.status_code == 402 and "includes 5 people" in r.json()["detail"]["message"]

    files = {"files": ("minutes.txt", io.BytesIO(b"Minutes of the trustees meeting held on 3 March 2026."), "text/plain")}
    assert a.client.post(f"/api/churches/{cid}/documents", headers=a.h, files=files).status_code == 200
    _set_sub(cid, trial_ends_at=datetime.now(UTC) - timedelta(minutes=1))
    b = a.get(f"/api/orgs/{cid}/billing").json()
    assert b["status"] == "expired" and not b["in_good_standing"]
    files = {"files": ("more.txt", io.BytesIO(b"Another note for the records of the church."), "text/plain")}
    r = a.client.post(f"/api/churches/{cid}/documents", headers=a.h, files=files)
    assert r.status_code == 402 and "still available to read" in r.json()["detail"]["message"]
    # Records stay readable after a subscription lapses.
    assert a.get(f"/api/churches/{cid}/documents").status_code == 200
    assert a.get(f"/api/churches/{cid}/dashboard").status_code == 200


def test_denomination_subscription_covers_its_churches(client):
    did, demail = make_denomination("Billing Denomination")
    d = login(client, demail)
    c1 = d.post(f"/api/orgs/{did}/children", json={"type": "church", "name": "Covered Church One"})
    assert c1.status_code == 201
    # No subscription yet: nothing is restricted, and the account shows as having no plan.
    assert d.get(f"/api/orgs/{did}/billing").json()["status"] == "none"
    super_email = unique_email("super")
    make_platform_user(super_email, "platform_super_admin", cascades=True)
    sa = login(client, super_email)
    r = sa.put(f"/api/admin/customers/{did}/subscription", json={"plan_code": "denomination", "interval": "year",
                                                                  "status": "active", "note": "Paid by invoice"})
    assert r.status_code == 200
    _set_plan_limit("denomination", churches=2)
    try:
        assert d.post(f"/api/orgs/{did}/children", json={"type": "church", "name": "Covered Church Two"}).status_code == 201
        r = d.post(f"/api/orgs/{did}/children", json={"type": "church", "name": "One Too Many"})
        assert r.status_code == 402 and "includes 2 churches" in r.json()["detail"]["message"]
    finally:
        _set_plan_limit("denomination", churches=250)
    cadmin = login(client, add_member(c1.json()["id"], "church_admin"))
    cb = cadmin.get(f"/api/orgs/{c1.json()['id']}/billing").json()
    assert cb["covered_by_this_organisation"] is False and cb["plan"]["code"] == "denomination"
    assert cb["subscription"] is None and cb["invoices"] == [] and cb["can_manage"] is False and cb["account"]["name"] is None


def test_stripe_webhooks_update_subscription_and_invoices_once(client, stripe_on):
    a = signup(client, "Card Church")
    cid = a.first_org()
    sub = _sub(cid)
    assert _send(client, _event("invoice.paid", {"id": "in_x"}), secret="whsec_wrong").status_code == 400
    r = _send(client, _event("checkout.session.completed", {"id": "cs_1", "client_reference_id": str(sub.id),
                                                            "customer": "cus_123", "subscription": "sub_123"}))
    assert r.json()["outcome"] == "applied"
    end = int((datetime.now(UTC) + timedelta(days=365)).timestamp())
    upd = _event("customer.subscription.updated", {
        "id": "sub_123", "customer": "cus_123", "status": "active", "cancel_at_period_end": False,
        "metadata": {"sanctumsure_subscription_id": str(sub.id), "plan_code": "professional", "interval": "year"},
        "items": {"data": [{"current_period_end": end, "price": {"id": "price_x"}}]}})
    assert _send(client, upd).json()["outcome"] == "applied"
    assert _send(client, upd).json()["outcome"] == "duplicate"
    inv = _event("invoice.paid", {
        "id": "in_123", "customer": "cus_123", "number": "SS-0001", "amount_due": 29000, "currency": "gbp", "status": "paid",
        "created": int(time.time()), "status_transitions": {"paid_at": int(time.time())},
        "hosted_invoice_url": "https://invoice.stripe.com/i/test", "invoice_pdf": "https://pay.stripe.com/invoice/test/pdf",
        "parent": {"subscription_details": {"subscription": "sub_123"}},
        "lines": {"data": [{"description": "Professional (annual)", "period": {"start": int(time.time()), "end": end}}]}})
    assert _send(client, inv).json()["outcome"] == "applied"
    b = a.get(f"/api/orgs/{cid}/billing").json()
    assert b["status"] == "active" and b["plan"]["code"] == "professional" and b["subscription"]["billing_method"] == "stripe"
    assert b["subscription"]["interval"] == "year" and b["limits"]["users"] == 20
    assert [(i["number"], i["status"], i["amount_pence"]) for i in b["invoices"]] == [("SS-0001", "paid", 29000)]
    # A failed payment warns the church's administrators; a deleted subscription ends access to new work.
    past = _event("customer.subscription.updated", {"id": "sub_123", "customer": "cus_123", "status": "past_due",
                                                    "metadata": {"sanctumsure_subscription_id": str(sub.id)}})
    _send(client, past)
    assert any(n["kind"] == "billing" for n in a.get("/api/me/notifications").json()["items"])
    assert a.get(f"/api/orgs/{cid}/billing").json()["in_good_standing"] is True  # past_due still has access
    _send(client, _event("customer.subscription.deleted", {"id": "sub_123", "customer": "cus_123", "status": "canceled",
                                                           "metadata": {"sanctumsure_subscription_id": str(sub.id)}}))
    b = a.get(f"/api/orgs/{cid}/billing").json()
    assert b["status"] == "cancelled" and not b["in_good_standing"]
    assert _send(client, _event("invoice.paid", {"id": "in_zz", "customer": "cus_nobody"})).json()["outcome"] == "unknown_customer"
    # Card subscriptions are changed in Stripe, not by hand.
    super_email = unique_email("super")
    make_platform_user(super_email, "platform_super_admin", cascades=True)
    _set_sub(cid, status="active")
    r = login(client, super_email).put(f"/api/admin/customers/{cid}/subscription",
                                       json={"plan_code": "starter", "status": "active", "note": "Try to change"})
    assert r.status_code == 409


def test_webhook_is_off_without_stripe(client):
    assert client.post("/api/billing/webhook", content="{}").status_code == 404


def test_platform_admin_overview_plans_and_manual_billing(client):
    church = signup(client, "Admin View Church")
    cid = church.first_org()
    se, pe = unique_email("super"), unique_email("support")
    make_platform_user(se, "platform_super_admin", cascades=True)
    make_platform_user(pe, "platform_support_admin")
    sa, sp = login(client, se), login(client, pe)
    assert church.get("/api/admin/overview").status_code == 403
    ov = sp.get("/api/admin/overview").json()
    assert ov["customers"]["churches"] >= 1 and "by_status" in ov["subscriptions"] and "database_mb" in ov["system"]
    custs = sp.get("/api/admin/customers").json()
    row = next(c for c in custs if c["organisation_id"] == cid)
    assert row["plan_code"] == "starter" and row["status"] == "trialing" and row["usage"]["users"] == 1
    plan = next(p for p in sp.get("/api/admin/plans").json() if p["code"] == "starter")
    body = {k: plan[k] for k in ("name", "description", "features", "limits", "price_month_pence", "price_year_pence",
                                 "trial_days", "active")}
    assert sp.put("/api/admin/plans/starter", json=body).status_code == 403
    assert sa.put("/api/admin/plans/starter", json={**body, "limits": {"bogus": 1}}).status_code == 422
    assert sa.put("/api/admin/plans/starter", json={**body, "stripe_price_month": "not-a-price"}).status_code == 422
    r = sa.put("/api/admin/plans/starter", json={**body, "price_month_pence": 1500, "stripe_price_month": "price_ABC123"})
    assert r.status_code == 200 and r.json()["price_month_pence"] == 1500 and r.json()["card_payments"] is True
    sa.put("/api/admin/plans/starter", json=body)
    # Extend a trial, then move to paying by invoice.
    assert sa.put(f"/api/admin/customers/{cid}/subscription", json={"plan_code": "starter", "status": "trialing",
                                                                     "note": "No end date"}).status_code == 422
    r = sa.put(f"/api/admin/customers/{cid}/subscription", json={
        "plan_code": "professional", "interval": "year", "status": "active", "note": "Agreed annual invoice",
        "current_period_end": (datetime.now(UTC) + timedelta(days=365)).isoformat()})
    assert r.status_code == 200 and r.json()["subscription"]["status"] == "active"
    inv = sa.post(f"/api/admin/customers/{cid}/invoices", json={"description": "Professional, annual", "amount_pence": 29000,
                                                                 "number": "INV-1"})
    assert inv.status_code == 201 and inv.json()["status"] == "open"
    assert [i["status"] for i in sa.get(f"/api/admin/customers/{cid}/invoices").json()] == ["open"]
    assert sp.get(f"/api/admin/customers/{cid}/invoices").status_code == 403
    assert sa.post(f"/api/admin/invoices/{inv.json()['id']}/paid").json()["status"] == "paid"
    b = church.get(f"/api/orgs/{cid}/billing").json()
    assert b["plan"]["code"] == "professional" and b["invoices"][0]["status"] == "paid"
    assert sp.put(f"/api/admin/customers/{cid}/subscription", json={"plan_code": "starter", "status": "active",
                                                                     "note": "support cannot"}).status_code == 403


def test_support_tickets_internal_notes_and_isolation(client):
    a, other = signup(client, "Ticket Church"), signup(client, "Other Ticket Church")
    cid = a.first_org()
    pe = unique_email("support")
    make_platform_user(pe, "platform_support_admin")
    sp = login(client, pe)
    t = a.post("/api/support/tickets", json={"organisation_id": cid, "subject": "Can't find the annual return step",
                                             "category": "compliance", "message": "Where do we record the filing date?"})
    assert t.status_code == 201
    tid, ref = t.json()["id"], t.json()["reference"]
    assert ref >= 1001
    assert other.post("/api/support/tickets", json={"organisation_id": cid, "subject": "Sneaky", "category": "other",
                                                    "message": "Trying another church"}).status_code in (403, 404)
    assert any(n["kind"] == "support" for n in sp.get("/api/me/notifications").json()["items"])
    assert tid in [x["id"] for x in sp.get("/api/support/tickets").json()["tickets"]]
    assert tid not in [x["id"] for x in other.get("/api/support/tickets").json()["tickets"]]
    assert other.get(f"/api/support/tickets/{tid}").status_code == 404
    # Support can't see the church's other records.
    assert sp.get(f"/api/churches/{cid}/dashboard").status_code in (403, 404)
    sp.post(f"/api/support/tickets/{tid}/messages", json={"body": "Customer seems to be on the trial plan.", "internal": True})
    d = sp.post(f"/api/support/tickets/{tid}/messages", json={"body": "It's step 14 of the annual compliance year."}).json()
    assert d["status"] == "waiting_on_customer" and len(d["messages"]) == 3
    seen = a.get(f"/api/support/tickets/{tid}").json()
    assert [m["internal"] for m in seen["messages"]] == [False, False] and "trial plan" not in json.dumps(seen)
    assert a.post(f"/api/support/tickets/{tid}/messages", json={"body": "note", "internal": True}).status_code == 403
    assert any(n["kind"] == "support" for n in a.get("/api/me/notifications").json()["items"])
    assert a.patch(f"/api/support/tickets/{tid}", json={"priority": "urgent"}).status_code == 403
    assert sp.patch(f"/api/support/tickets/{tid}", json={"assigned_to": a.user_id}).status_code == 422
    assert sp.patch(f"/api/support/tickets/{tid}", json={"assigned_to": sp.me()["id"], "priority": "high"}).json()["assigned_to"]
    assert a.post(f"/api/support/tickets/{tid}/messages", json={"body": "Found it, thanks."}).json()["status"] == "open"
    assert a.patch(f"/api/support/tickets/{tid}", json={"status": "resolved"}).json()["status"] == "resolved"
    # The database hides internal notes from customers even with a direct query.
    from app.db import user_session
    from app.models import SupportMessage
    db = user_session(uuid.UUID(a.user_id))
    try:
        assert all(not m.internal for m in db.scalars(select(SupportMessage)).all())
    finally:
        db.close()


def test_ai_allowances_fall_back_quietly(client, monkeypatch):
    from app.documents import ai
    from app.services import assistant
    fake = ai.FakeProvider()
    fake.canned_answer = {"coverage": "supported", "conflicts": [],
                          "paragraphs": [{"text": "Within 10 months of the year end.", "source_ids": ["K1"]}]}
    monkeypatch.setattr(assistant.ai, "provider", lambda: fake)
    a = signup(client, "Allowance Church")
    cid = a.first_org()
    q = {"question": "When is the annual return due?", "organisation_id": cid}
    assert a.post("/api/assistant/ask", json=q).json()["mode"] == "ai"
    _set_plan_limit("starter", ai_questions_per_month=1)
    try:
        d = a.post("/api/assistant/ask", json=q).json()
        assert d["mode"] == "excerpts" and any("used up" in n for n in d["notes"])
    finally:
        _set_plan_limit("starter", ai_questions_per_month=100)
