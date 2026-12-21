"""Regulatory sources: seeding the knowledge base, monitoring official pages for changes, working out
which churches a change affects, and telling them.

Monitoring only *detects* that a page has changed. A regulatory administrator then reads the change,
writes the explanation, decides whether a rule needs a new version (which a second administrator must
approve) and whether churches should be asked to check their records. Nothing here changes a rule.
"""
import difflib
import hashlib
import html
import logging
import re
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

import httpx
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import (ChurchProfile, ComplianceYear, KnowledgeChunk, Membership, Notification, Organisation, OrgType,
                        RegulatoryReviewFlag, RegulatorySource, RegulatoryUpdate, SourceVersion)
from app.seed.knowledge import SOURCES, V

log = logging.getLogger(__name__)

GOVUK = "https://www.gov.uk/"
CONTENT_API = "https://www.gov.uk/api/content/"
WORKFLOW_LABELS = {
    "eligibility": "Registration eligibility", "registration": "Registration application", "trustees": "Trustees",
    "annual_compliance": "Annual compliance", "accounts": "Accounts", "governance": "Governance",
    "safeguarding": "Safeguarding", "serious_incidents": "Serious incidents", "data_protection": "Data protection",
}
_BEFORE_REGISTRATION = {"eligibility", "registration", "trustees"}
_AFTER_REGISTRATION = {"annual_compliance", "accounts", "serious_incidents"}
CHURCH_NOTIFY_ROLES = ("church_admin", "compliance_officer", "church_secretary")


# ---------- seeding ----------

def seed_knowledge(db: Session) -> int:
    """Insert sources and knowledge entries that are not there yet. Existing entries are left alone."""
    n = 0
    reviewed = datetime.combine(V, datetime.min.time(), UTC)
    for spec in SOURCES:
        src = db.scalars(select(RegulatorySource).where(RegulatorySource.key == spec["key"])).first()
        if not src:
            src = RegulatorySource(key=spec["key"], title=spec["title"], publisher=spec["publisher"], url=spec["url"],
                                   monitor_method=spec["monitor_method"], monitor_enabled=True,
                                   workflows=spec["workflows"], rule_keys=spec["rule_keys"], reviewed_at=reviewed)
            db.add(src)
            db.flush()
        for key, heading, cls, body in spec["chunks"]:
            if not db.scalars(select(KnowledgeChunk.id).where(KnowledgeChunk.key == key)).first():
                db.add(KnowledgeChunk(source_id=src.id, key=key, version=1, heading=heading, body=body,
                                      classification=cls, verified_on=V))
                n += 1
    return n


# ---------- fetching ----------

def content_api_url(url: str) -> str | None:
    if not url.startswith(GOVUK):
        return None
    return CONTENT_API + url[len(GOVUK):].split("#")[0].split("?")[0]


