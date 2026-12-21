"""Church profile, trustees, financial years and registration assessments."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.base import TimestampMixin, uuid_pk
from app.models.core import Organisation


class ChurchProfile(TimestampMixin, Base):
    __tablename__ = "church_profiles"
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), primary_key=True)
    legal_name: Mapped[str | None] = mapped_column(String(300))
    working_names: Mapped[str | None] = mapped_column(Text)
    address_line1: Mapped[str | None] = mapped_column(String(200))
    address_line2: Mapped[str | None] = mapped_column(String(200))
    town: Mapped[str | None] = mapped_column(String(120))
    postcode: Mapped[str | None] = mapped_column(String(12))
    country: Mapped[str | None] = mapped_column(String(30))  # england | wales | scotland | northern_ireland | other
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(40))
    website: Mapped[str | None] = mapped_column(String(300))
    date_established: Mapped[date | None] = mapped_column(Date)

    is_independent: Mapped[bool | None] = mapped_column(Boolean)
    denomination_name: Mapped[str | None] = mapped_column(String(200))
    denomination_body_key: Mapped[str | None] = mapped_column(String(80))  # key into the excepted-bodies rule list, or 'other'
    affiliation_condition: Mapped[str | None] = mapped_column(String(40))

    legal_structure: Mapped[str | None] = mapped_column(String(40))
    wholly_or_mainly_religion: Mapped[bool | None] = mapped_column(Boolean)
    separate_charity: Mapped[str | None] = mapped_column(String(10))  # yes | no | unsure
    parent_charity_name: Mapped[str | None] = mapped_column(String(300))
    parent_charity_number: Mapped[str | None] = mapped_column(String(20))
    already_registered: Mapped[bool | None] = mapped_column(Boolean)
    charity_number: Mapped[str | None] = mapped_column(String(20))
    registration_status: Mapped[str] = mapped_column(String(40), default="not_started", nullable=False)

    estimated_annual_income: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    financial_year_end_month: Mapped[int | None] = mapped_column(Integer)
    financial_year_end_day: Mapped[int | None] = mapped_column(Integer)
    number_of_trustees: Mapped[int | None] = mapped_column(Integer)

    # Privacy by design: documents are only sent to an external AI service if the church opts in.
    ai_extraction_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, server_default="false")

    onboarding_step: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    onboarding_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    organisation: Mapped[Organisation] = relationship(back_populates="church_profile")


class Trustee(TimestampMixin, Base):
    """Trustee record. Fields are tagged in the API by who may see them:
    commission (required by the Charity Commission), internal, private."""

    __tablename__ = "trustees"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    previous_names: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(40))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    home_address: Mapped[str | None] = mapped_column(Text)
    country_of_residence: Mapped[str | None] = mapped_column(String(60))
    trustee_role: Mapped[str | None] = mapped_column(String(80))
    appointment_date: Mapped[date | None] = mapped_column(Date)
    resignation_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    details_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FinancialYear(TimestampMixin, Base):
    __tablename__ = "financial_years"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    year_end: Mapped[date] = mapped_column(Date, nullable=False)
    gross_income: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    total_expenditure: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    gross_assets: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    source: Mapped[str] = mapped_column(String(30), default="self_declared", nullable=False)  # self_declared | verified_accounts


class RegistrationAssessment(Base):
    __tablename__ = "registration_assessments"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    answers: Mapped[dict] = mapped_column(JSONB, nullable=False)
    outcome: Mapped[str] = mapped_column(String(60), nullable=False)
    result: Mapped[dict] = mapped_column(JSONB, nullable=False)  # reasons, citations, flags, projections
    rule_set_versions: Mapped[dict] = mapped_column(JSONB, nullable=False)
    assessed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    assessed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    override_outcome: Mapped[str | None] = mapped_column(String(60))
    override_reason: Mapped[str | None] = mapped_column(Text)
    overridden_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    overridden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
