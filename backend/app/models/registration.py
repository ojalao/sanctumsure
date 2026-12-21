"""Phase 3: trustee declarations, church activities, registration applications,
narrative drafts and trustee approvals."""
import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.base import TimestampMixin, uuid_pk


class TrusteeDeclaration(Base):
    """A trustee's own signed declaration. Never edited: a new one supersedes the old."""

    __tablename__ = "trustee_declarations"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    trustee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trustees.id", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)  # eligibility | conflicts_of_interest
    template_version: Mapped[str] = mapped_column(String(20), nullable=False)
    answers: Mapped[dict] = mapped_column(JSONB, nullable=False)
    statement: Mapped[str] = mapped_column(Text, nullable=False)  # exact wording the trustee agreed to
    outcome: Mapped[str] = mapped_column(String(30), nullable=False)  # clear | needs_review
    signed_name: Mapped[str] = mapped_column(String(200), nullable=False)
    declared_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    declared_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    ip: Mapped[str | None] = mapped_column(String(64))


class ChurchActivity(TimestampMixin, Base):
    """What the church actually does. The only source for activity and public-benefit narratives."""

    __tablename__ = "church_activities"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    frequency: Mapped[str | None] = mapped_column(String(80))
    who_benefits: Mapped[str | None] = mapped_column(Text)
    open_to_public: Mapped[bool | None] = mapped_column(Boolean)
    approximate_attendance: Mapped[int | None] = mapped_column(Integer)
    is_religious: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class RegistrationApplication(TimestampMixin, Base):
    __tablename__ = "registration_applications"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    # draft | awaiting_approval | approved | submitted | registered | refused | withdrawn
    status: Mapped[str] = mapped_column(String(30), default="draft", nullable=False)
    answers: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    sources: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)  # answer key -> where the value came from
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    answers_hash: Mapped[str | None] = mapped_column(String(64))
    approval_rule: Mapped[str] = mapped_column(String(20), default="majority", nullable=False)  # majority | all
    submitted_at: Mapped[date | None] = mapped_column(Date)
    submission_reference: Mapped[str | None] = mapped_column(String(120))
    submission_channel: Mapped[str | None] = mapped_column(String(120))
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    outcome_date: Mapped[date | None] = mapped_column(Date)
    outcome_notes: Mapped[str | None] = mapped_column(Text)
    charity_number: Mapped[str | None] = mapped_column(String(20))
    outcome_evidence_document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("document_records.id", ondelete="SET NULL"))
    outcome_recorded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class NarrativeDraft(Base):
    """A drafted answer (purposes, activities, public benefit...). Every sentence lists its evidence."""

    __tablename__ = "narrative_drafts"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("registration_applications.id", ondelete="CASCADE"), nullable=False, index=True)
    section_key: Mapped[str] = mapped_column(String(60), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    sentences: Mapped[list] = mapped_column(JSONB, nullable=False)  # [{text, evidence: [{type, id, label}]}]
    method: Mapped[str] = mapped_column(String(20), nullable=False)  # template | ai | manual
    model: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)  # draft | approved | superseded
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ApplicationApproval(Base):
    """A trustee's decision on one exact revision of the application (bound by a hash of the answers)."""

    __tablename__ = "application_approvals"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("registration_applications.id", ondelete="CASCADE"), nullable=False, index=True)
    trustee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trustees.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    answers_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)  # approved | changes_requested
    comment: Mapped[str | None] = mapped_column(Text)
    signed_name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    ip: Mapped[str | None] = mapped_column(String(64))
