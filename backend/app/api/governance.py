"""Phase 5 governance API: policies and reviews, example templates, safeguarding oversight, the
serious incident log, risk register and insurance records.

The platform never decides whether a serious incident must be reported. It shows the
Commission's guidance and records the trustees' own decision and reason.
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
from app.models import (ComplianceSettings, DocumentRecord, GovernancePolicy, InsuranceRecord, Organisation, OrgType, PolicyReview,
                        RiskEntry, SafeguardingOversight, SeriousIncident, Trustee, User)
from app.security.rbac import P, permissions_for
from app.services import audit
from app.services import governance as gv
from app.services.access import require
from app.services.compliance import INCIDENT_CATEGORIES
from app.services.rules import RuleSetNotFound, active_rule_set

router = APIRouter(tags=["governance"])
EDIT = {P.compliance_manage, P.church_profile_edit}
INCIDENT_VIEW = {P.compliance_manage, P.application_approve}


def _church(db: Session, user: User, org_id: uuid.UUID, perm: P = P.org_view) -> tuple[Organisation, set[P]]:
    org, roles = require(db, user.id, org_id, perm)
    if org.type != OrgType.church:
        raise HTTPException(404, "Church not found")
    return org, permissions_for(roles)


def _need(perms: set[P], anyof: set[P], msg: str = "You do not have permission to change governance records") -> None:
    if not perms & anyof:
        raise HTTPException(403, msg)


def _today() -> date:
    return datetime.now(UTC).date()


def _doc(db: Session, org_id: uuid.UUID, doc_id: uuid.UUID | None) -> uuid.UUID | None:
    if doc_id is None:
        return None
    d = db.get(DocumentRecord, doc_id)
    if d is None or d.organisation_id != org_id or d.archived_at is not None:
        raise HTTPException(422, "Choose one of the church's current documents")
    return d.id


def _review_months(db: Session, org_id: uuid.UUID, policy_type: str) -> int:
    try:
        vals = active_rule_set(db, "governance.review_cycles", _today()).values()
    except RuleSetNotFound:
        vals = {"policy_review_months": 12, "safeguarding_policy_review_months": 12}
    if policy_type == "safeguarding":
        return int(vals["safeguarding_policy_review_months"])
    s = db.get(ComplianceSettings, org_id)
    return int(s.policy_review_months) if s and s.policy_review_months else int(vals["policy_review_months"])


def _policy_out(db: Session, p: GovernancePolicy, today: date) -> dict:
    label, cls, basis, src = gv.POLICY_TYPES.get(p.policy_type, gv.POLICY_TYPES["other"])
    doc = db.get(DocumentRecord, p.document_id) if p.document_id else None
    reviews = db.execute(select(PolicyReview).where(PolicyReview.policy_id == p.id).order_by(PolicyReview.reviewed_on.desc())).scalars().all()
    return {"id": str(p.id), "policy_type": p.policy_type, "type_label": label, "classification": cls, "basis": basis, "source": src,
            "title": p.title, "status": p.status, "state": gv.policy_state(p.review_due, p.status, today),
            "adopted_on": p.adopted_on.isoformat() if p.adopted_on else None,
            "last_reviewed_on": p.last_reviewed_on.isoformat() if p.last_reviewed_on else None,
            "review_due": p.review_due.isoformat() if p.review_due else None, "owner_name": p.owner_name,
            "from_template": p.from_template, "document": {"id": str(doc.id), "name": doc.name} if doc else None,
            "reviews": [{"reviewed_on": r.reviewed_on.isoformat(), "outcome": r.outcome, "notes": r.notes,
                         "approved_at_meeting_on": r.approved_at_meeting_on.isoformat() if r.approved_at_meeting_on else None}
                        for r in reviews]}


def _sg_out(db: Session, sg: SafeguardingOversight | None) -> dict:
    if sg is None:
        return {"lead_name": None, "deputy_name": None, "trustee_lead_id": None, "policy_id": None, "last_training_on": None,
                "last_trustee_review_on": None, "actions": []}
    return {"lead_name": sg.lead_name, "deputy_name": sg.deputy_name,
            "trustee_lead_id": str(sg.trustee_lead_id) if sg.trustee_lead_id else None,
            "policy_id": str(sg.policy_id) if sg.policy_id else None,
            "last_training_on": sg.last_training_on.isoformat() if sg.last_training_on else None,
            "last_trustee_review_on": sg.last_trustee_review_on.isoformat() if sg.last_trustee_review_on else None,
            "actions": sg.actions or []}


def _incident_out(i: SeriousIncident) -> dict:
    return {"id": str(i.id), "became_aware_on": i.became_aware_on.isoformat(), "category": i.category,
            "category_label": INCIDENT_CATEGORIES.get(i.category, i.category), "summary": i.summary, "status": i.status,
            "reported_on": i.reported_on.isoformat() if i.reported_on else None, "commission_reference": i.commission_reference,
            "other_bodies_notified": i.other_bodies_notified, "decision_reason": i.decision_reason,
            "decided_at": i.decided_at.isoformat() if i.decided_at else None}


def _risk_out(r: RiskEntry) -> dict:
    return {"id": str(r.id), "title": r.title, "category": r.category, "likelihood": r.likelihood, "impact": r.impact,
            "score": r.likelihood * r.impact, "level": "high" if r.likelihood * r.impact >= 15 else "medium" if r.likelihood * r.impact >= 8 else "low",
            "controls": r.controls, "owner_name": r.owner_name, "review_due": r.review_due.isoformat() if r.review_due else None,
            "status": r.status}


def _ins_out(db: Session, i: InsuranceRecord, today: date) -> dict:
    doc = db.get(DocumentRecord, i.document_id) if i.document_id else None
    days = (i.expires_on - today).days
    return {"id": str(i.id), "cover_type": i.cover_type, "insurer": i.insurer, "starts_on": i.starts_on.isoformat() if i.starts_on else None,
            "expires_on": i.expires_on.isoformat(), "days_to_expiry": days,
            "state": "expired" if days < 0 else "due_soon" if days <= 60 else "current", "notes": i.notes,
            "document": {"id": str(doc.id), "name": doc.name} if doc else None}


@router.get("/api/churches/{org_id}/governance")
def governance(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    org, perms = _church(db, user, org_id)
    today = _today()
    pols = db.execute(select(GovernancePolicy).where(GovernancePolicy.organisation_id == org.id)
                      .order_by(GovernancePolicy.policy_type, GovernancePolicy.created_at)).scalars().all()
    risks = db.execute(select(RiskEntry).where(RiskEntry.organisation_id == org.id).order_by(RiskEntry.created_at)).scalars().all()
    ins = db.execute(select(InsuranceRecord).where(InsuranceRecord.organisation_id == org.id).order_by(InsuranceRecord.expires_on)).scalars().all()
    trustees = db.execute(select(Trustee).where(Trustee.organisation_id == org.id, Trustee.status == "active")).scalars().all()
    out = {
        "policies": [_policy_out(db, p, today) for p in pols],
        "policy_types": [{"key": k, "label": v[0], "classification": v[1], "basis": v[2], "source": v[3],
                          "has_template": k in gv.TEMPLATES} for k, v in gv.POLICY_TYPES.items()],
        "template_notice": gv.TEMPLATE_NOTICE,
        "safeguarding": _sg_out(db, db.get(SafeguardingOversight, org.id)),
        "risks": [_risk_out(r) for r in sorted(risks, key=lambda r: (r.status != "open", -(r.likelihood * r.impact)))],
        "insurance": [_ins_out(db, i, today) for i in ins],
        "trustees": [{"id": str(t.id), "name": t.full_name} for t in trustees],
        "incident_categories": INCIDENT_CATEGORIES, "incident_guidance": gv.INCIDENT_GUIDANCE,
        "can": {"edit": bool(perms & EDIT), "incidents": bool(perms & INCIDENT_VIEW), "record_incidents": P.compliance_manage in perms},
        "incidents": None,
    }
    if perms & INCIDENT_VIEW:
        rows = db.execute(select(SeriousIncident).where(SeriousIncident.organisation_id == org.id)
                          .order_by(SeriousIncident.became_aware_on.desc())).scalars().all()
        out["incidents"] = [_incident_out(i) for i in rows]
    return out


# ---------------------------------------------------------------- policies

class PolicyIn(BaseModel):
    policy_type: str
    title: str | None = Field(None, max_length=200)
    owner_name: str | None = Field(None, max_length=200)
    document_id: uuid.UUID | None = None
    from_template: bool = False


@router.post("/api/churches/{org_id}/policies", status_code=201)
def add_policy(org_id: uuid.UUID, body: PolicyIn, request: Request, db: Session = Depends(get_db, scope="function"),
               user: User = Depends(current_user)) -> dict:
    org, perms = _church(db, user, org_id)
    _need(perms, EDIT)
    if body.policy_type not in gv.POLICY_TYPES:
        raise HTTPException(422, "Unknown policy type")
    if body.from_template and body.policy_type not in gv.TEMPLATES:
        raise HTTPException(422, "There is no example template for this policy type")
    p = GovernancePolicy(organisation_id=org.id, policy_type=body.policy_type, title=body.title or gv.POLICY_TYPES[body.policy_type][0],
                         owner_name=body.owner_name, document_id=_doc(db, org.id, body.document_id), status="draft",
                         from_template=body.policy_type if body.from_template else None, created_by=user.id)
    db.add(p)
    db.flush()
    audit.record(db, action="policy.created", entity_type="governance_policy", entity_id=p.id, organisation_id=org.id,
                 actor_user_id=user.id, after={"type": p.policy_type, "from_template": bool(p.from_template)}, ip=client_ip(request))
    return _policy_out(db, p, _today())


def _policy(db: Session, user: User, policy_id: uuid.UUID) -> tuple[GovernancePolicy, set[P]]:
    p = db.get(GovernancePolicy, policy_id)
    if p is None:
        raise HTTPException(404, "Policy not found")
    _, perms = _church(db, user, p.organisation_id)
    _need(perms, EDIT)
    return p, perms


class PolicyPatch(BaseModel):
    title: str | None = Field(None, max_length=200)
    owner_name: str | None = Field(None, max_length=200)
    document_id: uuid.UUID | None = None
    review_due: date | None = None


@router.patch("/api/policies/{policy_id}")
def edit_policy(policy_id: uuid.UUID, body: PolicyPatch, request: Request, db: Session = Depends(get_db, scope="function"),
                user: User = Depends(current_user)) -> dict:
    p, _ = _policy(db, user, policy_id)
    fields = body.model_fields_set
    if "title" in fields and body.title:
        p.title = body.title
    if "owner_name" in fields:
        p.owner_name = body.owner_name
    if "document_id" in fields:
        p.document_id = _doc(db, p.organisation_id, body.document_id)
    if "review_due" in fields:
        p.review_due = body.review_due
    audit.record(db, action="policy.edited", entity_type="governance_policy", entity_id=p.id, organisation_id=p.organisation_id,
                 actor_user_id=user.id, after={k: str(getattr(body, k)) for k in fields}, ip=client_ip(request))
    return _policy_out(db, p, _today())


class AdoptIn(BaseModel):
    adopted_on: date
    document_id: uuid.UUID | None = None
    approved_at_meeting_on: date | None = None


@router.post("/api/policies/{policy_id}/adopt")
def adopt_policy(policy_id: uuid.UUID, body: AdoptIn, request: Request, db: Session = Depends(get_db, scope="function"),
                 user: User = Depends(current_user)) -> dict:
    p, _ = _policy(db, user, policy_id)
    if p.status == "retired":
        raise HTTPException(409, "This policy has been retired")
    if body.adopted_on > _today():
        raise HTTPException(422, "The adoption date cannot be in the future")
    if body.document_id:
        p.document_id = _doc(db, p.organisation_id, body.document_id)
    if p.document_id is None:
        raise HTTPException(422, "Upload the final policy the trustees adopted and select it")
    if p.from_template:
        doc = db.get(DocumentRecord, p.document_id)
        if doc and doc.name.lower().startswith("example template"):
            raise HTTPException(422, "Upload the church's completed policy, not the example template")
    p.status, p.adopted_on, p.last_reviewed_on = "adopted", body.adopted_on, body.adopted_on
    p.review_due = gv.review_due(body.adopted_on, _review_months(db, p.organisation_id, p.policy_type))
    audit.record(db, action="policy.adopted", entity_type="governance_policy", entity_id=p.id, organisation_id=p.organisation_id,
                 actor_user_id=user.id, after={"adopted_on": body.adopted_on.isoformat(), "review_due": p.review_due.isoformat()},
                 ip=client_ip(request))
    return _policy_out(db, p, _today())


class ReviewIn(BaseModel):
    reviewed_on: date
    outcome: Literal["no_change", "updated"]
    notes: str | None = Field(None, max_length=2000)
    approved_at_meeting_on: date | None = None
    document_id: uuid.UUID | None = None


@router.post("/api/policies/{policy_id}/reviews", status_code=201)
def review_policy(policy_id: uuid.UUID, body: ReviewIn, request: Request, db: Session = Depends(get_db, scope="function"),
                  user: User = Depends(current_user)) -> dict:
    p, _ = _policy(db, user, policy_id)
    if p.status != "adopted":
        raise HTTPException(409, "Only an adopted policy can be reviewed")
    if body.reviewed_on > _today():
        raise HTTPException(422, "The review date cannot be in the future")
    if body.outcome == "updated":
        if not body.document_id:
            raise HTTPException(422, "Upload the updated policy and select it")
        p.document_id = _doc(db, p.organisation_id, body.document_id)
    nxt = gv.review_due(body.reviewed_on, _review_months(db, p.organisation_id, p.policy_type))
    db.add(PolicyReview(organisation_id=p.organisation_id, policy_id=p.id, reviewed_on=body.reviewed_on, outcome=body.outcome,
                        notes=body.notes, approved_at_meeting_on=body.approved_at_meeting_on, next_review_due=nxt, reviewed_by=user.id))
    p.last_reviewed_on, p.review_due = body.reviewed_on, nxt
    db.flush()
    audit.record(db, action="policy.reviewed", entity_type="governance_policy", entity_id=p.id, organisation_id=p.organisation_id,
                 actor_user_id=user.id, after={"reviewed_on": body.reviewed_on.isoformat(), "outcome": body.outcome,
                                               "next_review_due": nxt.isoformat()}, ip=client_ip(request))
    return _policy_out(db, p, _today())


@router.post("/api/policies/{policy_id}/retire")
def retire_policy(policy_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    p, _ = _policy(db, user, policy_id)
    p.status = "retired"
    audit.record(db, action="policy.retired", entity_type="governance_policy", entity_id=p.id, organisation_id=p.organisation_id,
                 actor_user_id=user.id, ip=client_ip(request))
    return _policy_out(db, p, _today())


@router.get("/api/churches/{org_id}/policy-templates/{key}.docx")
def download_template(org_id: uuid.UUID, key: str, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> Response:
    org, _ = _church(db, user, org_id)
    if key not in gv.TEMPLATES:
        raise HTTPException(404, "No template for this policy type")
    return Response(gv.template_docx(key, org.name),
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="example-template-{key.replace("_", "-")}.docx"'})


# ---------------------------------------------------------------- safeguarding oversight

class SafeguardingIn(BaseModel):
    lead_name: str | None = Field(None, max_length=200)
    deputy_name: str | None = Field(None, max_length=200)
    trustee_lead_id: uuid.UUID | None = None
    policy_id: uuid.UUID | None = None
    last_training_on: date | None = None
    last_trustee_review_on: date | None = None


@router.put("/api/churches/{org_id}/safeguarding")
def put_safeguarding(org_id: uuid.UUID, body: SafeguardingIn, request: Request, db: Session = Depends(get_db, scope="function"),
                     user: User = Depends(current_user)) -> dict:
    org, perms = _church(db, user, org_id)
    _need(perms, EDIT)
    for d in (body.last_training_on, body.last_trustee_review_on):
        if d and d > _today():
            raise HTTPException(422, "Dates cannot be in the future")
    if body.trustee_lead_id:
        t = db.get(Trustee, body.trustee_lead_id)
        if t is None or t.organisation_id != org.id:
            raise HTTPException(422, "Choose one of the church's trustees")
    if body.policy_id:
        pol = db.get(GovernancePolicy, body.policy_id)
        if pol is None or pol.organisation_id != org.id:
            raise HTTPException(422, "Choose one of the church's policies")
    sg = db.get(SafeguardingOversight, org.id)
    if sg is None:
        sg = SafeguardingOversight(organisation_id=org.id, actions=[])
        db.add(sg)
    for k in body.model_fields_set:
        setattr(sg, k, getattr(body, k))
    sg.updated_by = user.id
    db.flush()
    audit.record(db, action="safeguarding.updated", entity_type="safeguarding_oversight", entity_id=org.id, organisation_id=org.id,
                 actor_user_id=user.id, after={k: str(getattr(body, k)) for k in body.model_fields_set}, ip=client_ip(request))
    return _sg_out(db, sg)


class ActionIn(BaseModel):
    text: str = Field(min_length=3, max_length=300)
    due: date | None = None


@router.post("/api/churches/{org_id}/safeguarding/actions", status_code=201)
def add_action(org_id: uuid.UUID, body: ActionIn, request: Request, db: Session = Depends(get_db, scope="function"),
               user: User = Depends(current_user)) -> dict:
    org, perms = _church(db, user, org_id)
    _need(perms, EDIT)
    gv.reject_personal_details(body.text, "action")
    sg = db.get(SafeguardingOversight, org.id)
    if sg is None:
        sg = SafeguardingOversight(organisation_id=org.id, actions=[])
        db.add(sg)
    sg.actions = [*(sg.actions or []), {"id": uuid.uuid4().hex[:12], "text": body.text, "due": body.due.isoformat() if body.due else None,
                                        "done_on": None}]
    db.flush()
    audit.record(db, action="safeguarding.action_added", entity_type="safeguarding_oversight", entity_id=org.id, organisation_id=org.id,
                 actor_user_id=user.id, ip=client_ip(request))
    return _sg_out(db, sg)


@router.post("/api/churches/{org_id}/safeguarding/actions/{action_id}/done")
def complete_action(org_id: uuid.UUID, action_id: str, request: Request, db: Session = Depends(get_db, scope="function"),
                    user: User = Depends(current_user)) -> dict:
    org, perms = _church(db, user, org_id)
    _need(perms, EDIT)
    sg = db.get(SafeguardingOversight, org.id)
    if sg is None or not any(a["id"] == action_id for a in sg.actions):
        raise HTTPException(404, "Action not found")
    sg.actions = [{**a, "done_on": _today().isoformat()} if a["id"] == action_id else a for a in sg.actions]
    audit.record(db, action="safeguarding.action_done", entity_type="safeguarding_oversight", entity_id=org.id, organisation_id=org.id,
                 actor_user_id=user.id, after={"action": action_id}, ip=client_ip(request))
    return _sg_out(db, sg)


# ---------------------------------------------------------------- serious incidents

class IncidentIn(BaseModel):
    became_aware_on: date
    category: str
    summary: str = Field(min_length=5, max_length=600)


@router.post("/api/churches/{org_id}/serious-incidents", status_code=201)
def add_incident(org_id: uuid.UUID, body: IncidentIn, request: Request, db: Session = Depends(get_db, scope="function"),
                 user: User = Depends(current_user)) -> dict:
    org, _ = _church(db, user, org_id, P.compliance_manage)
    if body.category not in INCIDENT_CATEGORIES:
        raise HTTPException(422, "Choose one of the Commission's incident categories")
    if body.became_aware_on > _today():
        raise HTTPException(422, "The date cannot be in the future")
    gv.reject_personal_details(body.summary, "summary")
    i = SeriousIncident(organisation_id=org.id, became_aware_on=body.became_aware_on, category=body.category, summary=body.summary,
                        status="under_consideration", created_by=user.id)
    db.add(i)
    db.flush()
    audit.record(db, action="serious_incident.recorded", entity_type="serious_incident", entity_id=i.id, organisation_id=org.id,
                 actor_user_id=user.id, after={"category": body.category}, ip=client_ip(request))
    out = _incident_out(i)
    out["guidance"] = ("The Commission's guidance says to report an actual or alleged serious incident promptly. The trustees are "
                       "responsible for deciding whether this must be reported. SanctumSure does not make that decision.")
    out["guidance_url"] = gv.INCIDENT_GUIDANCE
    return out


class IncidentDecisionIn(BaseModel):
    status: Literal["reported", "decided_not_reportable", "under_consideration"]
    reported_on: date | None = None
    commission_reference: str | None = Field(None, max_length=120)
    other_bodies_notified: str | None = Field(None, max_length=300)
    decision_reason: str | None = Field(None, max_length=2000)


@router.patch("/api/serious-incidents/{incident_id}")
def decide_incident(incident_id: uuid.UUID, body: IncidentDecisionIn, request: Request, db: Session = Depends(get_db, scope="function"),
                    user: User = Depends(current_user)) -> dict:
    i = db.get(SeriousIncident, incident_id)
    if i is None:
        raise HTTPException(404, "Not found")
    _church(db, user, i.organisation_id, P.compliance_manage)
    if body.status == "reported":
        if not body.reported_on:
            raise HTTPException(422, "Enter the date it was reported to the Commission")
        if body.reported_on > _today() or body.reported_on < i.became_aware_on:
            raise HTTPException(422, "The report date must be between the date the church became aware and today")
    if body.status == "decided_not_reportable" and not (body.decision_reason and len(body.decision_reason.strip()) >= 10):
        raise HTTPException(422, "Record the trustees' reason for deciding it does not need to be reported")
    gv.reject_personal_details(body.decision_reason, "reason")
    gv.reject_personal_details(body.other_bodies_notified, "other bodies notified")
    before = {"status": i.status}
    i.status, i.reported_on, i.commission_reference = body.status, body.reported_on, body.commission_reference
    i.other_bodies_notified, i.decision_reason = body.other_bodies_notified, body.decision_reason
    i.decided_by, i.decided_at = (user.id, datetime.now(UTC)) if body.status != "under_consideration" else (None, None)
    audit.record(db, action="serious_incident.decision", entity_type="serious_incident", entity_id=i.id, organisation_id=i.organisation_id,
                 actor_user_id=user.id, before=before, after={"status": body.status}, ip=client_ip(request))
    return _incident_out(i)


# ---------------------------------------------------------------- risks and insurance

RISK_CATEGORIES = {"governance", "financial", "operational", "safeguarding", "property", "compliance", "reputational", "people", "other"}


class RiskIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    category: str
    likelihood: int = Field(ge=1, le=5)
    impact: int = Field(ge=1, le=5)
    controls: str | None = Field(None, max_length=2000)
    owner_name: str | None = Field(None, max_length=200)
    review_due: date | None = None
    status: Literal["open", "closed"] = "open"


@router.post("/api/churches/{org_id}/risks", status_code=201)
def add_risk(org_id: uuid.UUID, body: RiskIn, request: Request, db: Session = Depends(get_db, scope="function"),
             user: User = Depends(current_user)) -> dict:
    org, perms = _church(db, user, org_id)
    _need(perms, EDIT)
    if body.category not in RISK_CATEGORIES:
        raise HTTPException(422, "Unknown risk category")
    r = RiskEntry(organisation_id=org.id, **body.model_dump())
    db.add(r)
    db.flush()
    audit.record(db, action="risk.added", entity_type="risk", entity_id=r.id, organisation_id=org.id, actor_user_id=user.id,
                 after={"title": r.title}, ip=client_ip(request))
    return _risk_out(r)


@router.put("/api/risks/{risk_id}")
def edit_risk(risk_id: uuid.UUID, body: RiskIn, request: Request, db: Session = Depends(get_db, scope="function"),
              user: User = Depends(current_user)) -> dict:
    r = db.get(RiskEntry, risk_id)
    if r is None:
        raise HTTPException(404, "Not found")
    _, perms = _church(db, user, r.organisation_id)
    _need(perms, EDIT)
    if body.category not in RISK_CATEGORIES:
        raise HTTPException(422, "Unknown risk category")
    for k, v in body.model_dump().items():
        setattr(r, k, v)
    audit.record(db, action="risk.edited", entity_type="risk", entity_id=r.id, organisation_id=r.organisation_id, actor_user_id=user.id,
                 after={"status": r.status, "score": r.likelihood * r.impact}, ip=client_ip(request))
    return _risk_out(r)


class InsuranceIn(BaseModel):
    cover_type: str = Field(min_length=2, max_length=60)
    insurer: str | None = Field(None, max_length=200)
    starts_on: date | None = None
    expires_on: date
    document_id: uuid.UUID | None = None
    notes: str | None = Field(None, max_length=1000)


@router.post("/api/churches/{org_id}/insurance", status_code=201)
def add_insurance(org_id: uuid.UUID, body: InsuranceIn, request: Request, db: Session = Depends(get_db, scope="function"),
                  user: User = Depends(current_user)) -> dict:
    org, perms = _church(db, user, org_id)
    _need(perms, EDIT | {P.finance_edit})
    if body.starts_on and body.starts_on >= body.expires_on:
        raise HTTPException(422, "The expiry date must be after the start date")
    i = InsuranceRecord(organisation_id=org.id, **{**body.model_dump(), "document_id": _doc(db, org.id, body.document_id)})
    db.add(i)
    db.flush()
    audit.record(db, action="insurance.added", entity_type="insurance", entity_id=i.id, organisation_id=org.id, actor_user_id=user.id,
                 after={"cover_type": i.cover_type, "expires_on": i.expires_on.isoformat()}, ip=client_ip(request))
    return _ins_out(db, i, _today())


@router.put("/api/insurance/{record_id}")
def edit_insurance(record_id: uuid.UUID, body: InsuranceIn, request: Request, db: Session = Depends(get_db, scope="function"),
                   user: User = Depends(current_user)) -> dict:
    i = db.get(InsuranceRecord, record_id)
    if i is None:
        raise HTTPException(404, "Not found")
    _, perms = _church(db, user, i.organisation_id)
    _need(perms, EDIT | {P.finance_edit})
    if body.starts_on and body.starts_on >= body.expires_on:
        raise HTTPException(422, "The expiry date must be after the start date")
    for k, v in {**body.model_dump(), "document_id": _doc(db, i.organisation_id, body.document_id)}.items():
        setattr(i, k, v)
    audit.record(db, action="insurance.edited", entity_type="insurance", entity_id=i.id, organisation_id=i.organisation_id,
                 actor_user_id=user.id, after={"expires_on": i.expires_on.isoformat()}, ip=client_ip(request))
    return _ins_out(db, i, _today())