def html_to_text(s: str) -> str:
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|li|h[1-6]|tr|div)>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    lines = [re.sub(r"[ \t\u00a0]+", " ", ln).strip() for ln in s.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def parse_content_item(item: dict) -> dict:
    """Turn a GOV.UK Content API item into the text we compare, the publisher's date and latest change note."""
    details = item.get("details") or {}
    parts = [details.get("body") or ""]
    for p in details.get("parts") or []:
        parts.append(f"<h2>{p.get('title', '')}</h2>{p.get('body', '')}")
    for d in details.get("documents") or []:
        parts.append(d if isinstance(d, str) else "")
    body = html_to_text("\n".join(parts))
    text_ = f"{item.get('title', '')}\n{item.get('description') or ''}\n{body}".strip()
    history = details.get("change_history") or []
    latest = max(history, key=lambda h: h.get("public_timestamp", ""), default=None)
    updated = item.get("public_updated_at")
    return {"text": text_, "publisher_updated_at": datetime.fromisoformat(updated) if updated else None,
            "change_note": latest.get("note") if latest else None,
            "change_at": datetime.fromisoformat(latest["public_timestamp"].replace("Z", "+00:00")) if latest else None}


def fetch_govuk(url: str) -> dict:
    api = content_api_url(url)
    if not api:
        raise ValueError("Not a GOV.UK page")
    r = httpx.get(api, timeout=20, headers={"Accept": "application/json", "User-Agent": "SanctumSure-regulatory-monitor"})
    r.raise_for_status()
    return parse_content_item(r.json())


def _hash(t: str) -> str:
    return hashlib.sha256(re.sub(r"\s+", " ", t).strip().encode()).hexdigest()


def _diff(old: str, new: str, limit: int = 4000) -> str:
    lines = list(difflib.unified_diff(old.splitlines(), new.splitlines(), "before", "after", n=1, lineterm=""))[2:]
    out = "\n".join(ln for ln in lines if not ln.startswith("@@"))
    return out[:limit] + ("\n…" if len(out) > limit else "")


# ---------- affected churches ----------

def affected_church_ids(db: Session, workflows: list[str]) -> list[uuid.UUID]:
    """Churches whose records a change to these workflows could affect. Needs a system session."""
    wf = set(workflows)
    if not wf:
        return []
    q = (select(Organisation.id).join(ChurchProfile, ChurchProfile.organisation_id == Organisation.id)
         .where(Organisation.type == OrgType.church))
    everyone = bool(wf - _BEFORE_REGISTRATION - _AFTER_REGISTRATION)
    if not everyone:
        conds = []
        registered = or_(ChurchProfile.registration_status == "registered", ChurchProfile.already_registered.is_(True))
        if wf & _BEFORE_REGISTRATION:
            conds.append(~registered)
        if wf & _AFTER_REGISTRATION:
            has_year = select(ComplianceYear.id).where(ComplianceYear.organisation_id == Organisation.id).exists()
            conds.append(or_(registered, has_year))
        q = q.where(or_(*conds))
    return list(db.scalars(q).all())


def _regulatory_admin_ids(db: Session) -> list[uuid.UUID]:
    root = db.scalars(select(Organisation.id).where(Organisation.type == OrgType.platform)).first()
    return list(db.scalars(select(Membership.user_id).where(
        Membership.organisation_id == root, Membership.status == "active",
        Membership.role.in_(["regulatory_admin", "platform_super_admin"]))).unique())


# ---------- monitoring ----------

def check_source(db: Session, src: RegulatorySource, fetch: Callable[[str], dict], now: datetime) -> str:
    """Compare the live page with our last snapshot. Returns baseline | unchanged | changed | error."""
    src.last_checked_at = now
    try:
        got = fetch(src.url)
    except Exception as e:  # network, HTTP or parse failure: record it, never guess
        src.last_check_status, src.last_check_error = "error", f"{type(e).__name__}: {e}"[:500]
        return "error"
    src.last_check_error = None
    h = _hash(got["text"])
    prev = db.scalars(select(SourceVersion).where(SourceVersion.source_id == src.id)
                      .order_by(SourceVersion.fetched_at.desc())).first()
    if prev and prev.content_hash == h:
        src.last_check_status = "unchanged"
        return "unchanged"
    note = got.get("change_note")
    if prev and got.get("change_at") and prev.publisher_updated_at and got["change_at"] <= prev.publisher_updated_at:
        note = None  # the latest change note is older than our snapshot, so it doesn't describe this change
    ver = SourceVersion(source_id=src.id, content_hash=h, publisher_updated_at=got.get("publisher_updated_at"),
                        change_note=got.get("change_note"), text=got["text"])
    db.add(ver)
    db.flush()
    src.publisher_updated_at = got.get("publisher_updated_at")
    if not prev:
        src.last_check_status = "baseline"
        return "baseline"
    src.last_check_status = "changed"
    upd = RegulatoryUpdate(source_id=src.id, detected_by="monitor", previous_version_id=prev.id, new_version_id=ver.id,
                           publication_date=got["publisher_updated_at"].date() if got.get("publisher_updated_at") else None,
                           publisher_note=note, diff_excerpt=_diff(prev.text, got["text"]),
                           affected_workflows=list(src.workflows), affected_rule_keys=list(src.rule_keys),
                           affected_church_count=len(affected_church_ids(db, src.workflows)), status="new")
    db.add(upd)
    for uid in _regulatory_admin_ids(db):
        db.add(Notification(user_id=uid, kind="regulatory_update", title=f"Official guidance changed: {src.title}"[:200],
                            body="A monitored source has changed. Review it before churches are told or any rule is "
                                 "changed.", link="/app/regulatory"))
    return "changed"


def run_monitor(db: Session, fetch: Callable[[str], dict] | None = None, now: datetime | None = None,
                only: list[uuid.UUID] | None = None) -> dict[str, int]:
    """Check every monitored GOV.UK source. Run in a system session (scheduler) or by a regulatory admin."""
    now = now or datetime.now(UTC)
    fetch = fetch or fetch_govuk
    q = select(RegulatorySource).where(RegulatorySource.monitor_enabled.is_(True),
                                       RegulatorySource.monitor_method == "govuk_content")
    if only:
        q = q.where(RegulatorySource.id.in_(only))
    counts: dict[str, int] = {}
    for src in db.scalars(q.order_by(RegulatorySource.key)).all():
        with db.begin_nested():
            r = check_source(db, src, fetch, now)
        counts[r] = counts.get(r, 0) + 1
    return counts


# ---------- telling churches ----------

def notify_churches(db: Session, upd: RegulatoryUpdate, src: RegulatorySource, actor: uuid.UUID, now: datetime) -> int:
    """Flag every affected church and notify its administrators. Must run in a system session after the
    caller has checked the actor is a regulatory administrator. Safe to repeat: one flag per church."""
    org_ids = affected_church_ids(db, upd.affected_workflows)
    existing = set(db.scalars(select(RegulatoryReviewFlag.organisation_id).where(
        RegulatoryReviewFlag.update_id == upd.id)).all())
    labels = ", ".join(WORKFLOW_LABELS.get(w, w) for w in upd.affected_workflows)
    new = 0
    for oid in org_ids:
        if oid in existing:
            continue
        db.add(RegulatoryReviewFlag(organisation_id=oid, update_id=upd.id, workflows=list(upd.affected_workflows),
                                    status="open"))
        recipients = db.scalars(select(Membership.user_id).where(
            Membership.organisation_id == oid, Membership.status == "active",
            Membership.role.in_(CHURCH_NOTIFY_ROLES))).unique()
        for uid in recipients:
            db.add(Notification(user_id=uid, organisation_id=oid, kind="regulatory_update",
                                title=f"Guidance update to check: {src.title}"[:200],
                                body=f"{upd.explanation or ''} Areas that may need checking: {labels}.".strip(),
                                link=f"/app/churches/{oid}/regulatory"))
        new += 1
    upd.affected_church_count = len(org_ids)
    upd.churches_notified_at, upd.notified_by = now, actor
    return new


def flags_for(db: Session, org_id: uuid.UUID) -> list[dict]:
    rows = db.execute(select(RegulatoryReviewFlag, RegulatoryUpdate, RegulatorySource)
                      .join(RegulatoryUpdate, RegulatoryUpdate.id == RegulatoryReviewFlag.update_id)
                      .join(RegulatorySource, RegulatorySource.id == RegulatoryUpdate.source_id)
                      .where(RegulatoryReviewFlag.organisation_id == org_id)
                      .order_by(RegulatoryReviewFlag.created_at.desc())).all()
    return [{"id": str(f.id), "status": f.status, "workflows": f.workflows,
             "workflow_labels": [WORKFLOW_LABELS.get(w, w) for w in f.workflows],
             "source_title": s.title, "source_url": s.url, "explanation": u.explanation,
             "publication_date": u.publication_date.isoformat() if u.publication_date else None,
             "effective_date": u.effective_date.isoformat() if u.effective_date else None,
             "review_note": f.review_note, "reviewed_at": f.reviewed_at.isoformat() if f.reviewed_at else None,
             "created_at": f.created_at.isoformat()} for f, u, s in rows]


