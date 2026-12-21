import uuid
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import client_ip, current_user, get_db
from app.api.schemas import RuleSetProposalIn
from app.models import Organisation, OrgType, RegulatoryRule, RegulatoryRuleSet, RegulatoryUpdate, User
from app.security.rbac import P, permissions_for
from app.services import audit
from app.services.access import roles_for

router = APIRouter(prefix="/api/rules", tags=["regulatory rules"])
CLASSIFICATIONS = {"legal_requirement", "commission_guidance", "denominational_requirement", "good_practice",
                   "platform_option"}


def _platform_perms(db: Session, user: User) -> set[P]:
    # Under RLS the platform root is only visible to users who hold a platform membership.
    root = db.scalars(select(Organisation).where(Organisation.type == OrgType.platform)).first()
    return permissions_for(roles_for(db, user.id, root)) if root else set()


def _out(rs: RegulatoryRuleSet, with_rules: bool = True) -> dict:
    d = {"id": str(rs.id), "key": rs.key, "version": rs.version, "title": rs.title, "jurisdiction": rs.jurisdiction,
         "effective_from": rs.effective_from.isoformat(),
         "effective_to": rs.effective_to.isoformat() if rs.effective_to else None, "status": rs.status,
         "change_summary": rs.change_summary,
         "source_update_id": str(rs.source_update_id) if rs.source_update_id else None, "approved_at": rs.approved_at.isoformat() if rs.approved_at else None}
    if with_rules:
        d["rules"] = [{"key": r.key, "value": r.value, "description": r.description, "classification": r.classification,
                       "citation_title": r.citation_title, "citation_url": r.citation_url,
                       "verification_note": r.verification_note} for r in rs.rules]
    return d


@router.get("")
def list_rule_sets(on: date | None = None, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> list[dict]:
    q = select(RegulatoryRuleSet).options(selectinload(RegulatoryRuleSet.rules)).order_by(
        RegulatoryRuleSet.key, RegulatoryRuleSet.version)
    return [_out(rs) for rs in db.scalars(q).all()]


@router.post("/proposals", status_code=201)
def propose(body: RuleSetProposalIn, request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    if P.rules_propose not in _platform_perms(db, user):
        raise HTTPException(403, "Only regulatory administrators can propose rule changes")
    for r in body.rules:
        missing = {"key", "value", "description", "classification", "citation_title", "citation_url"} - set(r)
        if missing:
            raise HTTPException(422, f"Rule {r.get('key')} is missing {sorted(missing)}")
        if r["classification"] not in CLASSIFICATIONS:
            raise HTTPException(422, f"Unknown classification {r['classification']}")
    if body.source_update_id and not db.get(RegulatoryUpdate, body.source_update_id):
        raise HTTPException(422, "Unknown regulatory update")
    version = (db.scalar(select(func.max(RegulatoryRuleSet.version)).where(RegulatoryRuleSet.key == body.key)) or 0) + 1
    rs = RegulatoryRuleSet(key=body.key, version=version, title=body.title, effective_from=body.effective_from,
                           effective_to=body.effective_to, status="pending_approval", change_summary=body.change_summary,
                           proposed_by=user.id, source_update_id=body.source_update_id)
    rs.rules = [RegulatoryRule(**{k: r.get(k) for k in ("key", "value", "description", "classification",
                                                         "citation_title", "citation_url", "verification_note")})
                for r in body.rules]
    db.add(rs)
    db.flush()
    audit.record(db, action="rules.proposed", entity_type="regulatory_rule_set", entity_id=rs.id, actor_user_id=user.id,
                 after={"key": rs.key, "version": version}, ip=client_ip(request))
    return _out(rs)


@router.post("/{rule_set_id}/approve")
def approve(rule_set_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    """A different regulatory administrator must approve. AI never activates rules."""
    if P.rules_approve not in _platform_perms(db, user):
        raise HTTPException(403, "Only regulatory administrators can approve rule changes")
    rs = db.get(RegulatoryRuleSet, rule_set_id)
    if not rs or rs.status != "pending_approval":
        raise HTTPException(404, "No pending rule set with that id")
    if rs.proposed_by == user.id:
        raise HTTPException(403, "A rule change must be approved by someone other than its proposer")
    rs.status, rs.approved_by, rs.approved_at = "active", user.id, datetime.now(UTC)
    audit.record(db, action="rules.approved", entity_type="regulatory_rule_set", entity_id=rs.id, actor_user_id=user.id,
                 after={"key": rs.key, "version": rs.version}, ip=client_ip(request))
    return _out(rs, with_rules=False)
