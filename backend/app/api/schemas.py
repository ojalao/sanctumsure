import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class SignupIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)
    church_name: str | None = Field(default=None, min_length=2, max_length=300,
                                    description="If given, an independent church workspace is created.")
    accept_terms: bool


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class MfaVerifyIn(BaseModel):
    challenge_token: str
    code: str = Field(min_length=6, max_length=8)


class TokenOut(BaseModel):
    access_token: str | None = None
    refresh_token: str | None = None
    token_type: str = "bearer"
    mfa_required: bool = False
    challenge_token: str | None = None


class RefreshIn(BaseModel):
    refresh_token: str | None = None


class MfaSetupOut(BaseModel):
    secret: str
    otpauth_uri: str


class CodeIn(BaseModel):
    code: str


class PasswordResetRequestIn(BaseModel):
    email: EmailStr


class PasswordResetConfirmIn(BaseModel):
    token: str
    new_password: str


class AcceptInviteIn(BaseModel):
    token: str
    full_name: str | None = None
    password: str | None = None


class MembershipOut(ORM):
    id: uuid.UUID
    organisation_id: uuid.UUID
    organisation_name: str | None = None
    organisation_type: str | None = None
    role: str
    status: str
    expires_at: datetime | None


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    mfa_enabled: bool
    memberships: list[MembershipOut]
    product_name: str


class OrgOut(ORM):
    id: uuid.UUID
    type: str
    name: str
    parent_id: uuid.UUID | None
    status: str
    is_demo: bool


class OrgCreateIn(BaseModel):
    type: Literal["region", "district", "church"]
    name: str = Field(min_length=2, max_length=300)


class InviteIn(BaseModel):
    email: EmailStr
    role: str
    expires_at: datetime | None = Field(default=None, description="Optional access expiry (for advisers).")


class MemberOut(BaseModel):
    membership_id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    email: str
    role: str
    status: str
    expires_at: datetime | None


class MembershipPatchIn(BaseModel):
    role: str | None = None
    status: Literal["active", "suspended", "revoked"] | None = None


class OnboardingIn(BaseModel):
    """Partial update of the onboarding wizard. Any subset of fields may be sent."""
    step: int | None = Field(default=None, ge=1, le=12)
    legal_name: str | None = None
    working_names: str | None = None
    address_line1: str | None = None
    address_line2: str | None = None
    town: str | None = None
    postcode: str | None = None
    country: Literal["england", "wales", "scotland", "northern_ireland", "other"] | None = None
    email: EmailStr | None = None
    phone: str | None = None
    website: str | None = None
    date_established: date | None = None
    is_independent: bool | None = None
    denomination_name: str | None = None
    denomination_body_key: str | None = None
    affiliation_condition: str | None = None
    legal_structure: Literal["unincorporated_association", "trust", "cio", "charitable_company", "other", "unknown"] | None = None
    wholly_or_mainly_religion: bool | None = None
    separate_charity: Literal["yes", "no", "unsure"] | None = None
    parent_charity_name: str | None = None
    parent_charity_number: str | None = None
    already_registered: bool | None = None
    charity_number: str | None = Field(default=None, pattern=r"^\d{6,8}$")
    estimated_annual_income: Decimal | None = Field(default=None, ge=0)
    financial_year_end_month: int | None = Field(default=None, ge=1, le=12)
    financial_year_end_day: int | None = Field(default=None, ge=1, le=31)
    number_of_trustees: int | None = Field(default=None, ge=0, le=100)


class AssessmentIn(BaseModel):
    country: str | None = None
    already_registered: bool | None = None
    charity_number: str | None = None
    charitable_purposes_exclusive: Literal["yes", "no", "unsure"] | None = None
    part_of_larger_charity: Literal["yes", "no", "unsure"] | None = None
    legal_structure: str | None = None
    wholly_or_mainly_religion: bool | None = None
    denomination_body_key: str | None = None
    affiliation_condition: str | None = None
    gross_income: Decimal | None = Field(default=None, ge=0)
    income_basis: Literal["last_financial_year", "estimate"] | None = None
    governing_document_status: Literal["complete", "incomplete", "none"] | None = None
    number_of_trustees: int | None = None
    trustees_overseas: int | None = None
    property_arrangements: list[str] | None = None
    use_profile: bool = Field(default=True, description="Fill unanswered questions from the church profile.")


class OverrideIn(BaseModel):
    outcome: str
    reason: str = Field(min_length=20, max_length=4000)


class RuleSetProposalIn(BaseModel):
    key: str
    title: str
    effective_from: date
    effective_to: date | None = None
    change_summary: str = Field(min_length=10)
    rules: list[dict]
    source_update_id: uuid.UUID | None = None
