"""Church onboarding, dashboard and status calculations."""
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.compliance import filing_deadline
from app.models import (AuditLog, ChurchProfile, FinancialYear, Organisation, RegistrationApplication,
                        RegistrationAssessment, RegulatoryReviewFlag, Trustee, User)
from app.services.documents import key_document_status, key_document_status_from, live_documents_bulk
from app.services.rules import RuleSetNotFound, accounts_key_for, active_rule_set

ONBOARDING_STEPS = [
    {"step": 1, "key": "account", "title": "Create church account", "required": []},
    {"step": 2, "key": "details", "title": "Church details", "required": ["legal_name", "address_line1", "town", "postcode", "country"]},
    {"step": 3, "key": "denomination", "title": "Denomination or independent", "required": ["is_independent"]},
    {"step": 4, "key": "legal_details", "title": "Legal organisation details", "required": ["email"]},
    {"step": 5, "key": "structure", "title": "Legal structure", "required": ["legal_structure"]},
    {"step": 6, "key": "separate_charity", "title": "Separate charity or part of another", "required": ["separate_charity"]},
    {"step": 7, "key": "income", "title": "Estimated annual income", "required": ["estimated_annual_income", "financial_year_end_month", "financial_year_end_day"]},
    {"step": 8, "key": "trustees", "title": "Number of trustees", "required": ["number_of_trustees"]},
    {"step": 9, "key": "documents", "title": "Upload governing documents", "required": []},
    {"step": 10, "key": "invite", "title": "Invite church representatives", "required": []},
    {"step": 11, "key": "review", "title": "Review information", "required": []},
    {"step": 12, "key": "complete", "title": "Complete onboarding", "required": []},
]

FIELD_LABELS = {
    "legal_name": "Legal name", "address_line1": "Address", "town": "Town or city", "postcode": "Postcode",
    "country": "Country", "is_independent": "Denomination or independent status", "email": "Church contact email",
    "legal_structure": "Legal structure", "separate_charity": "Whether the church is a separate charity",
    "estimated_annual_income": "Estimated annual income", "financial_year_end_month": "Financial year end",
    "financial_year_end_day": "Financial year end", "number_of_trustees": "Number of trustees",
}


def missing_fields(p: ChurchProfile) -> list[str]:
    out = []
    for s in ONBOARDING_STEPS:
        for f in s["required"]:
            if getattr(p, f) in (None, ""):
                label = FIELD_LABELS[f]
                if label not in out:
                    out.append(label)
    if p.is_independent is False and not (p.denomination_body_key or p.denomination_name):
        out.append("Denomination")
    return out


def last_year_end(p: ChurchProfile, today: date) -> date | None:
    if not p.financial_year_end_month or not p.financial_year_end_day:
        return None
    for y in (today.year, today.year - 1):
        try:
            d = date(y, p.financial_year_end_month, p.financial_year_end_day)
        except ValueError:  # e.g. 29 Feb; use last day of month
            d = date(y, p.financial_year_end_month, 28)
        if d <= today:
            return d
    return None


def current_assessment(db: Session, org_id) -> RegistrationAssessment | None:
    return db.scalars(select(RegistrationAssessment).where(RegistrationAssessment.organisation_id == org_id,
                                                           RegistrationAssessment.is_current.is_(True))
                      .order_by(RegistrationAssessment.assessed_at.desc())).first()


def _light(status: str) -> str:
    return {"done": "green", "waiting": "amber", "outstanding": "red", "not_started": "grey"}[status]


@dataclass
class ChurchBatch:
    """Everything dashboard() reads, loaded for many churches at once. A denomination with thousands
    of churches is then a dozen queries instead of a dozen per church (see docs/07-performance.md)."""
    profiles: dict = field(default_factory=dict)
    orgs: dict = field(default_factory=dict)
    assessments: dict = field(default_factory=dict)
    trustees: dict = field(default_factory=dict)
    documents: dict = field(default_factory=dict)
    applications: dict = field(default_factory=dict)
    compliance_years: dict = field(default_factory=dict)
    open_flags: dict = field(default_factory=dict)
    _rules: dict = field(default_factory=dict)

    def rule_set(self, db: Session, key: str, on: date):
        k = (key, on)
        if k not in self._rules:
            try:
                self._rules[k] = active_rule_set(db, key, on)
            except RuleSetNotFound as e:
                self._rules[k] = e
        v = self._rules[k]
        if isinstance(v, RuleSetNotFound):
            raise v
        return v


