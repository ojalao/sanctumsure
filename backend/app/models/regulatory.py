"""Phase 6: regulatory knowledge base, source monitoring and regulatory updates.

Sources, their versions, knowledge entries and updates are platform-wide reference data:
every signed-in user can read them; only the system or a regulatory administrator can
change them (enforced by RLS). Flags that tell a church to review its records are
tenant data, isolated like everything else a church holds.
"""
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import (Boolean, Computed, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint,
                        func)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.base import TimestampMixin, uuid_pk

PUBLISHERS = {"charity_commission", "gov_uk", "legislation_gov_uk", "ico", "hmrc", "denomination"}
WORKFLOWS = {"eligibility", "registration", "trustees", "annual_compliance", "accounts", "governance", "safeguarding",
             "serious_incidents", "data_protection"}


def _now() -> datetime:
    return datetime.now(UTC)


class RegulatorySource(TimestampMixin, Base):
    __tablename__ = "regulatory_sources"
    id: Mapped[uuid.UUID] = uuid_pk()
    key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    publisher: Mapped[str] = mapped_column(String(40), nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    # How the monitor reads it: govuk_content (GOV.UK Content API) | manual (checked by a person)
    monitor_method: Mapped[str] = mapped_column(String(30), nullable=False)
    monitor_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    workflows: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    rule_keys: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    # Date the publisher last says it changed the page, and when we last looked.
    publisher_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_check_status: Mapped[str | None] = mapped_column(String(30))  # unchanged | changed | error | baseline
    last_check_error: Mapped[str | None] = mapped_column(Text)
    # When a person last confirmed that our knowledge entries match the source.
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    chunks: Mapped[list["KnowledgeChunk"]] = relationship(back_populates="source")


class SourceVersion(Base):
    """A snapshot of what the publisher showed at one check. Kept for comparison and audit."""

    __tablename__ = "source_versions"
    id: Mapped[uuid.UUID] = uuid_pk()
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regulatory_sources.id", ondelete="CASCADE"), nullable=False, index=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    publisher_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    change_note: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, server_default=func.now(), nullable=False)


class KnowledgeChunk(Base):
    """A short, plain-English summary of one point in an official source, written and reviewed by people.

    Entries are never edited in place: a correction supersedes the old entry, so earlier answers
    can be traced back to the wording they relied on.
    """

    __tablename__ = "knowledge_chunks"
    __table_args__ = (UniqueConstraint("key", "version", name="uq_chunk_version"),
                      Index("ix_knowledge_chunks_search", "search", postgresql_using="gin"))
    id: Mapped[uuid.UUID] = uuid_pk()
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regulatory_sources.id", ondelete="CASCADE"), nullable=False, index=True)
    key: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    heading: Mapped[str] = mapped_column(String(300), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    # legal_requirement | commission_guidance | denominational_requirement | good_practice | platform_option
    classification: Mapped[str] = mapped_column(String(40), nullable=False)
    anchor_url: Mapped[str | None] = mapped_column(String(500))
    verified_on: Mapped[date] = mapped_column(Date, nullable=False)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, server_default=func.now(), nullable=False)
    search = mapped_column(TSVECTOR, Computed("setweight(to_tsvector('english', heading), 'A') || setweight(to_tsvector('english', body), 'B')", persisted=True))

    source: Mapped[RegulatorySource] = relationship(back_populates="chunks")


class RegulatoryUpdate(TimestampMixin, Base):
    """A change found at a source (or entered by an administrator), and what we decided to do about it."""

    __tablename__ = "regulatory_updates"
    id: Mapped[uuid.UUID] = uuid_pk()
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regulatory_sources.id", ondelete="CASCADE"), nullable=False, index=True)
    detected_by: Mapped[str] = mapped_column(String(20), nullable=False)  # monitor | person
    previous_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("source_versions.id", ondelete="SET NULL"))
    new_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("source_versions.id", ondelete="SET NULL"))
    publication_date: Mapped[date | None] = mapped_column(Date)
    effective_date: Mapped[date | None] = mapped_column(Date)
    publisher_note: Mapped[str | None] = mapped_column(Text)
    diff_excerpt: Mapped[str | None] = mapped_column(Text)
    explanation: Mapped[str | None] = mapped_column(Text)  # written by the reviewing administrator
    affected_workflows: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    affected_rule_keys: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    affected_church_count: Mapped[int | None] = mapped_column(Integer)
    # new | reviewed | dismissed  (reviewed = a person has explained the change)
    status: Mapped[str] = mapped_column(String(20), default="new", nullable=False)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    churches_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class RegulatoryReviewFlag(Base):
    """Tells one church that a regulatory change may affect its records, until someone there has checked."""

    __tablename__ = "regulatory_review_flags"
    __table_args__ = (UniqueConstraint("organisation_id", "update_id", name="uq_review_flag"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    update_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regulatory_updates.id", ondelete="CASCADE"), nullable=False)
    workflows: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="open", nullable=False)  # open | reviewed
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, server_default=func.now(), nullable=False)


class AssistantQuery(Base):
    """A record that the assistant was used. The question and answer text are not stored (data minimisation)."""

    __tablename__ = "assistant_queries"
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    organisation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organisations.id", ondelete="SET NULL"))
    mode: Mapped[str] = mapped_column(String(20), nullable=False)  # ai | excerpts
    provider: Mapped[str | None] = mapped_column(String(40))
    model: Mapped[str | None] = mapped_column(String(80))
    question_chars: Mapped[int] = mapped_column(Integer, nullable=False)
    redactions: Mapped[dict | None] = mapped_column(JSONB)
    chunk_ids: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    cited_chunk_ids: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    dropped_citations: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    confidence: Mapped[str] = mapped_column(String(20), nullable=False)  # supported | partial | not_covered
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    request_id: Mapped[str | None] = mapped_column(String(120))
    outcome: Mapped[str] = mapped_column(String(30), nullable=False)  # ok | refused | error | no_sources
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, server_default=func.now(), nullable=False)
