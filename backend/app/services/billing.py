"""Plans, subscriptions, usage and limits.

Who pays: the "billing account" for any organisation is the nearest organisation at or above it that has
a subscription (an independent church, a denomination covering everything below it, or an adviser
practice). Reading another organisation's subscription and counting usage across an account needs to see
organisations a church user cannot see (RLS), so those reads run in a short system session and return only
a summary: plan, status, limits and counts, never another organisation's records.

What a lapsed subscription does: churches keep full access to read and download their records (they may
need them to meet legal duties). Adding people, uploading new documents and AI features stop until the
subscription is active again.
"""
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import system_session
from app.models import (AIProcessingLog, AssistantQuery, DocumentVersion, Invitation, Membership, Organisation, OrgType,
                        Plan, Subscription)
from app.models.billing import LIMIT_KEYS

ACCOUNT_TYPES = {OrgType.church, OrgType.denomination, OrgType.adviser_practice}
OK_STATUSES = {"trialing", "active", "past_due"}
LIMIT_LABELS = {"users": "people", "churches": "churches", "storage_mb": "MB of document storage",
                "ai_documents_per_month": "AI document readings this month",
                "ai_questions_per_month": "AI answers this month"}


# ---------- seed plans (example prices: a platform administrator sets the real ones) ----------

DEFAULT_PLANS = [
    {"code": "starter", "name": "Starter", "tier": "starter", "sort_order": 1, "price_month_pence": 1200, "price_year_pence": 12000,
     "description": "For a single smaller church getting ready to register and stay compliant.",
     "features": ["One church", "Registration eligibility check", "Document uploads", "AI document reading allowance",
                  "Trustee management", "Registration preparation", "Annual compliance reminders"],
     "limits": {"users": 5, "churches": 1, "storage_mb": 1024, "ai_documents_per_month": 50, "ai_questions_per_month": 100}},
    {"code": "professional", "name": "Professional", "tier": "professional", "sort_order": 2, "price_month_pence": 2900, "price_year_pence": 29000,
     "description": "For larger churches with several people sharing the administration.",
     "features": ["Everything in Starter", "More users", "More AI document reading", "Governance management",
                  "Advanced reporting", "Annual compliance workflow", "Multiple administrative roles"],
     "limits": {"users": 20, "churches": 1, "storage_mb": 5120, "ai_documents_per_month": 250, "ai_questions_per_month": 500}},
    {"code": "denomination", "name": "Denomination", "tier": "denomination", "sort_order": 3, "price_month_pence": 24900, "price_year_pence": 249000,
     "description": "For denominations, regions and networks supporting many churches.",
     "features": ["Many churches", "Central administration", "Bulk onboarding", "Regional management",
                  "Consolidated dashboards", "Bulk reporting", "Delegated permissions"],
     "limits": {"users": 500, "churches": 250, "storage_mb": 51200, "ai_documents_per_month": 2500, "ai_questions_per_month": 5000}},
    {"code": "adviser", "name": "Adviser", "tier": "adviser", "sort_order": 4, "price_month_pence": 9900, "price_year_pence": 99000,
     "description": "For accountants and consultants supporting client churches.",
     "features": ["Several client churches", "Client workspaces", "Adviser permissions", "Document review",
                  "Application preparation", "Compliance reporting"],
     "limits": {"users": 25, "churches": 40, "storage_mb": 20480, "ai_documents_per_month": 1000, "ai_questions_per_month": 2000}},
]


def seed_plans(db: Session) -> int:
    n = 0
    for spec in DEFAULT_PLANS:
        if not db.scalars(select(Plan.id).where(Plan.code == spec["code"])).first():
            db.add(Plan(currency="gbp", trial_days=30, active=True, **spec))
            n += 1
    return n