def load_batch(db: Session, orgs: list[Organisation], known: dict | None = None) -> ChurchBatch:
    from app.models import ComplianceYear
    ids = [o.id for o in orgs]
    b = ChurchBatch(orgs=dict(known or {}))
    b.orgs.update({o.id: o for o in orgs})
    if not ids:
        return b
    b.profiles = {p.organisation_id: p for p in db.scalars(select(ChurchProfile).where(ChurchProfile.organisation_id.in_(ids)))}
    parent_ids = {o.parent_id for o in orgs if o.parent_id and o.parent_id not in b.orgs}
    if parent_ids:
        b.orgs.update({o.id: o for o in db.scalars(select(Organisation).where(Organisation.id.in_(parent_ids)))})
    for a in db.scalars(select(RegistrationAssessment).where(RegistrationAssessment.organisation_id.in_(ids),
                                                            RegistrationAssessment.is_current.is_(True))
                        .order_by(RegistrationAssessment.assessed_at)):
        b.assessments[a.organisation_id] = a  # latest wins, as in current_assessment()
    for t in db.scalars(select(Trustee).where(Trustee.organisation_id.in_(ids), Trustee.status == "active")):
        b.trustees.setdefault(t.organisation_id, []).append(t)
    b.documents = live_documents_bulk(db, ids)
    for ap in db.scalars(select(RegistrationApplication).where(RegistrationApplication.organisation_id.in_(ids))
                         .order_by(RegistrationApplication.created_at)):
        b.applications[ap.organisation_id] = ap
    for cy in db.scalars(select(ComplianceYear).where(ComplianceYear.organisation_id.in_(ids)).order_by(ComplianceYear.year_end)):
        b.compliance_years.setdefault(cy.organisation_id, []).append(cy)
    b.open_flags = dict(db.execute(select(RegulatoryReviewFlag.organisation_id, func.count()).where(
        RegulatoryReviewFlag.organisation_id.in_(ids), RegulatoryReviewFlag.status == "open")
        .group_by(RegulatoryReviewFlag.organisation_id)).all())
    return b


def _current_compliance_year(years: list):
    open_years = [y for y in years if y.status != "archived"]
    if open_years:
        return open_years[0]
    return years[-1] if years else None


