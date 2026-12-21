"""Phase 3 API: activities, trustee portal and declarations, registration application builder,
evidence-bound drafting, trustee approval, application pack, submission and outcome recording.

SanctumSure never submits to the Charity Commission. The Commission does not publish an API for
registration applications, so the authorised person applies through the Commission's own online
service and records the reference here. A church is only shown as registered once the
Commission's decision and charity number are recorded with evidence.
"""
import uuid
from datetime import UTC, date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, get_db
from app.models import (ApplicationApproval, ChurchActivity, ChurchProfile, DocumentRecord, Invitation, NarrativeDraft, Notification, Organisation, OrgType, OutboxMessage, RegistrationApplication,
                        Trustee, TrusteeDeclaration, User)
from app.security.passwords import new_token, token_digest
from app.security.rbac import P, permissions_for
from app.services import audit
from app.services import registration as reg
from app.services.access import require

router = APIRouter(tags=["registration"])

OPEN_STATUSES = ("draft", "awaiting_approval", "approved", "submitted")
STATUS_LABEL = {"draft": "Being prepared", "awaiting_approval": "Waiting for trustee approval", "approved": "Approved by trustees, ready to submit",
                "submitted": "Submitted to the Charity Commission (recorded by the church)", "registered": "Registered",
                "refused": "Not registered", "withdrawn": "Withdrawn"}


def _church(db: Session, user: User, org_id: uuid.UUID, perm: P) -> tuple[Organisation, set[P]]:
    org, roles = require(db, user.id, org_id, perm)
    if org.type != OrgType.church:
        raise HTTPException(404, "Church not found")
    return org, permissions_for(roles)


def _app(db: Session, user: User, app_id: uuid.UUID, perm: P) -> tuple[RegistrationApplication, set[P]]:
    a = db.get(RegistrationApplication, app_id)
    if a is None:
        raise HTTPException(404, "Application not found")
    _, perms = _church(db, user, a.organisation_id, perm)
    return a, perms


def _my_trustee(db: Session, user: User, org_id: uuid.UUID) -> Trustee | None:
    return db.execute(select(Trustee).where(Trustee.organisation_id == org_id, Trustee.user_id == user.id,
                                            Trustee.status == "active")).scalars().first()


# ---------------------------------------------------------------- activities

class ActivityIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(None, max_length=2000)
    frequency: str | None = Field(None, max_length=80)
    who_benefits: str | None = Field(None, max_length=1000)
    open_to_public: bool | None = None
    approximate_attendance: int | None = Field(None, ge=0, le=100000)
    is_religious: bool = True


def _act_out(x: ChurchActivity) -> dict:
    return {"id": str(x.id), "name": x.name, "description": x.description, "frequency": x.frequency,
            "who_benefits": x.who_benefits, "open_to_public": x.open_to_public,
            "approximate_attendance": x.approximate_attendance, "is_religious": x.is_religious}


