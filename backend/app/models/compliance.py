"""Phase 5: annual compliance years, governance records, safeguarding oversight, serious incident
log, risk register, insurance and reminder bookkeeping.

Safeguarding records hold oversight information only (who leads, when the policy was reviewed,
when training happened, what actions are outstanding). They never hold case details or anything
about victims, children or alleged perpetrators.
"""
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.base import TimestampMixin, uuid_pk


def _now() -> datetime:
    return datetime.now(UTC)


class ComplianceYear(TimestampMixin, Base):
    """One financial year's annual compliance cycle (16 steps, spec section 13)."""

    __tablename__ = "compliance_years"
    __table_args__ = (UniqueConstraint("organisation_id", "year_end", name="uq_compliance_years_org_year_end"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    year_end: Mapped[date] = mapped_column(Date, nullable=False)
    # open | awaiting_approval | approved | submitted | archived | scheduled (next year, not opened yet)
    status: Mapped[str] = mapped_column(String(30), default="open", nullable=False)
    steps: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)  # step key -> {status, by, at, note, evidence}
    duties: Mapped[dict | None] = mapped_column(JSONB)  # snapshot of the duties result and the rule set used
    registered_at_open: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    deadline: Mapped[date | None] = mapped_column(Date)  # Commission filing deadline, when one applies
    accounts_document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("document_records.id", ondelete="SET NULL"))
    examiner_report_document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("document_records.id", ondelete="SET NULL"))
    tar_document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("document_records.id", ondelete="SET NULL"))
    tar_sections: Mapped[list | None] = mapped_column(JSONB)  # [{key, heading, text, evidence: [...], placeholder}]
    tar_status: Mapped[str | None] = mapped_column(String(20))  # draft | reviewed
    return_answers: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    pack_hash: Mapped[str | None] = mapped_column(String(64))
    approval_rule: Mapped[str] = mapped_column(String(20), default="majority", nullable=False)
    submitted_on: Mapped[date | None] = mapped_column(Date)
    submission_reference: Mapped[str | None] = mapped_column(String(120))
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    opened_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class ComplianceApproval(Base):
    """A trustee's decision on one revision of the year's compliance pack."""

    __tablename__ = "compliance_approvals"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    compliance_year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("compliance_years.id", ondelete="CASCADE"), nullable=False, index=True)
    trustee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trustees.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    pack_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    decision: Mapped[str] = mapped_column(String(30), nullable=False)  # approved | changes_requested
    comment: Mapped[str | None] = mapped_column(Text)
    signed_name: Mapped[str] = mapped_column(String(200), nullable=False)
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, server_default=func.now(), nullable=False)


class GovernancePolicy(TimestampMixin, Base):
    __tablename__ = "governance_policies"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    policy_type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("document_records.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)  # draft | adopted | retired
    adopted_on: Mapped[date | None] = mapped_column(Date)
    last_reviewed_on: Mapped[date | None] = mapped_column(Date)
    review_due: Mapped[date | None] = mapped_column(Date)
    from_template: Mapped[str | None] = mapped_column(String(60))  # template key, when started from an example
    owner_name: Mapped[str | None] = mapped_column(String(200))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class PolicyReview(Base):
    __tablename__ = "policy_reviews"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    policy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("governance_policies.id", ondelete="CASCADE"), nullable=False, index=True)
    reviewed_on: Mapped[date] = mapped_column(Date, nullable=False)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)  # no_change | updated
    notes: Mapped[str | None] = mapped_column(Text)
    approved_at_meeting_on: Mapped[date | None] = mapped_column(Date)
    next_review_due: Mapped[date | None] = mapped_column(Date)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, server_default=func.now(), nullable=False)


class SafeguardingOversight(TimestampMixin, Base):
    """Oversight facts only. No case details, no information about victims, children or alleged perpetrators."""

    __tablename__ = "safeguarding_oversight"
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), primary_key=True)
    lead_name: Mapped[str | None] = mapped_column(String(200))
    lead_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    deputy_name: Mapped[str | None] = mapped_column(String(200))
    trustee_lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("trustees.id", ondelete="SET NULL"))
    policy_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("governance_policies.id", ondelete="SET NULL"))
    last_training_on: Mapped[date | None] = mapped_column(Date)
    last_trustee_review_on: Mapped[date | None] = mapped_column(Date)
    actions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)  # [{id, text, due, done_on}]
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class SeriousIncident(TimestampMixin, Base):
    """A matter the trustees are considering under the Commission's serious incident guidance.

    The platform never decides whether it must be reported: the trustees record their decision and
    reason. Descriptions must not name or identify people.
    """

    __tablename__ = "serious_incidents"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    became_aware_on: Mapped[date] = mapped_column(Date, nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    summary: Mapped[str] = mapped_column(String(600), nullable=False)
    # under_consideration | reported | decided_not_reportable
    status: Mapped[str] = mapped_column(String(30), default="under_consideration", nullable=False)
    reported_on: Mapped[date | None] = mapped_column(Date)
    commission_reference: Mapped[str | None] = mapped_column(String(120))
    other_bodies_notified: Mapped[str | None] = mapped_column(String(300))
    decision_reason: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class RiskEntry(TimestampMixin, Base):
    __tablename__ = "risk_register"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    likelihood: Mapped[int] = mapped_column(Integer, nullable=False)  # 1-5
    impact: Mapped[int] = mapped_column(Integer, nullable=False)  # 1-5
    controls: Mapped[str | None] = mapped_column(Text)
    owner_name: Mapped[str | None] = mapped_column(String(200))
    review_due: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="open", nullable=False)  # open | closed


class InsuranceRecord(TimestampMixin, Base):
    __tablename__ = "insurance_records"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    cover_type: Mapped[str] = mapped_column(String(60), nullable=False)
    insurer: Mapped[str | None] = mapped_column(String(200))
    starts_on: Mapped[date | None] = mapped_column(Date)
    expires_on: Mapped[date] = mapped_column(Date, nullable=False)
    document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("document_records.id", ondelete="SET NULL"))
    notes: Mapped[str | None] = mapped_column(Text)


class ComplianceSettings(TimestampMixin, Base):
    """Per-church reminder choices. Empty recipient list means: the default roles."""

    __tablename__ = "compliance_settings"
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), primary_key=True)
    recipient_user_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    email_reminders: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    policy_review_months: Mapped[int | None] = mapped_column(Integer)  # overrides the platform default when set


class ReminderLog(Base):
    """One reminder sent, so the scheduler never sends the same one twice."""

    __tablename__ = "reminder_log"
    __table_args__ = (UniqueConstraint("subject_type", "subject_id", "due_on", "offset_days", name="uq_reminder_once"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_type: Mapped[str] = mapped_column(String(40), nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    due_on: Mapped[date] = mapped_column(Date, nullable=False)
    offset_days: Mapped[int] = mapped_column(Integer, nullable=False)
    recipients: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, server_default=func.now(), nullable=False)