def dashboard(db: Session, org: Organisation, today: date | None = None, batch: ChurchBatch | None = None) -> dict:
    """The church's status. With a batch (denomination views) nothing is queried per church and
    recent activity is left out."""
    today = today or datetime.now(UTC).date()
    if batch is not None:
        p: ChurchProfile = batch.profiles[org.id]
        parent = batch.orgs.get(org.parent_id) if org.parent_id else None
        a = batch.assessments.get(org.id)
        trustees = batch.trustees.get(org.id, [])
    else:
        p = db.get(ChurchProfile, org.id)
        parent = db.get(Organisation, org.parent_id) if org.parent_id else None
        a = current_assessment(db, org.id)
        trustees = db.scalars(select(Trustee).where(Trustee.organisation_id == org.id, Trustee.status == "active")).all()
    rule_set = (lambda k, on: batch.rule_set(db, k, on)) if batch is not None else (lambda k, on: active_rule_set(db, k, on))
    missing = missing_fields(p)
    items = []

    onboarding_status = "done" if p.onboarding_completed_at else ("waiting" if p.onboarding_step > 1 else "not_started")
    items.append({"key": "onboarding", "label": "Church onboarding", "status": onboarding_status,
                  "detail": "Completed" if p.onboarding_completed_at else f"Step {p.onboarding_step} of 12"})

    outcome = (a.override_outcome or a.outcome) if a else None
    if not a:
        el = "not_started"
    elif outcome == "further_assessment_required":
        el = "waiting"
    else:
        el = "done"
    items.append({"key": "eligibility", "label": "Registration eligibility", "status": el,
                  "detail": a.result.get("label") if a else "Not yet assessed", "outcome": outcome})

    confirmed = sum(1 for t in trustees if t.details_confirmed_at)
    expected = p.number_of_trustees or 0
    if not trustees:
        tr = "outstanding" if p.onboarding_completed_at else "not_started"
    elif confirmed >= max(expected, len(trustees)):
        tr = "done"
    else:
        tr = "waiting"
    items.append({"key": "trustees", "label": "Trustee information", "status": tr,
                  "detail": f"{len(trustees)} recorded, {confirmed} confirmed" + (f" (expected {expected})" if expected else "")})

    keys = key_document_status_from(batch.documents.get(org.id, [])) if batch is not None else key_document_status(db, org.id)
    verified = sum(k["status"] == "verified" for k in keys)
    held = sum(k["status"] != "missing" for k in keys)
    if verified == len(keys):
        ds = "done"
    elif held:
        ds = "waiting"
    else:
        ds = "outstanding" if p.onboarding_completed_at else "not_started"
    items.append({"key": "documents", "label": "Key documents", "status": ds,
                  "detail": f"{verified} of {len(keys)} verified" + (f", {held - verified} awaiting review" if held > verified else ""),
                  "missing": [k["label"] for k in keys if k["status"] == "missing"]})
    reg_status = p.registration_status
    app = batch.applications.get(org.id) if batch is not None else db.scalars(
        select(RegistrationApplication).where(RegistrationApplication.organisation_id == org.id)
        .order_by(RegistrationApplication.created_at.desc())).first()
    if reg_status == "registered":
        ap_status, ap_detail = "done", f"Registered, charity number {p.charity_number}"
    elif app is None:
        ap_status, ap_detail = "not_started", "Not started"
    else:
        ap_status = {"draft": "waiting", "awaiting_approval": "waiting", "approved": "waiting", "submitted": "waiting",
                     "refused": "outstanding", "withdrawn": "not_started"}.get(app.status, "waiting")
        ap_detail = {"draft": "Being prepared", "awaiting_approval": "Waiting for trustee approval",
                     "approved": "Approved by trustees: submit it through the Charity Commission's service",
                     "submitted": f"Submitted {app.submitted_at:%d %b %Y}, reference {app.submission_reference}. Waiting for the Commission's decision" if app.submitted_at else "Submitted",
                     "refused": "Not registered: see the Commission's decision", "withdrawn": "Withdrawn"}.get(app.status, app.status)
    items.append({"key": "application", "label": "Registration application", "status": ap_status, "detail": ap_detail})

    deadlines = []
    registered = bool(p.already_registered) or reg_status == "registered"
    fye = last_year_end(p, today)
    from app.models import ComplianceYear
    from app.services.compliance import traffic_light
    if batch is not None:
        cy = _current_compliance_year(batch.compliance_years.get(org.id, []))
    else:
        cy = db.scalars(select(ComplianceYear).where(ComplianceYear.organisation_id == org.id, ComplianceYear.status != "archived")
                        .order_by(ComplianceYear.year_end)).first() or db.scalars(
            select(ComplianceYear).where(ComplianceYear.organisation_id == org.id).order_by(ComplianceYear.year_end.desc())).first()
    compliance = {"key": "annual_compliance", "label": "Annual compliance", "status": "not_started",
                  "detail": "Starts once the church is registered" if not registered else "Financial year end not set"}
    if cy is not None:
        compliance["status"], compliance["detail"] = traffic_light(cy, today)
        compliance["year_id"] = str(cy.id)
        if cy.deadline and cy.status not in ("submitted", "archived"):
            days = (cy.deadline - today).days
            deadlines.append({"title": f"Annual return and accounts (year ended {cy.year_end:%d %b %Y})", "due": cy.deadline.isoformat(),
                              "days": days, "status": _light("outstanding" if days < 0 else "waiting")})
    elif fye:
        try:
            rs = rule_set(accounts_key_for(p.legal_structure), fye)
            months = int(rs.values()["filing_deadline_months"])
            due = filing_deadline(fye, months)
            if registered:
                days = (due - today).days
                compliance["status"] = "outstanding" if days < 0 else "waiting"
                compliance["detail"] = f"Annual return for year ended {fye:%d %b %Y} due {due:%d %b %Y}. Open the year to start"
                deadlines.append({"title": "Annual return and accounts", "due": due.isoformat(), "days": days,
                                  "status": _light(compliance["status"])})
        except RuleSetNotFound:
            pass
    items.append(compliance)

    if outcome == "currently_excepted_prepare_for_2031":
        end = date.fromisoformat("2031-03-31")
        try:
            end = date.fromisoformat(rule_set("registration.england_wales", today).values()["church_exception_end_date"])
        except RuleSetNotFound:
            pass
        deadlines.append({"title": "Church exception from registration ends", "due": end.isoformat(),
                          "days": (end - today).days, "status": "amber"})

    weights = {"onboarding": 25, "eligibility": 20, "trustees": 20, "documents": 15, "application": 20}
    score = {"done": 1.0, "waiting": 0.5, "outstanding": 0.0, "not_started": 0.0}
    progress = round(sum(weights[i["key"]] * score[i["status"]] for i in items if i["key"] in weights))
    for i in items:
        i["light"] = _light(i["status"])

    activity = [] if batch is not None else db.scalars(select(AuditLog).where(AuditLog.organisation_id == org.id)
                                                        .order_by(AuditLog.created_at.desc()).limit(10)).all()
    actor_names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_({x.actor_user_id for x in activity if x.actor_user_id})))} if activity else {}
    return {
        "church": {"id": str(org.id), "name": org.name, "legal_name": p.legal_name,
                   "denomination": p.denomination_name or ("Independent" if p.is_independent else None),
                   "parent": parent.name if parent and parent.type.value != "platform" else None,
                   "charity_number": p.charity_number, "is_demo": org.is_demo},
        "registration_status": reg_status,
        "eligibility": {"outcome": outcome, "label": a.result.get("label") if a else None,
                        "assessed_at": a.assessed_at.isoformat() if a else None, "overridden": bool(a and a.override_outcome)},
        "progress_percent": progress,
        "items": items,
        "outstanding_information": missing,
        "upcoming_deadlines": sorted(deadlines, key=lambda d: d["due"]),
        "regulatory_flags_open": batch.open_flags.get(org.id, 0) if batch is not None else (db.scalar(
            select(func.count()).select_from(RegulatoryReviewFlag).where(
                RegulatoryReviewFlag.organisation_id == org.id, RegulatoryReviewFlag.status == "open")) or 0),
        "recent_activity": [{"at": x.created_at.isoformat(), "action": x.action,
                             "actor": actor_names.get(x.actor_user_id, "System")} for x in activity],
    }