@router.get("/api/churches/{org_id}/activities")
def list_activities(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> list[dict]:
    org, _ = _church(db, user, org_id, P.org_view)
    return [_act_out(x) for x in db.execute(select(ChurchActivity).where(ChurchActivity.organisation_id == org.id)
                                            .order_by(ChurchActivity.created_at)).scalars()]


@router.post("/api/churches/{org_id}/activities", status_code=201)
def add_activity(org_id: uuid.UUID, body: ActivityIn, request: Request, db: Session = Depends(get_db, scope="function"),
                 user: User = Depends(current_user)) -> dict:
    org, _ = _church(db, user, org_id, P.church_profile_edit)
    x = ChurchActivity(organisation_id=org.id, **body.model_dump())
    db.add(x)
    db.flush()
    audit.record(db, action="activity.added", entity_type="church_activity", entity_id=x.id, organisation_id=org.id,
                 actor_user_id=user.id, after={"name": x.name}, ip=client_ip(request))
    return _act_out(x)


@router.put("/api/activities/{activity_id}")
def update_activity(activity_id: uuid.UUID, body: ActivityIn, request: Request, db: Session = Depends(get_db, scope="function"),
                    user: User = Depends(current_user)) -> dict:
    x = db.get(ChurchActivity, activity_id)
    if x is None:
        raise HTTPException(404, "Not found")
    _church(db, user, x.organisation_id, P.church_profile_edit)
    for k, v in body.model_dump().items():
        setattr(x, k, v)
    audit.record(db, action="activity.updated", entity_type="church_activity", entity_id=x.id, organisation_id=x.organisation_id,
                 actor_user_id=user.id, after={"name": x.name}, ip=client_ip(request))
    return _act_out(x)


@router.delete("/api/activities/{activity_id}", status_code=204)
def delete_activity(activity_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> None:
    x = db.get(ChurchActivity, activity_id)
    if x is None:
        raise HTTPException(404, "Not found")
    _church(db, user, x.organisation_id, P.church_profile_edit)
    audit.record(db, action="activity.removed", entity_type="church_activity", entity_id=x.id, organisation_id=x.organisation_id,
                 actor_user_id=user.id, before={"name": x.name}, ip=client_ip(request))
    db.delete(x)


# ---------------------------------------------------------------- trustee invitations and portal

@router.post("/api/churches/{org_id}/trustees/{trustee_id}/invite", status_code=201)
def invite_trustee(org_id: uuid.UUID, trustee_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"),
                   user: User = Depends(current_user)) -> dict:
    """Invite a trustee to their own portal account (role: Church Trustee), linked to their trustee record."""
    from datetime import timedelta

    from app.config import get_settings
    org, _ = _church(db, user, org_id, P.trustees_manage)
    t = db.get(Trustee, trustee_id)
    if t is None or t.organisation_id != org.id:
        raise HTTPException(404, "Trustee not found")
    if not t.email:
        raise HTTPException(422, "Add the trustee's email address first")
    if t.user_id:
        raise HTTPException(409, "This trustee already has an account")
    s = get_settings()
    raw = new_token()
    inv = Invitation(organisation_id=org.id, email=t.email, role="church_trustee", token_hash=token_digest(raw),
                     invited_by=user.id, trustee_id=t.id, expires_at=datetime.now(UTC) + timedelta(days=s.invitation_days))
    db.add(inv)
    db.add(OutboxMessage(organisation_id=org.id, channel="email", to_address=t.email, template_key="trustee_invitation",
                         subject=f"Please confirm your trustee details for {org.name}",
                         body=f"{user.full_name} has asked you to confirm your details and complete your trustee declarations "
                              f"for {org.name} on {s.product_name}. Accept: /accept-invite?token={raw}",
                         status="queued" if s.is_production else "dev_held"))
    db.flush()
    audit.record(db, action="trustee.invited", entity_type="trustee", entity_id=t.id, organisation_id=org.id,
                 actor_user_id=user.id, after={"invitation_id": str(inv.id)}, ip=client_ip(request))
    out = {"invitation_id": str(inv.id), "email": t.email}
    if not s.is_production:
        out["dev_token"] = raw
    return out


def _trustee_self(t: Trustee) -> dict:
    return {"id": str(t.id), "organisation_id": str(t.organisation_id), "full_name": t.full_name, "previous_names": t.previous_names,
            "email": t.email, "phone": t.phone, "date_of_birth": t.date_of_birth.isoformat() if t.date_of_birth else None,
            "home_address": t.home_address, "country_of_residence": t.country_of_residence, "trustee_role": t.trustee_role,
            "appointment_date": t.appointment_date.isoformat() if t.appointment_date else None,
            "details_confirmed_at": t.details_confirmed_at.isoformat() if t.details_confirmed_at else None}


@router.get("/api/me/trustee-tasks")
def my_trustee_tasks(db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> list[dict]:
    """Everything waiting for the signed-in person as a trustee, across their churches."""
    out = []
    for t in db.execute(select(Trustee).where(Trustee.user_id == user.id, Trustee.status == "active")).scalars():
        org = db.get(Organisation, t.organisation_id)
        decl = reg.latest_declarations(db, t.organisation_id)
        app = db.execute(select(RegistrationApplication).where(
            RegistrationApplication.organisation_id == t.organisation_id,
            RegistrationApplication.status.in_(OPEN_STATUSES)).order_by(RegistrationApplication.created_at.desc())).scalars().first()
        approval = None
        if app and app.status == "awaiting_approval":
            approval = reg.approvals_status(db, app)["by_trustee"].get(str(t.id))
        out.append({"church": {"id": str(org.id), "name": org.name}, "trustee": _trustee_self(t),
                    "tasks": {"confirm_details": t.details_confirmed_at is None,
                              "eligibility_declaration": (t.id, "eligibility") not in decl,
                              "conflicts_declaration": (t.id, "conflicts_of_interest") not in decl,
                              "approve_application": bool(app and app.status == "awaiting_approval" and approval is None)},
                    "declarations": {k: {"outcome": d.outcome, "declared_at": d.declared_at.isoformat()}
                                     for (tid, k), d in decl.items() if tid == t.id},
                    "application": {"id": str(app.id), "status": app.status, "my_decision": approval} if app else None})
    return out


class TrusteeConfirmIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    previous_names: str | None = Field(None, max_length=500)
    phone: str | None = Field(None, max_length=40)
    date_of_birth: date
    home_address: str = Field(min_length=5, max_length=1000)
    country_of_residence: str = Field(min_length=2, max_length=60)


def _own_trustee(db: Session, user: User, trustee_id: uuid.UUID) -> Trustee:
    t = db.get(Trustee, trustee_id)
    if t is None or t.user_id != user.id:
        raise HTTPException(404, "Not found")  # only the trustee themselves
    return t


@router.post("/api/trustees/{trustee_id}/confirm")
def confirm_my_details(trustee_id: uuid.UUID, body: TrusteeConfirmIn, request: Request, db: Session = Depends(get_db, scope="function"),
                       user: User = Depends(current_user)) -> dict:
    t = _own_trustee(db, user, trustee_id)
    if body.date_of_birth >= date.today():
        raise HTTPException(422, "Check the date of birth")
    changed = [k for k, v in body.model_dump().items() if getattr(t, k) != v]
    for k, v in body.model_dump().items():
        setattr(t, k, v)
    t.details_confirmed_at = datetime.now(UTC)
    audit.record(db, action="trustee.details_confirmed", entity_type="trustee", entity_id=t.id, organisation_id=t.organisation_id,
                 actor_user_id=user.id, after={"changed_fields": changed}, ip=client_ip(request))
    return _trustee_self(t)


@router.get("/api/declarations/templates")
def declaration_templates() -> dict:
    return {"eligibility": {"version": reg.ELIGIBILITY_TEMPLATE_VERSION, "statement": reg.ELIGIBILITY_STATEMENT,
                            "questions": [{"key": k, "text": q} for k, q in reg.DISQUALIFICATION_QUESTIONS], "source": reg.DISQ},
            "conflicts_of_interest": {"version": reg.CONFLICT_TEMPLATE_VERSION, "statement": reg.CONFLICT_STATEMENT}}


class DeclarationIn(BaseModel):
    kind: Literal["eligibility", "conflicts_of_interest"]
    answers: dict
    signed_name: str = Field(min_length=2, max_length=200)
    agree: bool


@router.post("/api/trustees/{trustee_id}/declarations", status_code=201)
def make_declaration(trustee_id: uuid.UUID, body: DeclarationIn, request: Request, db: Session = Depends(get_db, scope="function"),
                     user: User = Depends(current_user)) -> dict:
    t = _own_trustee(db, user, trustee_id)
    if not body.agree:
        raise HTTPException(422, "Tick the box to confirm the statement")
    if " ".join(body.signed_name.lower().split()) != " ".join(t.full_name.lower().split()):
        raise HTTPException(422, "Type your full name exactly as it appears on your trustee record")
    if body.kind == "eligibility":
        keys = {k for k, _ in reg.DISQUALIFICATION_QUESTIONS} | {"willing_to_act", "details"}
        answers = {k: bool(body.answers.get(k)) for k in keys - {"details"}}
        answers["details"] = str(body.answers.get("details") or "")[:2000]
        statement, version = reg.ELIGIBILITY_STATEMENT, reg.ELIGIBILITY_TEMPLATE_VERSION
    else:
        answers = {"interests": str(body.answers.get("interests") or "")[:4000],
                   "receives_payment_or_benefit": bool(body.answers.get("receives_payment_or_benefit")),
                   "payment_details": str(body.answers.get("payment_details") or "")[:2000]}
        statement, version = reg.CONFLICT_STATEMENT, reg.CONFLICT_TEMPLATE_VERSION
    outcome = reg.declaration_outcome(body.kind, answers)
    d = TrusteeDeclaration(organisation_id=t.organisation_id, trustee_id=t.id, kind=body.kind, template_version=version,
                           answers=answers, statement=statement, outcome=outcome, signed_name=body.signed_name.strip(),
                           declared_by=user.id, ip=client_ip(request))
    db.add(d)
    db.flush()
    # The audit trail records that a declaration was made and its outcome, never the answers themselves.
    audit.record(db, action=f"trustee.declaration.{body.kind}", entity_type="trustee", entity_id=t.id,
                 organisation_id=t.organisation_id, actor_user_id=user.id, after={"outcome": outcome, "declaration_id": str(d.id)},
                 ip=client_ip(request))
    return {"id": str(d.id), "outcome": outcome, "declared_at": datetime.now(UTC).isoformat()}


@router.get("/api/churches/{org_id}/declarations")
def declarations_summary(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> list[dict]:
    org, perms = _church(db, user, org_id, P.trustees_manage)
    decl = reg.latest_declarations(db, org.id)
    private = P.trustees_view_private in perms
    out = []
    for t in db.execute(select(Trustee).where(Trustee.organisation_id == org.id, Trustee.status == "active")
                        .order_by(Trustee.full_name)).scalars():
        row = {"trustee_id": str(t.id), "full_name": t.full_name, "has_account": t.user_id is not None, "email": t.email,
               "details_confirmed_at": t.details_confirmed_at.isoformat() if t.details_confirmed_at else None}
        for kind in ("eligibility", "conflicts_of_interest"):
            d = decl.get((t.id, kind))
            row[kind] = None if not d else {"outcome": d.outcome, "declared_at": d.declared_at.isoformat(),
                                            **({"answers": d.answers} if private and d.outcome == "needs_review" else {})}
        out.append(row)
    return out


# ---------------------------------------------------------------- application builder

def _app_out(db: Session, a: RegistrationApplication, perms: set[P], user: User) -> dict:
    db.flush()  # sessions do not autoflush; checks must see this request's changes
    comp = reg.completeness(db, a)
    drafts = db.execute(select(NarrativeDraft).where(NarrativeDraft.application_id == a.id, NarrativeDraft.status != "superseded")
                        .order_by(NarrativeDraft.created_at)).scalars().all()
    trustees = db.execute(select(Trustee).where(Trustee.organisation_id == a.organisation_id, Trustee.status == "active")
                          .order_by(Trustee.full_name)).scalars().all()
    decl = reg.latest_declarations(db, a.organisation_id)
    appr = reg.approvals_status(db, a) if a.answers_hash else None
    me = _my_trustee(db, user, a.organisation_id)
    return {
        "id": str(a.id), "status": a.status, "status_label": STATUS_LABEL[a.status], "revision": a.revision,
        "answers": a.answers, "sources": a.sources, "approval_rule": a.approval_rule,
        "sections": reg.SECTIONS, "section_status": comp.section_status(),
        "questions": [{"key": k, "section": s, "label": lbl, "kind": kind} for k, (s, lbl, kind) in reg.QUESTIONS.items()],
        "checks": [c.__dict__ for c in comp.checks], "blocking": len(comp.blocking),
        "drafts": [{"id": str(d.id), "section_key": d.section_key, "text": d.text, "sentences": d.sentences, "method": d.method,
                    "model": d.model, "status": d.status, "approved_at": d.approved_at.isoformat() if d.approved_at else None}
                   for d in drafts],
        "trustees": [{"id": str(t.id), "full_name": t.full_name, "trustee_role": t.trustee_role,
                      "country_of_residence": t.country_of_residence, "confirmed": t.details_confirmed_at is not None,
                      "eligibility": decl[(t.id, "eligibility")].outcome if (t.id, "eligibility") in decl else None,
                      "conflicts": decl[(t.id, "conflicts_of_interest")].outcome if (t.id, "conflicts_of_interest") in decl else None}
                     for t in trustees],
        "approvals": appr,
        "submission": {"submitted_at": a.submitted_at.isoformat() if a.submitted_at else None,
                       "reference": a.submission_reference, "channel": a.submission_channel},
        "outcome": {"date": a.outcome_date.isoformat() if a.outcome_date else None, "charity_number": a.charity_number,
                    "notes": a.outcome_notes, "evidence_document_id": str(a.outcome_evidence_document_id) if a.outcome_evidence_document_id else None},
        "can_prepare": P.application_prepare in perms, "can_record_submission": P.application_submit in perms,
        "my_trustee_id": str(me.id) if me else None, "can_approve": bool(me and P.application_approve in perms),
        "can_download_pack": P.application_prepare in perms and P.trustees_view_private in perms,
    }


@router.get("/api/churches/{org_id}/applications/current")
def current_application(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    org, perms = _church(db, user, org_id, P.org_view)
    a = db.execute(select(RegistrationApplication).where(RegistrationApplication.organisation_id == org.id)
                   .order_by(RegistrationApplication.created_at.desc())).scalars().first()
    return {"application": _app_out(db, a, perms, user) if a else None, "can_prepare": P.application_prepare in perms}


@router.post("/api/churches/{org_id}/applications", status_code=201)
def start_application(org_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    org, perms = _church(db, user, org_id, P.application_prepare)
    if db.execute(select(RegistrationApplication).where(RegistrationApplication.organisation_id == org.id,
                                                        RegistrationApplication.status.in_(OPEN_STATUSES))).scalars().first():
        raise HTTPException(409, "There is already an application in progress")
    p = db.get(ChurchProfile, org.id)
    if p.registration_status == "registered":
        raise HTTPException(409, "This church is already recorded as registered")
    answers, sources = reg.prefill(db, org.id)
    a = RegistrationApplication(organisation_id=org.id, answers=answers, sources=sources, created_by=user.id)
    db.add(a)
    p.registration_status = "application_in_preparation"
    db.flush()
    audit.record(db, action="application.started", entity_type="registration_application", entity_id=a.id,
                 organisation_id=org.id, actor_user_id=user.id, after={"prefilled": sorted(answers)}, ip=client_ip(request))
    return _app_out(db, a, perms, user)


def _editable(a: RegistrationApplication) -> None:
    if a.status not in ("draft", "awaiting_approval", "approved"):
        raise HTTPException(409, "This application can no longer be changed")


def _bump(db: Session, a: RegistrationApplication, user: User, reason: str) -> None:
    """Any change after approval was requested sends the application back to draft: earlier approvals no longer count."""
    if a.status in ("awaiting_approval", "approved"):
        audit.record(db, action="application.returned_to_draft", entity_type="registration_application", entity_id=a.id,
                     organisation_id=a.organisation_id, actor_user_id=user.id, after={"reason": reason})
        a.status = "draft"
    a.revision += 1
    a.answers_hash = None


class AnswersIn(BaseModel):
    answers: dict


@router.patch("/api/applications/{app_id}/answers")
def save_answers(app_id: uuid.UUID, body: AnswersIn, request: Request, db: Session = Depends(get_db, scope="function"),
                 user: User = Depends(current_user)) -> dict:
    a, perms = _app(db, user, app_id, P.application_prepare)
    _editable(a)
    unknown = set(body.answers) - set(reg.QUESTIONS)
    if unknown:
        raise HTTPException(422, f"Unknown questions: {', '.join(sorted(unknown))}")
    blocked = set(body.answers) & set(reg.NARRATIVE_KEYS)
    if blocked:
        raise HTTPException(422, "Narrative answers are set by approving a draft")
    answers, sources = dict(a.answers), dict(a.sources)
    changed = {}
    for k, v in body.answers.items():
        kind = reg.QUESTIONS[k][2]
        if kind == "bool" and v is not None and not isinstance(v, bool):
            raise HTTPException(422, f"{k} must be yes or no")
        if isinstance(v, str):
            v = v.strip()[:5000]
        if answers.get(k) != v:
            changed[k] = v
            if v in (None, ""):
                answers.pop(k, None)
                sources.pop(k, None)
            else:
                answers[k] = v
                sources[k] = {"type": "entered", "by": str(user.id), "at": datetime.now(UTC).isoformat()}
    if changed:
        a.answers, a.sources = answers, sources
        _bump(db, a, user, "answers changed")
        audit.record(db, action="application.answers_saved", entity_type="registration_application", entity_id=a.id,
                     organisation_id=a.organisation_id, actor_user_id=user.id, after={"changed": sorted(changed)}, ip=client_ip(request))
    return _app_out(db, a, perms, user)


@router.post("/api/applications/{app_id}/refresh")
def refresh_from_records(app_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    """Pull in newly verified information. Answers a person typed in are kept."""
    a, perms = _app(db, user, app_id, P.application_prepare)
    _editable(a)
    fresh, fsrc = reg.prefill(db, a.organisation_id)
    answers, sources = dict(a.answers), dict(a.sources)
    updated = []
    for k, v in fresh.items():
        if sources.get(k, {}).get("type") == "entered" or k in reg.NARRATIVE_KEYS:
            continue
        if answers.get(k) != v:
            answers[k], sources[k] = v, fsrc[k]
            updated.append(k)
    if updated:
        a.answers, a.sources = answers, sources
        _bump(db, a, user, "refreshed from records")
        audit.record(db, action="application.refreshed", entity_type="registration_application", entity_id=a.id,
                     organisation_id=a.organisation_id, actor_user_id=user.id, after={"updated": updated}, ip=client_ip(request))
    return _app_out(db, a, perms, user)


class DraftIn(BaseModel):
    section_key: Literal["purpose_description", "activities_description", "public_benefit"]
    method: Literal["template", "ai"] = "template"


@router.post("/api/applications/{app_id}/drafts", status_code=201)
def make_draft(app_id: uuid.UUID, body: DraftIn, request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    a, perms = _app(db, user, app_id, P.application_prepare)
    _editable(a)
    if body.method == "ai":
        prof = db.get(ChurchProfile, a.organisation_id)
        if not prof.ai_extraction_enabled:
            raise HTTPException(409, "AI is turned off for this church. Use the standard draft, or turn AI on in Documents.")
        sentences, model = reg.ai_draft_narrative(db, a, body.section_key)
        method = "ai" if model else "template"
    else:
        sentences, model, method = reg.draft_narrative(db, a, body.section_key), None, "template"
    if not sentences:
        raise HTTPException(409, {"message": "There is not enough recorded information to draft this yet",
                                  "missing": ["the governing document's objects" if body.section_key == "purpose_description"
                                              else "the church's activities (with who benefits and whether they are open to the public)"]})
    for old in db.execute(select(NarrativeDraft).where(NarrativeDraft.application_id == a.id, NarrativeDraft.section_key == body.section_key,
                                                       NarrativeDraft.status == "draft")).scalars():
        old.status = "superseded"
    d = NarrativeDraft(organisation_id=a.organisation_id, application_id=a.id, section_key=body.section_key,
                       text=" ".join(s["text"] for s in sentences), sentences=sentences, method=method, model=model, created_by=user.id)
    db.add(d)
    db.flush()
    audit.record(db, action="application.draft_created", entity_type="narrative_draft", entity_id=d.id, organisation_id=a.organisation_id,
                 actor_user_id=user.id, after={"section": body.section_key, "method": method}, ip=client_ip(request))
    return _app_out(db, a, perms, user)


class DraftEditIn(BaseModel):
    text: str = Field(min_length=10, max_length=8000)


@router.patch("/api/narrative-drafts/{draft_id}")
def edit_draft(draft_id: uuid.UUID, body: DraftEditIn, request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    d = db.get(NarrativeDraft, draft_id)
    if d is None:
        raise HTTPException(404, "Not found")
    a, perms = _app(db, user, d.application_id, P.application_prepare)
    _editable(a)
    if d.status != "draft":
        raise HTTPException(409, "Only a draft that has not been approved can be edited. Create a new draft.")
    d.text = body.text.strip()
    d.method = "manual" if d.method == "template" else d.method
    audit.record(db, action="application.draft_edited", entity_type="narrative_draft", entity_id=d.id, organisation_id=d.organisation_id,
                 actor_user_id=user.id, after={"section": d.section_key}, ip=client_ip(request))
    return _app_out(db, a, perms, user)


@router.post("/api/narrative-drafts/{draft_id}/approve")
def approve_draft(draft_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    d = db.get(NarrativeDraft, draft_id)
    if d is None:
        raise HTTPException(404, "Not found")
    a, perms = _app(db, user, d.application_id, P.application_prepare)
    _editable(a)
    if d.status != "draft":
        raise HTTPException(409, "This draft is not open for approval")
    for old in db.execute(select(NarrativeDraft).where(NarrativeDraft.application_id == a.id, NarrativeDraft.section_key == d.section_key,
                                                       NarrativeDraft.status == "approved")).scalars():
        old.status = "superseded"
    d.status, d.approved_by, d.approved_at = "approved", user.id, datetime.now(UTC)
    answers, sources = dict(a.answers), dict(a.sources)
    answers[d.section_key] = d.text
    sources[d.section_key] = {"type": "approved_draft", "draft_id": str(d.id), "method": d.method}
    a.answers, a.sources = answers, sources
    _bump(db, a, user, "narrative approved")
    audit.record(db, action="application.draft_approved", entity_type="narrative_draft", entity_id=d.id, organisation_id=d.organisation_id,
                 actor_user_id=user.id, after={"section": d.section_key, "method": d.method}, ip=client_ip(request))
    return _app_out(db, a, perms, user)


class ApprovalRuleIn(BaseModel):
    approval_rule: Literal["majority", "all"]


@router.put("/api/applications/{app_id}/approval-rule")
def set_approval_rule(app_id: uuid.UUID, body: ApprovalRuleIn, request: Request, db: Session = Depends(get_db, scope="function"),
                      user: User = Depends(current_user)) -> dict:
    a, perms = _app(db, user, app_id, P.application_prepare)
    if a.status != "draft":
        raise HTTPException(409, "Change the approval rule before asking trustees to approve")
    a.approval_rule = body.approval_rule
    audit.record(db, action="application.approval_rule", entity_type="registration_application", entity_id=a.id,
                 organisation_id=a.organisation_id, actor_user_id=user.id, after={"rule": body.approval_rule}, ip=client_ip(request))
    return _app_out(db, a, perms, user)


@router.post("/api/applications/{app_id}/request-approval")
def request_approval(app_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    a, perms = _app(db, user, app_id, P.application_prepare)
    if a.status != "draft":
        raise HTTPException(409, "Only an application being prepared can be sent for approval")
    comp = reg.completeness(db, a)
    if comp.blocking:
        raise HTTPException(409, {"message": "Some required items are still outstanding", "missing": [c.message for c in comp.blocking]})
    a.answers_hash = reg.answers_hash(a.answers)
    a.status = "awaiting_approval"
    org = db.get(Organisation, a.organisation_id)
    for t in db.execute(select(Trustee).where(Trustee.organisation_id == a.organisation_id, Trustee.status == "active",
                                              Trustee.user_id.is_not(None))).scalars():
        db.add(Notification(user_id=t.user_id, organisation_id=a.organisation_id, kind="application_approval",
                            title="Your registration application is ready for approval",
                            body=f"Please review and approve the Charity Commission registration application for {org.name}.",
                            link=f"/app/churches/{org.id}/application"))
    audit.record(db, action="application.approval_requested", entity_type="registration_application", entity_id=a.id,
                 organisation_id=a.organisation_id, actor_user_id=user.id, after={"revision": a.revision, "hash": a.answers_hash},
                 ip=client_ip(request))
    return _app_out(db, a, perms, user)


class ApprovalIn(BaseModel):
    decision: Literal["approved", "changes_requested"]
    comment: str | None = Field(None, max_length=2000)
    signed_name: str = Field(min_length=2, max_length=200)
    revision: int


@router.post("/api/applications/{app_id}/approvals", status_code=201)
def record_approval(app_id: uuid.UUID, body: ApprovalIn, request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    a, perms = _app(db, user, app_id, P.application_approve)
    t = _my_trustee(db, user, a.organisation_id)
    if t is None:
        raise HTTPException(403, "Only the church's trustees can approve the application")
    if a.status != "awaiting_approval":
        raise HTTPException(409, "This application is not waiting for approval")
    if body.revision != a.revision or a.answers_hash != reg.answers_hash(a.answers):
        raise HTTPException(409, "The application has changed since you opened it. Please review it again.")
    if " ".join(body.signed_name.lower().split()) != " ".join(t.full_name.lower().split()):
        raise HTTPException(422, "Type your full name exactly as it appears on your trustee record")
    if body.decision == "changes_requested" and not body.comment:
        raise HTTPException(422, "Say what needs to change")
    db.add(ApplicationApproval(organisation_id=a.organisation_id, application_id=a.id, trustee_id=t.id, user_id=user.id,
                               revision=a.revision, answers_hash=a.answers_hash, decision=body.decision, comment=body.comment,
                               signed_name=body.signed_name.strip(), ip=client_ip(request)))
    db.flush()
    audit.record(db, action=f"application.{body.decision}", entity_type="registration_application", entity_id=a.id,
                 organisation_id=a.organisation_id, actor_user_id=user.id, after={"trustee_id": str(t.id), "revision": a.revision},
                 ip=client_ip(request))
    st = reg.approvals_status(db, a)
    if st["met"]:
        a.status = "approved"
        audit.record(db, action="application.approved_by_trustees", entity_type="registration_application", entity_id=a.id,
                     organisation_id=a.organisation_id, actor_user_id=user.id, after={"approved": st["approved"], "needed": st["needed"]})
    return _app_out(db, a, perms, user)


@router.get("/api/applications/{app_id}/pack")
def download_pack(app_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> Response:
    from app.services.application_pack import build_pack
    a, perms = _app(db, user, app_id, P.application_prepare)
    if P.trustees_view_private not in perms:
        raise HTTPException(403, "The pack contains trustees' private details. Ask the church administrator or secretary.")
    data = build_pack(db, a)
    audit.record(db, action="application.pack_downloaded", entity_type="registration_application", entity_id=a.id,
                 organisation_id=a.organisation_id, actor_user_id=user.id, after={"revision": a.revision, "status": a.status})
    return Response(data, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="registration-pack-rev{a.revision}.zip"', "Cache-Control": "no-store, private"})


class SubmissionIn(BaseModel):
    submitted_on: date
    reference: str = Field(min_length=3, max_length=120)
    channel: str = Field("Charity Commission online registration service", max_length=120)
    confirm_submitted_by_church: bool


@router.post("/api/applications/{app_id}/submission")
def record_submission(app_id: uuid.UUID, body: SubmissionIn, request: Request, db: Session = Depends(get_db, scope="function"),
                      user: User = Depends(current_user)) -> dict:
    a, perms = _app(db, user, app_id, P.application_submit)
    if a.status != "approved":
        raise HTTPException(409, "The trustees must approve the application before it is submitted")
    if a.answers_hash != reg.answers_hash(a.answers):
        raise HTTPException(409, "The application changed after approval")
    if not body.confirm_submitted_by_church:
        raise HTTPException(422, "Confirm that you submitted the application through the Charity Commission's service")
    if body.submitted_on > date.today():
        raise HTTPException(422, "The submission date cannot be in the future")
    a.status, a.submitted_at, a.submission_reference, a.submission_channel, a.submitted_by = (
        "submitted", body.submitted_on, body.reference.strip(), body.channel.strip(), user.id)
    db.get(ChurchProfile, a.organisation_id).registration_status = "application_submitted"
    audit.record(db, action="application.submission_recorded", entity_type="registration_application", entity_id=a.id,
                 organisation_id=a.organisation_id, actor_user_id=user.id,
                 after={"reference": a.submission_reference, "date": body.submitted_on.isoformat(), "channel": a.submission_channel},
                 ip=client_ip(request))
    return _app_out(db, a, perms, user)


class OutcomeIn(BaseModel):
    outcome: Literal["registered", "refused", "withdrawn"]
    decision_date: date
    charity_number: str | None = Field(None, pattern=r"^\d{6,7}(-\d{1,2})?$")
    evidence_document_id: uuid.UUID | None = None
    notes: str | None = Field(None, max_length=2000)


@router.post("/api/applications/{app_id}/outcome")
def record_outcome(app_id: uuid.UUID, body: OutcomeIn, request: Request, db: Session = Depends(get_db, scope="function"),
                   user: User = Depends(current_user)) -> dict:
    a, perms = _app(db, user, app_id, P.application_submit)
    if a.status != "submitted" and not (body.outcome == "withdrawn" and a.status in OPEN_STATUSES):
        raise HTTPException(409, "Record the submission first")
    p = db.get(ChurchProfile, a.organisation_id)
    if body.outcome == "registered":
        if not body.charity_number:
            raise HTTPException(422, "Enter the registered charity number from the Commission's decision")
        doc = db.get(DocumentRecord, body.evidence_document_id) if body.evidence_document_id else None
        if doc is None or doc.organisation_id != a.organisation_id:
            raise HTTPException(422, "Upload the Commission's confirmation (email or letter) and select it as evidence")
        a.charity_number = body.charity_number
        p.registration_status, p.charity_number, p.already_registered = "registered", body.charity_number, True
    else:
        p.registration_status = "not_started" if body.outcome == "withdrawn" else "application_refused"
    a.status, a.outcome_date, a.outcome_notes = body.outcome, body.decision_date, body.notes
    a.outcome_evidence_document_id, a.outcome_recorded_by = body.evidence_document_id, user.id
    audit.record(db, action=f"application.outcome.{body.outcome}", entity_type="registration_application", entity_id=a.id,
                 organisation_id=a.organisation_id, actor_user_id=user.id,
                 after={"charity_number": body.charity_number, "date": body.decision_date.isoformat(),
                        "evidence_document_id": str(body.evidence_document_id) if body.evidence_document_id else None},
                 ip=client_ip(request))
    return _app_out(db, a, perms, user)