def start_trial(db: Session, org_id: uuid.UUID, plan_code: str = "starter", now: datetime | None = None) -> Subscription:
    now = now or datetime.now(UTC)
    plan = db.scalars(select(Plan).where(Plan.code == plan_code)).one()
    sub = Subscription(organisation_id=org_id, plan_id=plan.id, interval="month", status="trialing",
                       billing_method="manual", trial_ends_at=now + timedelta(days=plan.trial_days),
                       current_period_end=now + timedelta(days=plan.trial_days), cancel_at_period_end=False)
    db.add(sub)
    return sub


# ---------- accounts ----------

def _ancestors(db: Session, org: Organisation) -> list[Organisation]:
    """The organisation and every organisation above it, nearest first (path is a chain of ids)."""
    ids = [uuid.UUID(p) for p in org.path.strip("/").split("/") if p] if org.path else [org.id]
    rows = {o.id: o for o in db.scalars(select(Organisation).where(Organisation.id.in_(ids))).all()}
    return [rows[i] for i in reversed(ids) if i in rows]


def effective_status(sub: Subscription, now: datetime) -> str:
    """trialing | active | past_due | expired | cancelled | incomplete"""
    if sub.status == "trialing" and sub.trial_ends_at and sub.trial_ends_at <= now:
        return "expired"
    if sub.status == "cancelled":
        return "cancelled"
    if sub.cancel_at_period_end and sub.current_period_end and sub.current_period_end <= now:
        return "expired"
    return sub.status


@dataclass
class Account:
    org_id: uuid.UUID | None
    org_name: str | None
    org_type: str | None
    plan: dict | None
    subscription: dict | None
    status: str  # none | trialing | active | past_due | expired | cancelled | incomplete
    limits: dict = field(default_factory=dict)
    usage: dict = field(default_factory=dict)

    @property
    def in_good_standing(self) -> bool:
        # No subscription yet (records created before billing was introduced, or demo data): no restrictions.
        return self.status == "none" or self.status in OK_STATUSES


def _plan_out(p: Plan) -> dict:
    return {"id": str(p.id), "code": p.code, "name": p.name, "tier": p.tier, "description": p.description,
            "features": p.features, "limits": p.limits, "currency": p.currency,
            "price_month_pence": p.price_month_pence, "price_year_pence": p.price_year_pence,
            "card_payments": bool(p.stripe_price_month or p.stripe_price_year), "trial_days": p.trial_days,
            "active": p.active}


def _sub_out(s: Subscription, now: datetime) -> dict:
    iso = lambda v: v.isoformat() if v else None  # noqa: E731
    return {"id": str(s.id), "status": s.status, "effective_status": effective_status(s, now), "interval": s.interval,
            "billing_method": s.billing_method, "trial_ends_at": iso(s.trial_ends_at),
            "current_period_end": iso(s.current_period_end), "cancel_at_period_end": s.cancel_at_period_end,
            "cancelled_at": iso(s.cancelled_at), "has_stripe_customer": bool(s.stripe_customer_id)}


def _subtree_org_ids(db: Session, account: Organisation) -> list[uuid.UUID]:
    return list(db.scalars(select(Organisation.id).where(Organisation.path.startswith(account.path))).all())


def _client_church_ids(db: Session, practice: Organisation) -> list[uuid.UUID]:
    """Adviser practices: the churches where the practice's people hold adviser access."""
    people = select(Membership.user_id).where(Membership.organisation_id == practice.id, Membership.status == "active")
    return list(db.scalars(select(Membership.organisation_id).join(Organisation, Organisation.id == Membership.organisation_id)
                           .where(Membership.user_id.in_(people), Membership.role == "external_adviser",
                                  Membership.status == "active", Organisation.type == OrgType.church).distinct()).all())


