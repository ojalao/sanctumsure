"""Phase 6 API: the regulatory assistant, the knowledge base, source monitoring, regulatory updates and
church review flags."""
import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, get_db
from app.api.rules import CLASSIFICATIONS, _platform_perms
from app.db import system_session
from app.models import (KnowledgeChunk, RegulatoryReviewFlag, RegulatoryRuleSet, RegulatorySource, RegulatoryUpdate,
                        SourceVersion, User)
from app.models.regulatory import WORKFLOWS
from app.security.ratelimit import limiter
from app.security.rbac import P
from app.services import assistant, audit, regulatory
from app.services.access import require

router = APIRouter(tags=["regulatory assistant"])


def _iso(v):
    return v.isoformat() if v else None


def _need(db: Session, user: User, perm: P = P.rules_propose) -> None:
    if perm not in _platform_perms(db, user):
        raise HTTPException(403, "Only regulatory administrators can do this")


# ---------- assistant ----------

class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    organisation_id: uuid.UUID | None = None


@router.post("/api/assistant/ask")
def ask(body: AskIn, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    if not limiter.allow(f"assistant:{user.id}", 20):
        raise HTTPException(429, "Too many questions in a short time. Please wait a minute and try again.")
    org_id = None
    if body.organisation_id:
        require(db, user.id, body.organisation_id, P.org_view)
        org_id = body.organisation_id
    return assistant.ask(db, user.id, body.question, org_id)


@router.get("/api/assistant/usage")
def usage(days: int = 30, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    _need(db, user, P.rules_view)
    return assistant.usage_summary(db, datetime.now(UTC) - timedelta(days=max(1, min(days, 366))))


# ---------- sources and knowledge ----------

def _chunk_out(c: KnowledgeChunk) -> dict:
    return {"id": str(c.id), "key": c.key, "version": c.version, "heading": c.heading, "body": c.body,
            "classification": c.classification, "classification_label": assistant.CLASS_LABEL.get(c.classification),
            "anchor_url": c.anchor_url, "verified_on": c.verified_on.isoformat(), "superseded_at": _iso(c.superseded_at),
            "created_at": _iso(c.created_at)}


def _source_out(s: RegulatorySource, chunks: int = 0, pending: int = 0) -> dict:
    return {"id": str(s.id), "key": s.key, "title": s.title, "publisher": s.publisher, "url": s.url,
            "monitor_method": s.monitor_method, "monitor_enabled": s.monitor_enabled, "workflows": s.workflows,
            "workflow_labels": [regulatory.WORKFLOW_LABELS.get(w, w) for w in s.workflows], "rule_keys": s.rule_keys,
            "publisher_updated_at": _iso(s.publisher_updated_at), "last_checked_at": _iso(s.last_checked_at),
            "last_check_status": s.last_check_status, "last_check_error": s.last_check_error,
            "reviewed_at": _iso(s.reviewed_at), "chunks": chunks, "pending_updates": pending}


@router.get("/api/regulatory/sources")
def list_sources(db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> list[dict]:
    counts = dict(db.execute(select(KnowledgeChunk.source_id, func.count()).where(KnowledgeChunk.superseded_at.is_(None))
                             .group_by(KnowledgeChunk.source_id)).all())
    pending = dict(db.execute(select(RegulatoryUpdate.source_id, func.count()).where(RegulatoryUpdate.status == "new")
                              .group_by(RegulatoryUpdate.source_id)).all())
    return [_source_out(s, counts.get(s.id, 0), pending.get(s.id, 0))
            for s in db.scalars(select(RegulatorySource).order_by(RegulatorySource.title)).all()]


@router.get("/api/regulatory/sources/{source_id}")
def get_source(source_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    s = db.get(RegulatorySource, source_id)
    if not s:
        raise HTTPException(404, "Source not found")
    chunks = db.scalars(select(KnowledgeChunk).where(KnowledgeChunk.source_id == s.id)
                        .order_by(KnowledgeChunk.key, KnowledgeChunk.version.desc())).all()
    versions = db.execute(select(SourceVersion.id, SourceVersion.fetched_at, SourceVersion.publisher_updated_at,
                                 SourceVersion.change_note, SourceVersion.content_hash)
                          .where(SourceVersion.source_id == s.id).order_by(SourceVersion.fetched_at.desc()).limit(20)).all()
    out = _source_out(s, sum(1 for c in chunks if not c.superseded_at))
    out["entries"] = [_chunk_out(c) for c in chunks if not c.superseded_at]
    out["history"] = [_chunk_out(c) for c in chunks if c.superseded_at]
    out["versions"] = [{"id": str(v.id), "fetched_at": _iso(v.fetched_at), "publisher_updated_at": _iso(v.publisher_updated_at),
                        "change_note": v.change_note, "hash": v.content_hash[:12]} for v in versions]
    return out


class ChunkIn(BaseModel):
    heading: str = Field(min_length=5, max_length=300)
    body: str = Field(min_length=20, max_length=4000)
    classification: str
    anchor_url: str | None = Field(default=None, max_length=500)
    key: str | None = Field(default=None, max_length=100, pattern=r"^[a-z0-9_]+$")


def _check_chunk(body: ChunkIn, src: RegulatorySource) -> None:
    if body.classification not in CLASSIFICATIONS:
        raise HTTPException(422, f"Unknown classification {body.classification}")
    if body.anchor_url and not body.anchor_url.startswith(src.url.split("#")[0]):
        raise HTTPException(422, "A link must point to a part of the same official source")


@router.post("/api/regulatory/sources/{source_id}/entries", status_code=201)
def add_entry(source_id: uuid.UUID, body: ChunkIn, request: Request, db: Session = Depends(get_db, scope="function"),
              user: User = Depends(current_user)) -> dict:
    _need(db, user)
    src = db.get(RegulatorySource, source_id)
    if not src:
        raise HTTPException(404, "Source not found")
    _check_chunk(body, src)
    if not body.key:
        raise HTTPException(422, "A new entry needs a short key")
    if db.scalars(select(KnowledgeChunk.id).where(KnowledgeChunk.key == body.key)).first():
        raise HTTPException(409, "An entry with that key already exists")
    c = KnowledgeChunk(source_id=src.id, key=body.key, version=1, heading=body.heading, body=body.body,
                       classification=body.classification, anchor_url=body.anchor_url, verified_on=date.today(),
                       created_by=user.id)
    db.add(c)
    db.flush()
    audit.record(db, action="knowledge.added", entity_type="knowledge_chunk", entity_id=c.id, actor_user_id=user.id,
                 after={"key": c.key, "source": src.key}, ip=client_ip(request))
    return _chunk_out(c)


@router.post("/api/regulatory/entries/{chunk_id}/revise", status_code=201)
def revise_entry(chunk_id: uuid.UUID, body: ChunkIn, request: Request, db: Session = Depends(get_db, scope="function"),
                 user: User = Depends(current_user)) -> dict:
    """Corrections never overwrite: the old wording is kept, marked superseded."""
    _need(db, user)
    old = db.get(KnowledgeChunk, chunk_id)
    if not old or old.superseded_at:
        raise HTTPException(404, "No current entry with that id")
    src = db.get(RegulatorySource, old.source_id)
    _check_chunk(body, src)
    now = datetime.now(UTC)
    old.superseded_at = now
    db.flush()
    c = KnowledgeChunk(source_id=old.source_id, key=old.key, version=old.version + 1, heading=body.heading, body=body.body,
                       classification=body.classification, anchor_url=body.anchor_url, verified_on=date.today(),
                       created_by=user.id)
    db.add(c)
    db.flush()
    audit.record(db, action="knowledge.revised", entity_type="knowledge_chunk", entity_id=c.id, actor_user_id=user.id,
                 before={"version": old.version, "body": old.body}, after={"version": c.version, "body": c.body},
                 ip=client_ip(request))
    return _chunk_out(c)


@router.post("/api/regulatory/entries/{chunk_id}/retire")
def retire_entry(chunk_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"),
                 user: User = Depends(current_user)) -> dict:
    _need(db, user)
    c = db.get(KnowledgeChunk, chunk_id)
    if not c or c.superseded_at:
        raise HTTPException(404, "No current entry with that id")
    c.superseded_at = datetime.now(UTC)
    audit.record(db, action="knowledge.retired", entity_type="knowledge_chunk", entity_id=c.id, actor_user_id=user.id,
                 ip=client_ip(request))
    return _chunk_out(c)


@router.post("/api/regulatory/sources/{source_id}/reviewed")
def mark_source_reviewed(source_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"),
                         user: User = Depends(current_user)) -> dict:
    """A person confirms our entries still match the official source."""
    _need(db, user)
    s = db.get(RegulatorySource, source_id)
    if not s:
        raise HTTPException(404, "Source not found")
    if db.scalars(select(RegulatoryUpdate.id).where(RegulatoryUpdate.source_id == s.id, RegulatoryUpdate.status == "new")).first():
        raise HTTPException(409, "Review or dismiss the open updates for this source first")
    s.reviewed_at, s.reviewed_by = datetime.now(UTC), user.id
    audit.record(db, action="regulatory_source.reviewed", entity_type="regulatory_source", entity_id=s.id,
                 actor_user_id=user.id, ip=client_ip(request))
    return _source_out(s)


def _run_checks(db: Session, user: User, request: Request, only: list[uuid.UUID] | None) -> dict:
    _need(db, user)
    # Working out which churches are affected reads every church, so the check runs as a trusted system job
    # once we know the caller is a regulatory administrator. It only writes sources, versions and updates.
    with system_session() as sdb:
        counts = regulatory.run_monitor(sdb, only=only)
    audit.record(db, action="regulatory_sources.checked", entity_type="regulatory_source",
                 entity_id=only[0] if only else None, actor_user_id=user.id, after=counts, ip=client_ip(request))
    return counts


@router.post("/api/regulatory/sources/{source_id}/check")
def check_now(source_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"),
              user: User = Depends(current_user)) -> dict:
    s = db.get(RegulatorySource, source_id)
    if not s:
        raise HTTPException(404, "Source not found")
    if s.monitor_method != "govuk_content":
        raise HTTPException(422, "This source is checked by hand")
    return _run_checks(db, user, request, [s.id])


@router.post("/api/regulatory/check-all")
def check_all(request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    return _run_checks(db, user, request, None)


# ---------- updates ----------

def _update_out(db: Session, u: RegulatoryUpdate, s: RegulatorySource) -> dict:
    proposals = db.scalars(select(RegulatoryRuleSet).where(RegulatoryRuleSet.source_update_id == u.id)).all()
    return {"id": str(u.id), "source": {"id": str(s.id), "title": s.title, "url": s.url, "key": s.key},
            "detected_by": u.detected_by, "publication_date": _iso(u.publication_date), "effective_date": _iso(u.effective_date),
            "publisher_note": u.publisher_note, "diff_excerpt": u.diff_excerpt, "explanation": u.explanation,
            "affected_workflows": u.affected_workflows,
            "workflow_labels": [regulatory.WORKFLOW_LABELS.get(w, w) for w in u.affected_workflows],
            "affected_rule_keys": u.affected_rule_keys, "affected_church_count": u.affected_church_count,
            "status": u.status, "reviewed_at": _iso(u.reviewed_at), "churches_notified_at": _iso(u.churches_notified_at),
            "created_at": _iso(u.created_at),
            "rule_proposals": [{"id": str(p.id), "key": p.key, "version": p.version, "status": p.status} for p in proposals]}


@router.get("/api/regulatory/updates")
def list_updates(status: str | None = None, db: Session = Depends(get_db, scope="function"),
                 user: User = Depends(current_user)) -> list[dict]:
    _need(db, user, P.rules_view)
    q = (select(RegulatoryUpdate, RegulatorySource).join(RegulatorySource, RegulatorySource.id == RegulatoryUpdate.source_id)
         .order_by(RegulatoryUpdate.created_at.desc()))
    if status:
        q = q.where(RegulatoryUpdate.status == status)
    return [_update_out(db, u, s) for u, s in db.execute(q.limit(200)).all()]


class UpdateIn(BaseModel):
    source_id: uuid.UUID
    publication_date: date | None = None
    effective_date: date | None = None
    explanation: str = Field(min_length=20, max_length=4000)
    affected_workflows: list[str] | None = None


def _check_workflows(w: list[str] | None) -> None:
    bad = set(w or []) - WORKFLOWS
    if bad:
        raise HTTPException(422, f"Unknown workflows {sorted(bad)}")


@router.post("/api/regulatory/updates", status_code=201)
def record_update(body: UpdateIn, request: Request, db: Session = Depends(get_db, scope="function"),
                  user: User = Depends(current_user)) -> dict:
    """For changes a person found (for example in legislation, which is checked by hand)."""
    _need(db, user)
    s = db.get(RegulatorySource, body.source_id)
    if not s:
        raise HTTPException(404, "Source not found")
    _check_workflows(body.affected_workflows)
    u = RegulatoryUpdate(source_id=s.id, detected_by="person", publication_date=body.publication_date,
                         effective_date=body.effective_date, explanation=body.explanation,
                         affected_workflows=body.affected_workflows if body.affected_workflows is not None else list(s.workflows),
                         affected_rule_keys=list(s.rule_keys), status="new")
    db.add(u)
    db.flush()
    audit.record(db, action="regulatory_update.recorded", entity_type="regulatory_update", entity_id=u.id,
                 actor_user_id=user.id, ip=client_ip(request))
    return _update_out(db, u, s)


class UpdatePatch(BaseModel):
    explanation: str | None = Field(default=None, max_length=4000)
    effective_date: date | None = None
    affected_workflows: list[str] | None = None
    status: str | None = None  # reviewed | dismissed


@router.patch("/api/regulatory/updates/{update_id}")
def review_update(update_id: uuid.UUID, body: UpdatePatch, request: Request, db: Session = Depends(get_db, scope="function"),
                  user: User = Depends(current_user)) -> dict:
    _need(db, user)
    u = db.get(RegulatoryUpdate, update_id)
    if not u:
        raise HTTPException(404, "Update not found")
    if u.churches_notified_at:
        raise HTTPException(409, "Churches have already been told about this update, so it can no longer be changed")
    before = {"status": u.status, "explanation": u.explanation}
    data = body.model_dump(exclude_unset=True)
    if "affected_workflows" in data:
        _check_workflows(body.affected_workflows)
        u.affected_workflows = body.affected_workflows or []
    if "explanation" in data:
        u.explanation = (body.explanation or "").strip() or None
    if "effective_date" in data:
        u.effective_date = body.effective_date
    if body.status:
        if body.status not in {"reviewed", "dismissed", "new"}:
            raise HTTPException(422, "Status must be reviewed, dismissed or new")
        if body.status in {"reviewed", "dismissed"} and len(u.explanation or "") < 20:
            raise HTTPException(422, "Explain the change (or why it doesn't matter) in at least 20 characters first")
        u.status = body.status
        u.reviewed_by, u.reviewed_at = (user.id, datetime.now(UTC)) if body.status != "new" else (None, None)
    audit.record(db, action="regulatory_update.reviewed", entity_type="regulatory_update", entity_id=u.id,
                 actor_user_id=user.id, before=before, after={"status": u.status, "explanation": u.explanation},
                 ip=client_ip(request))
    return _update_out(db, u, db.get(RegulatorySource, u.source_id))


@router.post("/api/regulatory/updates/{update_id}/notify-churches")
def notify(update_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"),
           user: User = Depends(current_user)) -> dict:
    _need(db, user)
    u = db.get(RegulatoryUpdate, update_id)
    if not u:
        raise HTTPException(404, "Update not found")
    if u.status != "reviewed":
        raise HTTPException(409, "Only a reviewed update, with an explanation, can be sent to churches")
    if u.churches_notified_at:
        raise HTTPException(409, "Churches have already been told about this update")
    if not u.affected_workflows:
        raise HTTPException(422, "Choose which areas the change affects first")
    with system_session() as sdb:
        su = sdb.get(RegulatoryUpdate, u.id)
        n = regulatory.notify_churches(sdb, su, sdb.get(RegulatorySource, su.source_id), user.id, datetime.now(UTC))
        count = su.affected_church_count
    db.refresh(u)
    audit.record(db, action="regulatory_update.churches_notified", entity_type="regulatory_update", entity_id=u.id,
                 actor_user_id=user.id, after={"flagged": n, "affected": count}, ip=client_ip(request))
    return {"flagged": n, "affected": count, "update": _update_out(db, u, db.get(RegulatorySource, u.source_id))}


# ---------- church review flags ----------

@router.get("/api/churches/{church_id}/regulatory-flags")
def church_flags(church_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> list[dict]:
    require(db, user.id, church_id, P.org_view)
    return regulatory.flags_for(db, church_id)


class FlagReviewIn(BaseModel):
    note: str = Field(min_length=5, max_length=2000)


@router.post("/api/churches/{church_id}/regulatory-flags/{flag_id}/reviewed")
def review_flag(church_id: uuid.UUID, flag_id: uuid.UUID, body: FlagReviewIn, request: Request,
                db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    require(db, user.id, church_id, P.compliance_manage)
    f = db.get(RegulatoryReviewFlag, flag_id)
    if not f or f.organisation_id != church_id:
        raise HTTPException(404, "Flag not found")
    if f.status == "reviewed":
        raise HTTPException(409, "Already reviewed")
    f.status, f.review_note, f.reviewed_by, f.reviewed_at = "reviewed", body.note, user.id, datetime.now(UTC)
    audit.record(db, action="regulatory_flag.reviewed", entity_type="regulatory_review_flag", entity_id=f.id,
                 organisation_id=church_id, actor_user_id=user.id, ip=client_ip(request))
    return next(x for x in regulatory.flags_for(db, church_id) if x["id"] == str(f.id))
