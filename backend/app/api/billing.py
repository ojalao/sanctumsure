"""Phase 7 API: plans, a customer's subscription and invoices, Stripe checkout and webhooks."""
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, get_db
from app.db import system_session
from app.models import Invoice, Organisation, Plan, Subscription, User
from app.security.rbac import P, permissions_for
from app.services import audit, billing, stripe_billing
from app.services.access import require

log = logging.getLogger(__name__)
router = APIRouter(tags=["billing"])


def _inv_out(i: Invoice) -> dict:
    return {"id": str(i.id), "number": i.number, "description": i.description, "amount_pence": i.amount_pence,
            "currency": i.currency, "status": i.status, "source": i.source,
            "period_start": i.period_start.isoformat() if i.period_start else None,
            "period_end": i.period_end.isoformat() if i.period_end else None, "issued_at": i.issued_at.isoformat(),
            "paid_at": i.paid_at.isoformat() if i.paid_at else None, "hosted_url": i.hosted_url, "pdf_url": i.pdf_url}


@router.get("/api/plans")
def plans(db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> list[dict]:
    return [billing._plan_out(p) for p in db.scalars(select(Plan).where(Plan.active.is_(True)).order_by(Plan.sort_order)).all()]


@router.get("/api/orgs/{org_id}/billing")
def billing_summary(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    org, roles = require(db, user.id, org_id, P.org_view)
    acct = billing.account_for(org.id)
    own = acct.org_id == org.id
    can_manage = own and P.billing_manage in permissions_for(roles)
    invoices = []
    if own and can_manage:
        invoices = [_inv_out(i) for i in db.scalars(select(Invoice).where(Invoice.organisation_id == org.id)
                                                    .order_by(Invoice.issued_at.desc()).limit(50)).all()]
    return {"organisation_id": str(org.id), "covered_by_this_organisation": own,
            # A church covered by its denomination sees which plan applies, not the denomination's bills.
            "account": {"name": acct.org_name if own else None, "type": acct.org_type},
            "status": acct.status, "in_good_standing": acct.in_good_standing, "plan": acct.plan,
            "subscription": acct.subscription if own else None,
            "limits": acct.limits, "usage": acct.usage if own else {},
            "can_manage": can_manage, "card_payments_available": stripe_billing.configured(), "invoices": invoices}


class CheckoutIn(BaseModel):
    plan_code: str
    interval: str = "month"


def _own_sub(db: Session, user: User, org_id: uuid.UUID) -> tuple[Organisation, Subscription]:
    org, _ = require(db, user.id, org_id, P.billing_manage)
    sub = db.scalars(select(Subscription).where(Subscription.organisation_id == org.id)).first()
    if not sub:
        raise HTTPException(404, "This organisation doesn't have its own subscription")
    return org, sub


@router.post("/api/orgs/{org_id}/billing/checkout")
def checkout(org_id: uuid.UUID, body: CheckoutIn, request: Request, db: Session = Depends(get_db, scope="function"),
             user: User = Depends(current_user)) -> dict:
    org, sub = _own_sub(db, user, org_id)
    if body.interval not in ("month", "year"):
        raise HTTPException(422, "Interval must be month or year")
    plan = db.scalars(select(Plan).where(Plan.code == body.plan_code, Plan.active.is_(True))).first()
    if not plan:
        raise HTTPException(404, "Unknown plan")
    if sub.billing_method == "stripe" and sub.stripe_subscription_id and sub.status != "cancelled":
        raise HTTPException(409, "You already pay by card. Use 'Manage card and plan' to change plan.")
    try:
        # Stripe ids are written by a trusted job: customers can read but not change their subscription row.
        with system_session() as sdb:
            ssub = sdb.get(Subscription, sub.id)
            url = stripe_billing.checkout_url(sdb, ssub, plan, body.interval, user.email, org.name)
    except stripe_billing.BillingNotConfigured as e:
        raise HTTPException(409, f"{e}. Contact SanctumSure support to arrange payment by invoice.") from None
    audit.record(db, action="billing.checkout_started", entity_type="subscription", entity_id=sub.id, organisation_id=org.id,
                 actor_user_id=user.id, after={"plan": plan.code, "interval": body.interval}, ip=client_ip(request))
    return {"url": url}


@router.post("/api/orgs/{org_id}/billing/portal")
def portal(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    _, sub = _own_sub(db, user, org_id)
    try:
        return {"url": stripe_billing.portal_url(sub)}
    except stripe_billing.BillingNotConfigured as e:
        raise HTTPException(409, str(e)) from None


class CancelIn(BaseModel):
    cancel: bool = True


@router.post("/api/orgs/{org_id}/billing/cancel")
def cancel(org_id: uuid.UUID, body: CancelIn, request: Request, db: Session = Depends(get_db, scope="function"),
           user: User = Depends(current_user)) -> dict:
    """Cancel at the end of the current period (or trial), or undo that. Records are never deleted by this."""
    org, sub = _own_sub(db, user, org_id)
    if sub.status == "cancelled":
        raise HTTPException(409, "This subscription has already ended")
    if sub.billing_method == "stripe" and sub.stripe_subscription_id:
        try:
            stripe_billing.set_cancel_at_period_end(sub, body.cancel)
        except stripe_billing.BillingNotConfigured as e:
            raise HTTPException(409, str(e)) from None
    with system_session() as sdb:
        ssub = sdb.get(Subscription, sub.id)
        ssub.cancel_at_period_end = body.cancel  # Stripe's webhook will confirm the same state
    audit.record(db, action="billing.cancel_requested" if body.cancel else "billing.cancel_undone", entity_type="subscription",
                 entity_id=sub.id, organisation_id=org.id, actor_user_id=user.id, ip=client_ip(request))
    db.expire_all()
    return billing_summary(org_id, db, user)


@router.post("/api/billing/webhook")
async def webhook(request: Request) -> dict:
    if not stripe_billing.configured():
        raise HTTPException(404, "Not found")
    payload = await request.body()
    try:
        event = stripe_billing.verify(payload, request.headers.get("stripe-signature"))
    except Exception:  # bad payload or signature: never apply it
        log.warning("Rejected a Stripe webhook with an invalid signature")
        raise HTTPException(400, "Invalid signature") from None
    with system_session() as db:
        outcome = stripe_billing.handle_event(db, event)
        audit.record(db, action="billing.webhook", entity_type="stripe_event", entity_id=None,
                     after={"type": event.get("type"), "id": event.get("id"), "outcome": outcome})
    return {"received": True, "outcome": outcome}