def usage_for(db: Session, account: Organisation, now: datetime) -> dict:
    """Counts for an account. Must run in a system session."""
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    org_ids = _subtree_org_ids(db, account)
    if account.type == OrgType.adviser_practice:
        churches = _client_church_ids(db, account)
        data_orgs = churches
    else:
        churches = list(db.scalars(select(Organisation.id).where(Organisation.id.in_(org_ids),
                                                                 Organisation.type == OrgType.church)).all())
        data_orgs = org_ids
    member_ids = select(Membership.user_id).where(Membership.organisation_id.in_(org_ids), Membership.status == "active")
    users = db.scalar(select(func.count(func.distinct(Membership.user_id))).where(Membership.user_id.in_(member_ids))) or 0
    pending = db.scalar(select(func.count()).select_from(Invitation).where(
        Invitation.organisation_id.in_(org_ids), Invitation.accepted_at.is_(None), Invitation.revoked_at.is_(None),
        Invitation.expires_at > now)) or 0
    storage = db.scalar(select(func.coalesce(func.sum(DocumentVersion.size_bytes), 0)).where(
        DocumentVersion.organisation_id.in_(data_orgs))) or 0
    ai_docs = db.scalar(select(func.count()).select_from(AIProcessingLog).where(
        AIProcessingLog.organisation_id.in_(data_orgs), AIProcessingLog.purpose == "document_extraction",
        AIProcessingLog.created_at >= month_start)) or 0
    ai_q = db.scalar(select(func.count()).select_from(AssistantQuery).where(
        AssistantQuery.organisation_id.in_(data_orgs), AssistantQuery.mode == "ai",
        AssistantQuery.created_at >= month_start)) or 0
    return {"users": int(users) + int(pending), "churches": len(churches), "storage_mb": round(int(storage) / 1048576, 1),
            "ai_documents_per_month": int(ai_docs), "ai_questions_per_month": int(ai_q)}


def account_for(org_id: uuid.UUID, now: datetime | None = None, with_usage: bool = True) -> Account:
    """Billing summary for the account that covers this organisation (trusted read; see module docstring)."""
    now = now or datetime.now(UTC)
    with system_session() as db:
        org = db.get(Organisation, org_id)
        if not org:
            return Account(None, None, None, None, None, "none")
        for o in _ancestors(db, org):
            sub = db.scalars(select(Subscription).where(Subscription.organisation_id == o.id)).first()
            if sub:
                plan = db.get(Plan, sub.plan_id)
                usage = usage_for(db, o, now) if with_usage else {}
                return Account(o.id, o.name, o.type.value, _plan_out(plan), _sub_out(sub, now), effective_status(sub, now),
                               {k: plan.limits.get(k) for k in LIMIT_KEYS}, usage)
        # No subscription anywhere above: the account is the nearest customer-type organisation.
        top = next((o for o in _ancestors(db, org) if o.type in ACCOUNT_TYPES and
                    (o.type != OrgType.church or o.parent_id is None or db.get(Organisation, o.parent_id).type == OrgType.platform)),
                   org)
        return Account(top.id, top.name, top.type.value, None, None, "none", {}, usage_for(db, top, now) if with_usage else {})


def require_capacity(org_id: uuid.UUID, need: str, adding: float = 1, *, soft: bool = False) -> bool:
    """Refuse an action when the subscription has lapsed or the plan's limit would be passed.

    need is a LIMIT_KEYS key, or "write" to check standing only. With soft=True, returns False instead of
    raising (used where the platform falls back quietly, such as AI document reading)."""
    acct = account_for(org_id, with_usage=need != "write")

    def refuse(msg: str) -> bool:
        if soft:
            return False
        raise HTTPException(402, {"message": msg, "code": "billing", "account": acct.org_name})

    if not acct.in_good_standing:
        return refuse("Your subscription has ended, so this can't be done until it is renewed. "
                      "Your records are still available to read and download.")
    if need != "write" and acct.status != "none":
        limit = acct.limits.get(need)
        if limit is not None and acct.usage.get(need, 0) + adding > limit:
            return refuse(f"Your {acct.plan['name']} plan includes {limit:g} {LIMIT_LABELS[need]}. "
                          "Choose a larger plan to go further.")
    return True
