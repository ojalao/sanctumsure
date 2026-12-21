import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, get_db
from app.api.schemas import AssessmentIn, OnboardingIn, OverrideIn
from app.engines.compliance import annual_duties, reminder_dates
from app.engines.eligibility import OUTCOME_LABELS, Outcome, assess
from app.models import ChurchProfile, FinancialYear, Organisation, OrgType, RegistrationAssessment, Trustee, User
from app.security.rbac import P
from app.services import audit
from app.services.access import require
from app.services.church import ONBOARDING_STEPS, answers_from_profile, dashboard, missing_fields
from app.services.rules import RuleSetNotFound, accounts_key_for, active_rule_set, as_rule_values

router = APIRouter(prefix="/api/churches", tags=["churches"])


def _church(db: Session, user: User, org_id: uuid.UUID, perm: P) -> tuple[Organisation, ChurchProfile]:
    org, _ = require(db, user.id, org_id, perm)
    if org.type != OrgType.church:
        raise HTTPException(404, "Church not found")
    return org, db.get(ChurchProfile, org.id)


PROFILE_FIELDS = [k for k in OnboardingIn.model_fields if k != "step"]


def _profile_dict(p: ChurchProfile) -> dict:
    out = {}
    for k in PROFILE_FIELDS:
        v = getattr(p, k)
        out[k] = float(v) if isinstance(v, Decimal) else (v.isoformat() if isinstance(v, date) else v)
    return out


