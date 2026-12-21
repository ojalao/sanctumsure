"""Which key documents a church holds, shared by the documents API and the dashboard."""
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DocumentExtraction, DocumentRecord

# What a registration application will need (Phase 3 reuses this for completeness checks)
KEY_DOCUMENTS = [("constitution", "Governing document (constitution or trust deed)", ["constitution", "trust_deed"]),
                 ("annual_accounts", "Latest annual accounts", ["annual_accounts", "income_expenditure"]),
                 ("safeguarding_policy", "Safeguarding policy", ["safeguarding_policy"]),
                 ("trustee_minutes", "Trustee meeting minutes", ["trustee_minutes", "trustee_appointment"])]


def live_documents(db: Session, org_id: uuid.UUID) -> list[tuple[DocumentRecord, str | None]]:
    """Unarchived documents with their confirmed type, or the type suggested by extraction."""
    docs = db.execute(select(DocumentRecord).where(DocumentRecord.organisation_id == org_id,
                                                   DocumentRecord.archived_at.is_(None))).scalars().all()
    suggested = {}
    vids = [d.current_version_id for d in docs if d.current_version_id and not d.document_type]
    if vids:
        for e in db.execute(select(DocumentExtraction).where(DocumentExtraction.version_id.in_(vids))
                            .order_by(DocumentExtraction.created_at)).scalars():
            suggested[e.version_id] = e.detected_type
    return [(d, d.document_type or suggested.get(d.current_version_id)) for d in docs]


def key_document_status(db: Session, org_id: uuid.UUID) -> list[dict]:
    return key_document_status_from(live_documents(db, org_id))


def live_documents_bulk(db: Session, org_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[tuple[DocumentRecord, str | None]]]:
    """live_documents for many churches in two queries (denomination dashboards)."""
    out: dict = {i: [] for i in org_ids}
    if not org_ids:
        return out
    docs = db.execute(select(DocumentRecord).where(DocumentRecord.organisation_id.in_(org_ids),
                                                   DocumentRecord.archived_at.is_(None))).scalars().all()
    suggested = {}
    vids = [d.current_version_id for d in docs if d.current_version_id and not d.document_type]
    if vids:
        for e in db.execute(select(DocumentExtraction).where(DocumentExtraction.version_id.in_(vids))
                            .order_by(DocumentExtraction.created_at)).scalars():
            suggested[e.version_id] = e.detected_type
    for d in docs:
        out[d.organisation_id].append((d, d.document_type or suggested.get(d.current_version_id)))
    return out


def key_document_status_from(docs: list[tuple[DocumentRecord, str | None]]) -> list[dict]:
    out = []
    for key, label, types in KEY_DOCUMENTS:
        held = [d for d, t in docs if t in types]
        status = "verified" if any(d.review_status == "verified" for d in held) else ("in_review" if held else "missing")
        out.append({"key": key, "label": label, "status": status, "count": len(held)})
    return out
