"""Phase 7: plans, subscriptions, invoices, Stripe webhook log and customer support tickets.

Plans are platform reference data (prices and limits are set by platform administrators, never in code).
A subscription belongs to the customer's "billing account" organisation: an independent church, a
denomination (covering its regions, districts and churches) or an adviser practice.
"""
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.base import TimestampMixin, uuid_pk

TIERS = ("starter", "professional", "denomination", "adviser")
INTERVALS = ("month", "year")
# Keys of Plan.limits. None (or a missing key) means no limit.
LIMIT_KEYS = ("users", "churches", "storage_mb", "ai_documents_per_month", "ai_questions_per_month")


def _now() -> datetime:
    return datetime.now(UTC)


class Plan(TimestampMixin, Base):
    __tablename__ = "plans"
    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    tier: Mapped[str] = mapped_column(String(20), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    features: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    limits: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="gbp", nullable=False)
    price_month_pence: Mapped[int] = mapped_column(Integer, nullable=False)
    price_year_pence: Mapped[int] = mapped_column(Integer, nullable=False)
    stripe_price_month: Mapped[str | None] = mapped_column(String(100))
    stripe_price_year: Mapped[str | None] = mapped_column(String(100))
    trial_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class Subscription(TimestampMixin, Base):
    __tablename__ = "subscriptions"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"),
                                                       nullable=False, unique=True)
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plans.id"), nullable=False)
    interval: Mapped[str] = mapped_column(String(10), default="month", nullable=False)
    # trialing | active | past_due | cancelled | incomplete
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    # stripe (card payments managed by Stripe) | manual (trial, invoice or bank transfer handled by the platform)
    billing_method: Mapped[str] = mapped_column(String(10), default="manual", nullable=False)
    trial_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stripe_customer_id: Mapped[str | None] = mapped_column(String(100), index=True)
    stripe_subscription_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    notes: Mapped[str | None] = mapped_column(Text)


class Invoice(Base):
    """A bill to a customer: copied from Stripe's webhooks, or recorded by a platform administrator."""

    __tablename__ = "billing_invoices"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    subscription_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("subscriptions.id", ondelete="SET NULL"))
    source: Mapped[str] = mapped_column(String(10), nullable=False)  # stripe | manual
    number: Mapped[str | None] = mapped_column(String(60))
    description: Mapped[str | None] = mapped_column(Text)
    amount_pence: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="gbp", nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # draft | open | paid | void | uncollectible
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hosted_url: Mapped[str | None] = mapped_column(String(500))
    pdf_url: Mapped[str | None] = mapped_column(String(500))
    stripe_invoice_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, server_default=func.now(), nullable=False)


class StripeEvent(Base):
    """Webhook events already handled, so a retried delivery is never applied twice."""

    __tablename__ = "stripe_events"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    type: Mapped[str] = mapped_column(String(100), nullable=False)
    outcome: Mapped[str] = mapped_column(String(40), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, server_default=func.now(), nullable=False)


class SupportTicket(TimestampMixin, Base):
    __tablename__ = "support_tickets"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    reference: Mapped[int] = mapped_column(Integer, unique=True, nullable=False, server_default=text("nextval('support_ticket_ref_seq')"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)  # account | billing | registration | documents | technical | data_protection | other
    priority: Mapped[str] = mapped_column(String(10), default="normal", nullable=False)  # low | normal | high | urgent
    status: Mapped[str] = mapped_column(String(20), default="open", nullable=False)  # open | waiting_on_customer | resolved | closed
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SupportMessage(Base):
    __tablename__ = "support_messages"
    id: Mapped[uuid.UUID] = uuid_pk()
    ticket_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False)
    author_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    from_support: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Internal notes are for the support team only; the database hides them from customers.
    internal: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, server_default=func.now(), nullable=False)
