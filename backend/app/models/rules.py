"""Effective-dated, approval-gated regulatory rules.

Legal thresholds and lists are data. A rule set has a key (e.g.
``registration.england_wales``), a version and an effective window. Only rule
sets with status ``active`` and approved by a regulatory administrator are used
by the engines. Older versions are retained so past assessments can be
reproduced.
"""
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.base import TimestampMixin, uuid_pk


class RegulatoryRuleSet(TimestampMixin, Base):
    __tablename__ = "regulatory_rule_sets"
    __table_args__ = (UniqueConstraint("key", "version", name="uq_rule_set_version"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    key: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    jurisdiction: Mapped[str] = mapped_column(String(30), default="england_wales", nullable=False)
    # The window is matched against the relevant date: assessment date for
    # registration, financial year end for accounts rules.
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(30), default="draft", nullable=False)  # draft | pending_approval | active | retired
    change_summary: Mapped[str | None] = mapped_column(Text)
    proposed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The regulatory update that prompted this version, when there was one.
    source_update_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("regulatory_updates.id", ondelete="SET NULL"))

    rules: Mapped[list["RegulatoryRule"]] = relationship(back_populates="rule_set", cascade="all, delete-orphan")

    def values(self) -> dict:
        return {r.key: r.value for r in self.rules}


class RegulatoryRule(Base):
    __tablename__ = "regulatory_rules"
    __table_args__ = (UniqueConstraint("rule_set_id", "key", name="uq_rule_key"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    rule_set_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regulatory_rule_sets.id", ondelete="CASCADE"), nullable=False)
    key: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[dict | list | int | float | str | bool] = mapped_column(JSONB, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    # legal_requirement | commission_guidance | denominational_requirement | good_practice | platform_option
    classification: Mapped[str] = mapped_column(String(40), nullable=False)
    citation_title: Mapped[str] = mapped_column(String(300), nullable=False)
    citation_url: Mapped[str] = mapped_column(String(500), nullable=False)
    verification_note: Mapped[str | None] = mapped_column(Text)

    rule_set: Mapped[RegulatoryRuleSet] = relationship(back_populates="rules")
