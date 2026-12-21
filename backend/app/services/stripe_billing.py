"""Stripe integration: Checkout for new card subscriptions, the Billing Portal for changes, cancellation,
and webhooks that keep our subscription and invoice records in step.

Configured only when STRIPE_SECRET_KEY and STRIPE_WEBHOOK_SECRET are set and a plan has Stripe price ids.
Without them SanctumSure says card payments aren't set up and platform administrators manage subscriptions
by hand (trials, invoices or bank transfer). Nothing pretends a payment was taken.

Webhook handling never calls Stripe back: it uses the event payload, checks the signature, and records each
event id so a retried delivery is applied once. Both the newer and older Stripe payload shapes are read
(period end on subscription items or on the subscription; invoice subscription under parent or top level).
"""
import logging
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Invoice, Notification, Membership, Plan, StripeEvent, Subscription

log = logging.getLogger(__name__)
STATUS_MAP = {"trialing": "trialing", "active": "active", "past_due": "past_due", "unpaid": "past_due",
              "canceled": "cancelled", "incomplete": "incomplete", "incomplete_expired": "cancelled", "paused": "past_due"}


class BillingNotConfigured(RuntimeError):
    pass


def configured() -> bool:
    s = get_settings()
    return bool(s.stripe_secret_key and s.stripe_webhook_secret)


def client():
    if not configured():
        raise BillingNotConfigured("Card payments are not set up on this platform yet")
    import stripe  # imported lazily: the app runs without Stripe configured

    return stripe.StripeClient(get_settings().stripe_secret_key)


def _ts(v) -> datetime | None:
    return datetime.fromtimestamp(int(v), UTC) if v else None


def _d(v) -> date | None:
    return _ts(v).date() if v else None


def checkout_url(db: Session, sub: Subscription, plan: Plan, interval: str, email: str, org_name: str) -> str:
    price = plan.stripe_price_month if interval == "month" else plan.stripe_price_year
    if not price:
        raise BillingNotConfigured(f"The {plan.name} plan can't be paid by card yet")
    c = client()
    if not sub.stripe_customer_id:
        cust = c.v1.customers.create(params={"email": email, "name": org_name,
                                             "metadata": {"sanctumsure_organisation_id": str(sub.organisation_id)}})
        sub.stripe_customer_id = cust.id
    base = get_settings().app_base_url.rstrip("/")
    session = c.v1.checkout.sessions.create(params={
        "mode": "subscription", "customer": sub.stripe_customer_id, "client_reference_id": str(sub.id),
        "line_items": [{"price": price, "quantity": 1}],
        "subscription_data": {"metadata": {"sanctumsure_subscription_id": str(sub.id), "plan_code": plan.code,
                                           "interval": interval}},
        "success_url": f"{base}/app/billing?checkout=success", "cancel_url": f"{base}/app/billing?checkout=cancelled",
    })
    return session.url


def portal_url(sub: Subscription) -> str:
    if not sub.stripe_customer_id:
        raise BillingNotConfigured("This account doesn't pay by card")
    base = get_settings().app_base_url.rstrip("/")
    return client().v1.billing_portal.sessions.create(params={"customer": sub.stripe_customer_id,
                                                               "return_url": f"{base}/app/billing"}).url


def set_cancel_at_period_end(sub: Subscription, cancel: bool) -> None:
    client().v1.subscriptions.update(sub.stripe_subscription_id, params={"cancel_at_period_end": cancel})


def verify(payload: bytes, signature: str | None) -> dict:
    """Check the Stripe-Signature header. Raises ValueError (bad payload) or a signature error."""
    import stripe

    event = stripe.Webhook.construct_event(payload, signature, get_settings().stripe_webhook_secret)
    return event.to_dict() if hasattr(event, "to_dict") else dict(event)


# ---------- webhook handling (system session) ----------

def _sub_by_stripe(db: Session, obj: dict) -> Subscription | None:
    meta = obj.get("metadata") or {}
    if meta.get("sanctumsure_subscription_id"):
        try:
            s = db.get(Subscription, uuid.UUID(meta["sanctumsure_subscription_id"]))
            if s:
                return s
        except ValueError:
            pass
    if obj.get("id"):
        s = db.scalars(select(Subscription).where(Subscription.stripe_subscription_id == obj["id"])).first()
        if s:
            return s
    if obj.get("customer"):
        return db.scalars(select(Subscription).where(Subscription.stripe_customer_id == obj["customer"])).first()
    return None


def _period_end(obj: dict) -> datetime | None:
    items = ((obj.get("items") or {}).get("data")) or []
    ends = [i.get("current_period_end") for i in items if i.get("current_period_end")]
    return _ts(max(ends)) if ends else _ts(obj.get("current_period_end"))


def _notify_admins(db: Session, sub: Subscription, title: str, body: str) -> None:
    for uid in db.scalars(select(Membership.user_id).where(
            Membership.organisation_id == sub.organisation_id, Membership.status == "active",
            Membership.role.in_(["church_admin", "denomination_admin"]))).unique():
        db.add(Notification(user_id=uid, organisation_id=sub.organisation_id, kind="billing", title=title, body=body,
                            link="/app/billing"))