def answers_from_profile(db: Session, p: ChurchProfile) -> dict:
    trustees = db.scalars(select(Trustee).where(Trustee.organisation_id == p.organisation_id, Trustee.status == "active")).all()
    fy = db.scalars(select(FinancialYear).where(FinancialYear.organisation_id == p.organisation_id)
                    .order_by(FinancialYear.year_end.desc())).first()
    income: Decimal | None = fy.gross_income if fy and fy.gross_income is not None else p.estimated_annual_income
    return {
        "country": p.country,
        "already_registered": p.already_registered,
        "charity_number": p.charity_number,
        "part_of_larger_charity": {"yes": "no", "no": "yes", "unsure": "unsure"}.get(p.separate_charity or ""),
        "legal_structure": p.legal_structure,
        "wholly_or_mainly_religion": p.wholly_or_mainly_religion,
        "denomination_body_key": p.denomination_body_key or ("independent" if p.is_independent else None),
        "affiliation_condition": p.affiliation_condition,
        "gross_income": float(income) if income is not None else None,
        "income_basis": "last_financial_year" if fy and fy.source == "verified_accounts" else "estimate",
        "number_of_trustees": p.number_of_trustees or len(trustees) or None,
        "trustees_overseas": sum(1 for t in trustees if t.country_of_residence and
                                 t.country_of_residence.lower() not in {"united kingdom", "uk", "england", "wales", "scotland", "northern ireland"}),
    }