@router.get("/{org_id}/onboarding")
def get_onboarding(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    org, p = _church(db, user, org_id, P.org_view)
    return {"steps": ONBOARDING_STEPS, "current_step": p.onboarding_step,
            "completed_at": p.onboarding_completed_at.isoformat() if p.onboarding_completed_at else None,
            "profile": _profile_dict(p), "missing": missing_fields(p)}


@router.patch("/{org_id}/onboarding")
def save_onboarding(org_id: uuid.UUID, body: OnboardingIn, request: Request, db: Session = Depends(get_db, scope="function"),
                    user: User = Depends(current_user)) -> dict:
    """Save progress on any step. Users can leave and return; nothing is lost."""
    org, p = _church(db, user, org_id, P.church_profile_edit)
    data = body.model_dump(exclude_unset=True)
    step = data.pop("step", None)
    before = {k: _profile_dict(p)[k] for k in data}
    for k, v in data.items():
        setattr(p, k, v)
    if p.is_independent:
        p.denomination_body_key = p.denomination_body_key or "independent"
    if step:
        p.onboarding_step = max(p.onboarding_step, step)
    if "legal_name" in data and data["legal_name"]:
        org.name = data["legal_name"]
    if data:
        audit.record(db, action="church.profile_updated", entity_type="church_profile", entity_id=org.id,
                     organisation_id=org.id, actor_user_id=user.id, before=before,
                     after={k: _profile_dict(p)[k] for k in data}, ip=client_ip(request))
    return {"current_step": p.onboarding_step, "profile": _profile_dict(p), "missing": missing_fields(p)}


@router.post("/{org_id}/onboarding/complete")
def complete_onboarding(org_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"),
                        user: User = Depends(current_user)) -> dict:
    org, p = _church(db, user, org_id, P.church_profile_edit)
    missing = missing_fields(p)
    if missing:
        raise HTTPException(422, {"message": "Some required information is missing", "missing": missing})
    p.onboarding_step = 12
    p.onboarding_completed_at = datetime.now(UTC)
    audit.record(db, action="church.onboarding_completed", entity_type="church_profile", entity_id=org.id,
                 organisation_id=org.id, actor_user_id=user.id, ip=client_ip(request))
    return {"completed_at": p.onboarding_completed_at.isoformat()}


@router.get("/{org_id}/dashboard")
def church_dashboard(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    org, _ = _church(db, user, org_id, P.org_view)
    return dashboard(db, org)


# ---------------- Eligibility assessments ----------------

def _assessment_out(a: RegistrationAssessment) -> dict:
    return {"id": str(a.id), "outcome": a.outcome, "effective_outcome": a.override_outcome or a.outcome,
            "result": a.result, "answers": a.answers, "rule_set_versions": a.rule_set_versions,
            "assessed_at": a.assessed_at.isoformat(), "is_current": a.is_current,
            "override": {"outcome": a.override_outcome, "label": OUTCOME_LABELS[Outcome(a.override_outcome)],
                         "reason": a.override_reason, "at": a.overridden_at.isoformat()} if a.override_outcome else None}


@router.post("/{org_id}/assessments", status_code=201)
def run_assessment(org_id: uuid.UUID, body: AssessmentIn, request: Request, db: Session = Depends(get_db, scope="function"),
                   user: User = Depends(current_user)) -> dict:
    org, p = _church(db, user, org_id, P.assessment_run)
    answers = answers_from_profile(db, p) if body.use_profile else {}
    given = body.model_dump(exclude_unset=True, exclude={"use_profile"})
    answers.update({k: (float(v) if isinstance(v, Decimal) else v) for k, v in given.items()})
    today = datetime.now(UTC).date()
    try:
        rs = active_rule_set(db, "registration.england_wales", today)
    except RuleSetNotFound as e:
        raise HTTPException(503, str(e)) from None
    result = assess(answers, as_rule_values(rs), today)
    db.execute(update(RegistrationAssessment).where(RegistrationAssessment.organisation_id == org.id)
               .values(is_current=False))
    a = RegistrationAssessment(organisation_id=org.id, answers=answers, outcome=result.outcome.value,
                               result=result.to_dict(), rule_set_versions={rs.key: rs.version},
                               assessed_by=user.id, assessed_at=datetime.now(UTC), is_current=True)
    db.add(a)
    if p.registration_status in ("not_started", "assessed"):
        p.registration_status = "assessed"
    db.flush()
    audit.record(db, action="assessment.run", entity_type="registration_assessment", entity_id=a.id,
                 organisation_id=org.id, actor_user_id=user.id, after={"outcome": a.outcome}, ip=client_ip(request))
    return _assessment_out(a)


@router.get("/{org_id}/assessments")
def list_assessments(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> list[dict]:
    org, _ = _church(db, user, org_id, P.org_view)
    rows = db.scalars(select(RegistrationAssessment).where(RegistrationAssessment.organisation_id == org.id)
                      .order_by(RegistrationAssessment.assessed_at.desc())).all()
    return [_assessment_out(a) for a in rows]


@router.post("/{org_id}/assessments/{assessment_id}/override")
def override_assessment(org_id: uuid.UUID, assessment_id: uuid.UUID, body: OverrideIn, request: Request,
                        db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    """Authorised professionals may override with a documented reason. The engine's own result is kept."""
    org, _ = _church(db, user, org_id, P.assessment_override)
    a = db.get(RegistrationAssessment, assessment_id)
    if not a or a.organisation_id != org.id:
        raise HTTPException(404, "Assessment not found")
    try:
        Outcome(body.outcome)
    except ValueError:
        raise HTTPException(422, "Unknown outcome") from None
    before = {"override_outcome": a.override_outcome}
    a.override_outcome, a.override_reason = body.outcome, body.reason
    a.overridden_by, a.overridden_at = user.id, datetime.now(UTC)
    audit.record(db, action="assessment.overridden", entity_type="registration_assessment", entity_id=a.id,
                 organisation_id=org.id, actor_user_id=user.id, before=before,
                 after={"override_outcome": body.outcome, "reason": body.reason}, ip=client_ip(request))
    return _assessment_out(a)


# ---------------- Annual compliance duties ----------------

@router.get("/{org_id}/compliance/duties")
def compliance_duties(org_id: uuid.UUID, year_end: date, gross_income: Decimal | None = None,
                      gross_assets: Decimal | None = None, db: Session = Depends(get_db, scope="function"),
                      user: User = Depends(current_user)) -> dict:
    org, p = _church(db, user, org_id, P.finance_view)
    fy = db.scalars(select(FinancialYear).where(FinancialYear.organisation_id == org.id,
                                                FinancialYear.year_end == year_end)).first()
    income = gross_income if gross_income is not None else (fy.gross_income if fy else p.estimated_annual_income)
    assets = gross_assets if gross_assets is not None else (fy.gross_assets if fy else None)
    if income is None:
        raise HTTPException(422, "Gross income is needed for this financial year")
    key = accounts_key_for(p.legal_structure)
    try:
        rs = active_rule_set(db, key, year_end)
        rem = active_rule_set(db, "reminders.default", year_end).values()["offsets_days"]
    except RuleSetNotFound as e:
        raise HTTPException(503, str(e)) from None
    registered = bool(p.already_registered) or p.registration_status == "registered"
    res = annual_duties(structure=p.legal_structure or "unincorporated_association", registered=registered,
                        gross_income=Decimal(income), gross_assets=Decimal(assets) if assets is not None else None,
                        year_end=year_end, rules=rs.values(), rule_set_key=rs.key, rule_set_version=rs.version)
    out = res.to_dict()
    cites = {r.key: {"title": r.citation_title, "url": r.citation_url, "classification": r.classification}
             for r in rs.rules}
    for d in out["duties"]:
        d["citations"] = [cites[k] for k in d["rule_keys"] if k in cites]
        if d["deadline"]:
            d["reminders"] = [{"offset_days": o, "date": dt.isoformat()}
                              for o, dt in reminder_dates(date.fromisoformat(d["deadline"]), rem)]
    return out


class FinancialYearIn(BaseModel):
    year_end: date
    gross_income: Decimal | None = Field(default=None, ge=0)
    total_expenditure: Decimal | None = Field(default=None, ge=0)
    gross_assets: Decimal | None = Field(default=None, ge=0)


@router.put("/{org_id}/financial-years")
def upsert_financial_year(org_id: uuid.UUID, body: FinancialYearIn, request: Request, db: Session = Depends(get_db, scope="function"),
                          user: User = Depends(current_user)) -> dict:
    org, _ = _church(db, user, org_id, P.finance_edit)
    from app.models import ComplianceYear
    cy = db.scalars(select(ComplianceYear).where(ComplianceYear.organisation_id == org.id,
                                                 ComplianceYear.year_end == body.year_end)).first()
    if cy and cy.status != "open":
        raise HTTPException(409, "This year's figures are locked while the trustees approve them or after the year is complete. "
                                 "Withdraw the approval request to change them.")
    fy = db.scalars(select(FinancialYear).where(FinancialYear.organisation_id == org.id,
                                                FinancialYear.year_end == body.year_end)).first()
    if not fy:
        fy = FinancialYear(organisation_id=org.id, year_end=body.year_end)
        db.add(fy)
    for k in ("gross_income", "total_expenditure", "gross_assets"):
        setattr(fy, k, getattr(body, k))
    fy.source = "self_declared"  # typed in by a person, not taken from verified accounts
    db.flush()
    audit.record(db, action="financial_year.saved", entity_type="financial_year", entity_id=fy.id,
                 organisation_id=org.id, actor_user_id=user.id,
                 after={"year_end": body.year_end.isoformat(), "gross_income": str(body.gross_income)},
                 ip=client_ip(request))
    return {"id": str(fy.id), "year_end": fy.year_end.isoformat(), "source": fy.source}


@router.get("/{org_id}/financial-years")
def list_financial_years(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> list[dict]:
    org, _ = _church(db, user, org_id, P.finance_view)
    rows = db.scalars(select(FinancialYear).where(FinancialYear.organisation_id == org.id)
                      .order_by(FinancialYear.year_end.desc())).all()
    num = lambda v: float(v) if v is not None else None  # noqa: E731
    return [{"id": str(f.id), "year_end": f.year_end.isoformat(), "gross_income": num(f.gross_income),
             "total_expenditure": num(f.total_expenditure), "gross_assets": num(f.gross_assets), "source": f.source}
            for f in rows]


# ---------------- Trustees (Phase 1 basics; declarations in Phase 3) ----------------

class TrusteeIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr | None = None
    phone: str | None = None
    trustee_role: str | None = None
    appointment_date: date | None = None
    date_of_birth: date | None = None
    home_address: str | None = None
    country_of_residence: str | None = None
    previous_names: str | None = None


COMMISSION_FIELDS = ["full_name", "previous_names", "date_of_birth", "home_address", "email", "appointment_date"]
PRIVATE_FIELDS = {"date_of_birth", "home_address", "phone"}


def _trustee_out(t: Trustee, can_private: bool) -> dict:
    d = {"id": str(t.id), "full_name": t.full_name, "email": t.email, "trustee_role": t.trustee_role,
         "appointment_date": t.appointment_date.isoformat() if t.appointment_date else None,
         "resignation_date": t.resignation_date.isoformat() if t.resignation_date else None, "status": t.status,
         "country_of_residence": t.country_of_residence, "previous_names": t.previous_names,
         "details_confirmed_at": t.details_confirmed_at.isoformat() if t.details_confirmed_at else None,
         "has_account": t.user_id is not None,
         "field_classification": {"commission": COMMISSION_FIELDS, "private": sorted(PRIVATE_FIELDS)}}
    if can_private:
        d.update({"phone": t.phone, "date_of_birth": t.date_of_birth.isoformat() if t.date_of_birth else None,
                  "home_address": t.home_address})
    return d


@router.get("/{org_id}/trustees")
def list_trustees(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> list[dict]:
    org, roles = require(db, user.id, org_id, P.org_view)
    from app.security.rbac import permissions_for
    can_private = P.trustees_view_private in permissions_for(roles)
    rows = db.scalars(select(Trustee).where(Trustee.organisation_id == org.id).order_by(Trustee.full_name)).all()
    return [_trustee_out(t, can_private or t.user_id == user.id) for t in rows]


class TrusteePatch(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    email: EmailStr | None = None
    phone: str | None = None
    trustee_role: str | None = None
    appointment_date: date | None = None
    date_of_birth: date | None = None
    home_address: str | None = None
    country_of_residence: str | None = None
    previous_names: str | None = None
    resignation_date: date | None = None


@router.patch("/{org_id}/trustees/{trustee_id}")
def update_trustee(org_id: uuid.UUID, trustee_id: uuid.UUID, body: TrusteePatch, request: Request,
                   db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    """Correct a trustee's details or record a resignation. Changing details the Commission needs means
    the trustee has to confirm them again. Private fields need permission to see private trustee data."""
    from app.security.rbac import permissions_for
    org, _ = _church(db, user, org_id, P.trustees_manage)
    _, roles = require(db, user.id, org_id, P.org_view)
    t = db.get(Trustee, trustee_id)
    if not t or t.organisation_id != org.id:
        raise HTTPException(404, "Trustee not found")
    data = body.model_dump(exclude_unset=True)
    if PRIVATE_FIELDS & data.keys() and P.trustees_view_private not in permissions_for(roles):
        raise HTTPException(403, "You don't have permission to change private trustee details")
    if "resignation_date" in data:
        rd = data["resignation_date"]
        if rd and t.appointment_date and rd < t.appointment_date:
            raise HTTPException(422, "The resignation date can't be before the appointment date")
        t.resignation_date = rd
        t.status = "resigned" if rd else "active"
    changed = []
    for k, v in data.items():
        if k != "resignation_date" and getattr(t, k) != v:
            setattr(t, k, v)
            changed.append(k)
    if set(changed) & set(COMMISSION_FIELDS) and t.details_confirmed_at:
        t.details_confirmed_at = None  # the trustee confirms the corrected details again
    audit.record(db, action="trustee.resigned" if t.status == "resigned" and "resignation_date" in data else "trustee.updated",
                 entity_type="trustee", entity_id=t.id, organisation_id=org.id, actor_user_id=user.id,
                 after={"fields_changed": sorted(changed), "status": t.status}, ip=client_ip(request))
    db.flush()
    return _trustee_out(t, P.trustees_view_private in permissions_for(roles))


@router.post("/{org_id}/trustees", status_code=201)
def add_trustee(org_id: uuid.UUID, body: TrusteeIn, request: Request, db: Session = Depends(get_db, scope="function"),
                user: User = Depends(current_user)) -> dict:
    org, _ = _church(db, user, org_id, P.trustees_manage)
    t = Trustee(organisation_id=org.id, **body.model_dump())
    db.add(t)
    db.flush()
    audit.record(db, action="trustee.added", entity_type="trustee", entity_id=t.id, organisation_id=org.id,
                 actor_user_id=user.id, after={"full_name": t.full_name}, ip=client_ip(request))
    return _trustee_out(t, True)
