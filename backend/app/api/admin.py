"""Phase 7: platform administration. Overview metrics, customers and their subscriptions, plan settings.

Platform super administrators can change plans and subscriptions. Platform support administrators can
see the overview and customer list (names, plans, counts) but no church records. Aggregates are read in a
system session after the permission check and only totals are returned.
"""
import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, get_db
from app.api.rules import _platform_perms
from app.db import system_session
from app.models import (AIProcessingLog, AssistantQuery, DocumentVersion, Invoice, LoginEvent, Organisation, OrgType, Plan,
                        RegistrationApplication, Subscription, SupportTicket, User)
from app.models.billing import LIMIT_KEYS
from app.security.rbac import P
from app.services import audit, billing

router = APIRouter(prefix="/api/admin", tags=["platform administration"])


def _need(db: Session, user: User, perm: P) -> None:
    if perm not in _platform_perms(db, user):
        raise HTTPException(403, "Only platform administrators can do this")


def _can_view(db: Session, user: User) -> None:
    perms = _platform_perms(db, user)
    if P.platform_admin not in perms and P.support_manage not in perms:
        raise HTTPException(403, "Only platform administrators can do this")


@router.get("/overview")
def overview(db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    _can_view(db, user)
    now = datetime.now(UTC)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    with system_session() as s:
        def count(model, *where):
            return s.scalar(select(func.count()).select_from(model).where(*where)) or 0
        subs = s.execute(select(Subscription, Plan).join(Plan, Plan.id == Subscription.plan_id)).all()
        by_status: dict[str, int] = {}
        by_plan: dict[str, int] = {}
        mrr = 0
        for sub, plan in subs:
            st = billing.effective_status(sub, now)
            by_status[st] = by_status.get(st, 0) + 1
            if st in ("active", "past_due"):
                by_plan[plan.name] = by_plan.get(plan.name, 0) + 1
                mrr += plan.price_month_pence if sub.interval == "month" else round(plan.price_year_pence / 12)
        paid_30 = s.scalar(select(func.coalesce(func.sum(Invoice.amount_pence), 0)).where(
            Invoice.status == "paid", Invoice.paid_at >= now - timedelta(days=30))) or 0
        out = {
            "generated_at": now.isoformat(),
            "customers": {"denominations": count(Organisation, Organisation.type == OrgType.denomination),
                          "adviser_practices": count(Organisation, Organisation.type == OrgType.adviser_practice),
                          "churches": count(Organisation, Organisation.type == OrgType.church),
                          "demo_churches": count(Organisation, Organisation.type == OrgType.church, Organisation.is_demo.is_(True)),
                          "users": count(User), "active_users_30_days": s.scalar(select(func.count(func.distinct(LoginEvent.user_id))).where(
                              LoginEvent.success.is_(True), LoginEvent.created_at >= now - timedelta(days=30))) or 0},
            "subscriptions": {"total": len(subs), "by_status": by_status, "paying_by_plan": by_plan,
                              "monthly_recurring_revenue_pence": mrr, "paid_last_30_days_pence": int(paid_30),
                              "trials_ending_7_days": sum(1 for sub, _ in subs if sub.status == "trialing" and sub.trial_ends_at
                                                          and now < sub.trial_ends_at <= now + timedelta(days=7))},
            "activity": {"documents_stored": count(DocumentVersion),
                         "storage_mb": round((s.scalar(select(func.coalesce(func.sum(DocumentVersion.size_bytes), 0))) or 0) / 1048576, 1),
                         "documents_waiting": count(DocumentVersion, DocumentVersion.processing_status.in_(["queued", "processing"])),
                         "documents_failed_30_days": count(DocumentVersion, DocumentVersion.processing_status == "failed",
                                                           DocumentVersion.created_at >= now - timedelta(days=30)),
                         "ai_document_readings_this_month": count(AIProcessingLog, AIProcessingLog.created_at >= month_start),
                         "assistant_questions_this_month": count(AssistantQuery, AssistantQuery.created_at >= month_start),
                         "applications_by_status": dict(s.execute(select(RegistrationApplication.status, func.count())
                                                                  .group_by(RegistrationApplication.status)).all())},
            "support": {"open": count(SupportTicket, SupportTicket.status.in_(["open", "waiting_on_customer"])),
                        "urgent_open": count(SupportTicket, SupportTicket.status == "open", SupportTicket.priority.in_(["high", "urgent"])),
                        "resolved_30_days": count(SupportTicket, SupportTicket.resolved_at >= now - timedelta(days=30))},
            "system": {"database_mb": round((s.scalar(text("SELECT pg_database_size(current_database())")) or 0) / 1048576, 1)},
        }
    return out


@router.get("/customers")
def customers(db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> list[dict]:
    """Billing accounts: every organisation with a subscription, plus independent churches and denominations without one."""
    _can_view(db, user)
    now = datetime.now(UTC)
    out = []
    with system_session() as s:
        root = s.scalars(select(Organisation).where(Organisation.type == OrgType.platform)).one()
        subs = {sub.organisation_id: (sub, plan) for sub, plan in s.execute(
            select(Subscription, Plan).join(Plan, Plan.id == Subscription.plan_id)).all()}
        accounts = s.scalars(select(Organisation).where(
            (Organisation.id.in_(list(subs))) | ((Organisation.parent_id == root.id) & (Organisation.type != OrgType.platform)))
            .order_by(Organisation.name)).all()
        for o in accounts:
            sub, plan = subs.get(o.id, (None, None))
            usage = billing.usage_for(s, o, now)
            out.append({"organisation_id": str(o.id), "name": o.name, "type": o.type.value, "is_demo": o.is_demo,
                        "plan": plan.name if plan else None, "plan_code": plan.code if plan else None,
                        "status": billing.effective_status(sub, now) if sub else "none",
                        "billing_method": sub.billing_method if sub else None, "interval": sub.interval if sub else None,
                        "trial_ends_at": sub.trial_ends_at.isoformat() if sub and sub.trial_ends_at else None,
                        "current_period_end": sub.current_period_end.isoformat() if sub and sub.current_period_end else None,
                        "cancel_at_period_end": sub.cancel_at_period_end if sub else False,
                        "usage": usage, "limits": {k: plan.limits.get(k) for k in LIMIT_KEYS} if plan else {},
                        "over_limit": [k for k in LIMIT_KEYS if plan and plan.limits.get(k) is not None
                                       and usage.get(k, 0) > plan.limits[k]]})
    return out


class SubscriptionIn(BaseModel):
    plan_code: str
    interval: str = "month"
    status: str = Field(pattern="^(trialing|active|past_due|cancelled)$")
    trial_ends_at: datetime | None = None
    current_period_end: datetime | None = None
    note: str = Field(min_length=5, max_length=1000)


@router.put("/customers/{org_id}/subscription")
def set_subscription(org_id: uuid.UUID, body: SubscriptionIn, request: Request, db: Session = Depends(get_db, scope="function"),
                     user: User = Depends(current_user)) -> dict:
    """For customers paying by invoice or bank transfer, trial extensions and corrections. Card subscriptions are
    changed in Stripe and arrive by webhook, so they can't be edited here."""
    _need(db, user, P.platform_admin)
    org = db.get(Organisation, org_id)
    if not org or org.type not in billing.ACCOUNT_TYPES:
        raise HTTPException(404, "Not a customer organisation")
    plan = db.scalars(select(Plan).where(Plan.code == body.plan_code)).first()
    if not plan or body.interval not in ("month", "year"):
        raise HTTPException(422, "Unknown plan or interval")
    sub = db.scalars(select(Subscription).where(Subscription.organisation_id == org.id)).first()
    if sub and sub.billing_method == "stripe" and sub.status != "cancelled":
        raise HTTPException(409, "This customer pays by card: change the subscription in Stripe")
    if body.status == "trialing" and not body.trial_ends_at:
        raise HTTPException(422, "A trial needs an end date")
    before = {"plan_id": str(sub.plan_id), "status": sub.status} if sub else None
    if not sub:
        sub = Subscription(organisation_id=org.id, plan_id=plan.id, billing_method="manual", status=body.status,
                           cancel_at_period_end=False)
        db.add(sub)
    sub.plan_id, sub.interval, sub.status, sub.billing_method = plan.id, body.interval, body.status, "manual"
    sub.trial_ends_at = body.trial_ends_at if body.status == "trialing" else None
    sub.current_period_end = body.current_period_end or body.trial_ends_at
    sub.cancelled_at = datetime.now(UTC) if body.status == "cancelled" else None
    sub.notes = ((sub.notes + "\n") if sub.notes else "") + f"{date.today().isoformat()}: {body.note}"
    db.flush()
    audit.record(db, action="billing.subscription_set", entity_type="subscription", entity_id=sub.id, organisation_id=org.id,
                 actor_user_id=user.id, before=before, after={"plan": plan.code, "status": body.status, "note": body.note},
                 ip=client_ip(request))
    return {"ok": True, "subscription": billing._sub_out(sub, datetime.now(UTC))}


class ManualInvoiceIn(BaseModel):
    description: str = Field(min_length=3, max_length=500)
    amount_pence: int = Field(ge=0, le=100_000_000)
    period_start: date | None = None
    period_end: date | None = None
    paid: bool = False
    number: str | None = Field(default=None, max_length=60)


@router.post("/customers/{org_id}/invoices", status_code=201)
def record_invoice(org_id: uuid.UUID, body: ManualInvoiceIn, request: Request, db: Session = Depends(get_db, scope="function"),
                   user: User = Depends(current_user)) -> dict:
    """Records an invoice raised outside Stripe (for example paid by bank transfer). It doesn't send anything."""
    _need(db, user, P.platform_admin)
    sub = db.scalars(select(Subscription).where(Subscription.organisation_id == org_id)).first()
    if not sub:
        raise HTTPException(404, "This customer has no subscription")
    now = datetime.now(UTC)
    inv = Invoice(organisation_id=org_id, subscription_id=sub.id, source="manual", number=body.number,
                  description=body.description, amount_pence=body.amount_pence, currency="gbp",
                  status="paid" if body.paid else "open", period_start=body.period_start, period_end=body.period_end,
                  issued_at=now, paid_at=now if body.paid else None)
    db.add(inv)
    db.flush()
    audit.record(db, action="billing.invoice_recorded", entity_type="invoice", entity_id=inv.id, organisation_id=org_id,
                 actor_user_id=user.id, after={"amount_pence": body.amount_pence, "paid": body.paid}, ip=client_ip(request))
    return {"id": str(inv.id), "status": inv.status}


@router.get("/customers/{org_id}/invoices")
def customer_invoices(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> list[dict]:
    _need(db, user, P.platform_admin)
    from app.api.billing import _inv_out
    return [_inv_out(i) for i in db.scalars(select(Invoice).where(Invoice.organisation_id == org_id)
                                            .order_by(Invoice.issued_at.desc()).limit(50)).all()]


@router.post("/invoices/{invoice_id}/paid")
def mark_paid(invoice_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"),
              user: User = Depends(current_user)) -> dict:
    _need(db, user, P.platform_admin)
    inv = db.get(Invoice, invoice_id)
    if not inv or inv.source != "manual":
        raise HTTPException(404, "No manual invoice with that id (card invoices are updated by Stripe)")
    inv.status, inv.paid_at = "paid", datetime.now(UTC)
    audit.record(db, action="billing.invoice_paid", entity_type="invoice", entity_id=inv.id, organisation_id=inv.organisation_id,
                 actor_user_id=user.id, ip=client_ip(request))
    return {"id": str(inv.id), "status": inv.status}


@router.get("/plans")
def all_plans(db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> list[dict]:
    _can_view(db, user)
    return [{**billing._plan_out(p), "stripe_price_month": p.stripe_price_month, "stripe_price_year": p.stripe_price_year}
            for p in db.scalars(select(Plan).order_by(Plan.sort_order)).all()]


class PlanIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(min_length=5, max_length=2000)
    features: list[str]
    limits: dict[str, float | None]
    price_month_pence: int = Field(ge=0, le=10_000_000)
    price_year_pence: int = Field(ge=0, le=100_000_000)
    stripe_price_month: str | None = Field(default=None, pattern=r"^price_[A-Za-z0-9]+$")
    stripe_price_year: str | None = Field(default=None, pattern=r"^price_[A-Za-z0-9]+$")
    trial_days: int = Field(ge=0, le=365)
    active: bool = True


@router.put("/plans/{code}")
def update_plan(code: str, body: PlanIn, request: Request, db: Session = Depends(get_db, scope="function"),
                user: User = Depends(current_user)) -> dict:
    _need(db, user, P.platform_admin)
    plan = db.scalars(select(Plan).where(Plan.code == code)).first()
    if not plan:
        raise HTTPException(404, "Unknown plan")
    bad = set(body.limits) - set(LIMIT_KEYS)
    if bad or any(v is not None and v < 0 for v in body.limits.values()):
        raise HTTPException(422, f"Limits must be {', '.join(LIMIT_KEYS)} with values of 0 or more (or empty for no limit)")
    before = billing._plan_out(plan)
    for k, v in body.model_dump().items():
        setattr(plan, k, v)
    audit.record(db, action="billing.plan_updated", entity_type="plan", entity_id=plan.id, actor_user_id=user.id,
                 before=before, after=billing._plan_out(plan), ip=client_ip(request))
    return billing._plan_out(plan)