def _apply_subscription(db: Session, obj: dict, deleted: bool = False) -> str:
    sub = _sub_by_stripe(db, obj)
    if not sub:
        return "unknown_subscription"
    meta = obj.get("metadata") or {}
    if meta.get("plan_code"):
        plan = db.scalars(select(Plan).where(Plan.code == meta["plan_code"])).first()
        if plan:
            sub.plan_id = plan.id
    else:  # identify the plan from the price, if it is one of ours
        price = (((obj.get("items") or {}).get("data") or [{}])[0].get("price") or {}).get("id")
        if price:
            plan = db.scalars(select(Plan).where((Plan.stripe_price_month == price) | (Plan.stripe_price_year == price))).first()
            if plan:
                sub.plan_id, sub.interval = plan.id, "month" if plan.stripe_price_month == price else "year"
    if meta.get("interval") in ("month", "year"):
        sub.interval = meta["interval"]
    previous = sub.status
    sub.stripe_subscription_id = obj.get("id") or sub.stripe_subscription_id
    sub.stripe_customer_id = obj.get("customer") or sub.stripe_customer_id
    sub.billing_method = "stripe"
    sub.status = "cancelled" if deleted else STATUS_MAP.get(obj.get("status", ""), "incomplete")
    sub.cancel_at_period_end = bool(obj.get("cancel_at_period_end"))
    sub.current_period_end = _period_end(obj) or sub.current_period_end
    sub.trial_ends_at = _ts(obj.get("trial_end")) if obj.get("trial_end") else (None if sub.status == "active" else sub.trial_ends_at)
    if sub.status == "cancelled":
        sub.cancelled_at = _ts(obj.get("canceled_at") or obj.get("ended_at")) or datetime.now(UTC)
    if sub.status == "past_due" and previous != "past_due":
        _notify_admins(db, sub, "Payment problem with your subscription",
                       "Stripe couldn't take your last payment. Update your card details to keep full access.")
    return "applied"


def _invoice_sub_id(obj: dict) -> str | None:
    parent = (obj.get("parent") or {}).get("subscription_details") or {}
    return parent.get("subscription") or obj.get("subscription")


def _apply_invoice(db: Session, obj: dict) -> str:
    stripe_sub = _invoice_sub_id(obj)
    sub = None
    if stripe_sub:
        sub = db.scalars(select(Subscription).where(Subscription.stripe_subscription_id == stripe_sub)).first()
    if not sub and obj.get("customer"):
        sub = db.scalars(select(Subscription).where(Subscription.stripe_customer_id == obj["customer"])).first()
    if not sub:
        return "unknown_customer"
    inv = db.scalars(select(Invoice).where(Invoice.stripe_invoice_id == obj["id"])).first()
    if not inv:
        inv = Invoice(organisation_id=sub.organisation_id, subscription_id=sub.id, source="stripe",
                      stripe_invoice_id=obj["id"], amount_pence=0, status="draft")
        db.add(inv)
    lines = ((obj.get("lines") or {}).get("data")) or []
    period = (lines[0].get("period") if lines else None) or {}
    inv.number = obj.get("number")
    inv.description = (lines[0].get("description") if lines else None) or "Subscription"
    inv.amount_pence = int(obj.get("amount_due") or obj.get("total") or 0)
    inv.currency = obj.get("currency") or "gbp"
    inv.status = obj.get("status") or "open"
    inv.period_start, inv.period_end = _d(period.get("start") or obj.get("period_start")), _d(period.get("end") or obj.get("period_end"))
    inv.issued_at = _ts(obj.get("created")) or datetime.now(UTC)
    paid_at = ((obj.get("status_transitions") or {}).get("paid_at"))
    inv.paid_at = _ts(paid_at) if paid_at else (datetime.now(UTC) if inv.status == "paid" and not inv.paid_at else inv.paid_at)
    inv.hosted_url, inv.pdf_url = obj.get("hosted_invoice_url"), obj.get("invoice_pdf")
    return "applied"


def _apply_checkout(db: Session, obj: dict) -> str:
    ref = obj.get("client_reference_id")
    sub = None
    try:
        sub = db.get(Subscription, uuid.UUID(ref)) if ref else None
    except ValueError:
        sub = None
    if not sub:
        return "unknown_subscription"
    sub.stripe_customer_id = obj.get("customer") or sub.stripe_customer_id
    if obj.get("subscription"):
        sub.stripe_subscription_id = obj["subscription"] if isinstance(obj["subscription"], str) else obj["subscription"].get("id")
    sub.billing_method = "stripe"
    return "applied"


HANDLERS = {
    "checkout.session.completed": _apply_checkout,
    "customer.subscription.created": _apply_subscription,
    "customer.subscription.updated": _apply_subscription,
    "customer.subscription.deleted": lambda db, o: _apply_subscription(db, o, deleted=True),
    "invoice.finalized": _apply_invoice,
    "invoice.paid": _apply_invoice,
    "invoice.payment_failed": _apply_invoice,
    "invoice.voided": _apply_invoice,
    "invoice.marked_uncollectible": _apply_invoice,
}


def handle_event(db: Session, event: dict) -> str:
    """Apply one verified event exactly once. Returns the outcome recorded."""
    if db.get(StripeEvent, event["id"]):
        return "duplicate"
    row = StripeEvent(id=event["id"], type=event.get("type", "")[:100], outcome="received")
    try:
        with db.begin_nested():  # claim the event first, so a concurrent retry can't apply it too
            db.add(row)
    except IntegrityError:
        return "duplicate"
    handler = HANDLERS.get(event.get("type", ""))
    row.outcome = handler(db, event["data"]["object"]) if handler else "ignored"
    return row.outcome
