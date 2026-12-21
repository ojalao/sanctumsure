"""Document repository, AI extraction review and signed file access."""
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, get_db
from app.config import get_settings
from app.db import user_session
from app.documents.classify import TYPE_LABELS
from app.documents.pipeline import ApplyError, apply_field, ingest, maybe_process_inline
from app.documents.storage import sign_download, storage, verify_download
from app.models import (CATEGORIES, CONFIDENTIALITY, AIProcessingLog, ChurchProfile, DocumentExtraction, DocumentRecord,
                        DocumentVersion, ExtractedField, Organisation, OrgType, User, UserStatus)
from app.security.rbac import P, permissions_for
from app.services import audit, billing
from app.services.access import get_org_or_404, require, roles_for
from app.services.documents import key_document_status, live_documents

router = APIRouter(tags=["documents"])

CONF_PERM = {"internal": P.docs_view, "confidential": P.docs_view_confidential, "restricted": P.docs_view_restricted}
INLINE_TYPES = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "txt": "text/plain"}



def _perms(db: Session, user: User, org: Organisation) -> set[P]:
    return permissions_for(roles_for(db, user.id, org))


def _church_org(db: Session, user: User, org_id: uuid.UUID, perm: P) -> tuple[Organisation, set[P]]:
    org, roles = require(db, user.id, org_id, perm)
    if org.type != OrgType.church:
        raise HTTPException(404, "Church not found")
    return org, permissions_for(roles)


def _doc(db: Session, user: User, doc_id: uuid.UUID, perm: P = P.docs_view) -> tuple[DocumentRecord, set[P]]:
    doc = db.get(DocumentRecord, doc_id)
    if doc is None:
        raise HTTPException(404, "Document not found")
    perms = _perms(db, user, get_org_or_404(db, doc.organisation_id))
    if perm not in perms or CONF_PERM[doc.confidentiality] not in perms:
        raise HTTPException(404, "Document not found")  # do not reveal restricted documents exist
    return doc, perms


def _version_out(v: DocumentVersion) -> dict:
    return {"id": str(v.id), "version_no": v.version_no, "original_filename": v.original_filename, "extension": v.extension,
            "size_bytes": v.size_bytes, "sha256": v.sha256, "source_archive": v.source_archive,
            "scan_status": v.scan_status, "scan_engine": v.scan_engine, "scan_detail": v.scan_detail,
            "processing_status": v.processing_status, "processing_error": v.processing_error,
            "is_scanned_image": v.is_scanned_image, "ocr_confidence": v.ocr_confidence, "page_count": v.page_count,
            "previewable": v.extension in INLINE_TYPES, "created_at": v.created_at.isoformat()}


def _doc_out(d: DocumentRecord, v: DocumentVersion | None, extraction: DocumentExtraction | None = None,
             pending: int | None = None) -> dict:
    return {"id": str(d.id), "organisation_id": str(d.organisation_id), "name": d.name, "category": d.category,
            "category_label": CATEGORIES.get(d.category, d.category), "document_type": d.document_type,
            "document_type_label": TYPE_LABELS.get(d.document_type or "", None),
            "suggested_type": extraction.detected_type if extraction else None,
            "suggested_type_label": TYPE_LABELS.get(extraction.detected_type) if extraction else None,
            "financial_year": d.financial_year, "expiry_date": d.expiry_date.isoformat() if d.expiry_date else None,
            "review_status": d.review_status, "approval_status": d.approval_status, "confidentiality": d.confidentiality,
            "archived": d.archived_at is not None, "created_at": d.created_at.isoformat(),
            "current_version": _version_out(v) if v else None, "fields_awaiting_review": pending}


def _latest_extraction(db: Session, version_id: uuid.UUID) -> DocumentExtraction | None:
    return db.execute(select(DocumentExtraction).where(DocumentExtraction.version_id == version_id)
                      .order_by(DocumentExtraction.created_at.desc())).scalars().first()


# ---------------------------------------------------------------- repository

@router.get("/api/churches/{org_id}/documents")
def list_documents(org_id: uuid.UUID, category: str | None = None, q: str | None = None,
                   review_status: str | None = None, archived: bool = False, db: Session = Depends(get_db, scope="function"),
                   user: User = Depends(current_user)) -> dict:
    org, perms = _church_org(db, user, org_id, P.docs_view)
    allowed = [c for c, p in CONF_PERM.items() if p in perms]
    stmt = select(DocumentRecord).where(DocumentRecord.organisation_id == org.id,
                                        DocumentRecord.confidentiality.in_(allowed))
    stmt = stmt.where(DocumentRecord.archived_at.is_not(None) if archived else DocumentRecord.archived_at.is_(None))
    if category:
        stmt = stmt.where(DocumentRecord.category == category)
    if review_status:
        stmt = stmt.where(DocumentRecord.review_status == review_status)
    if q:
        like = f"%{q.strip()[:100]}%"
        stmt = stmt.where(or_(DocumentRecord.name.ilike(like), DocumentRecord.document_type.ilike(like),
                              DocumentRecord.financial_year.ilike(like)))
    docs = db.execute(stmt.order_by(DocumentRecord.created_at.desc()).limit(500)).scalars().all()
    versions = {v.id: v for v in db.execute(select(DocumentVersion).where(
        DocumentVersion.id.in_([d.current_version_id for d in docs if d.current_version_id]))).scalars()}
    extractions = {}
    pending = {}
    if versions:
        for e in db.execute(select(DocumentExtraction).where(DocumentExtraction.version_id.in_(list(versions)))
                            .order_by(DocumentExtraction.created_at)).scalars():
            extractions[e.version_id] = e
        for eid, n in db.execute(select(ExtractedField.extraction_id, func.count()).where(
                ExtractedField.extraction_id.in_([e.id for e in extractions.values()]),
                ExtractedField.status == "pending").group_by(ExtractedField.extraction_id)).all():
            pending[eid] = n
    items = []
    for d in docs:
        v = versions.get(d.current_version_id)
        e = extractions.get(d.current_version_id)
        items.append(_doc_out(d, v, e, pending.get(e.id, 0) if e else None))
    return {"items": items, "categories": CATEGORIES, "types": TYPE_LABELS, "confidentiality": CONFIDENTIALITY,
            "can_upload": P.docs_upload in perms, "can_review": P.docs_review in perms}


@router.get("/api/churches/{org_id}/documents/summary")
def documents_summary(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    """Which key documents are held and verified, and what is expiring. Counts only, no content."""
    org, _ = _church_org(db, user, org_id, P.org_view)
    docs = [d for d, _ in live_documents(db, org.id)]
    key = key_document_status(db, org.id)
    soon = date.today() + timedelta(days=60)
    expiring = [{"id": str(d.id), "name": d.name, "expiry_date": d.expiry_date.isoformat()} for d in docs
                if d.expiry_date and d.expiry_date <= soon]
    return {"total": len(docs), "awaiting_review": sum(d.review_status in ("pending", "in_review") for d in docs),
            "verified": sum(d.review_status == "verified" for d in docs), "key_documents": key, "expiring": expiring}


MAX_FILES_PER_REQUEST = 20


async def _read(upload: UploadFile) -> bytes:
    limit = get_settings().max_upload_mb * 1024 * 1024 * (4 if (upload.filename or "").lower().endswith(".zip") else 1)
    data = await upload.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"{upload.filename}: file is too large")
    return data


@router.post("/api/churches/{org_id}/documents")
async def upload_documents(org_id: uuid.UUID, request: Request, files: list[UploadFile] = File(...),
                           category: str | None = Form(None), financial_year: str | None = Form(None),
                           confidentiality: str = Form("confidential"), db: Session = Depends(get_db, scope="function"),
                           user: User = Depends(current_user)) -> dict:
    org, perms = _church_org(db, user, org_id, P.docs_upload)
    if len(files) > MAX_FILES_PER_REQUEST:
        raise HTTPException(400, f"Upload at most {MAX_FILES_PER_REQUEST} files at a time (or use a ZIP)")
    if category and category not in CATEGORIES:
        raise HTTPException(422, "Unknown category")
    if confidentiality not in CONFIDENTIALITY or CONF_PERM[confidentiality] not in perms:
        raise HTTPException(422, "You cannot file documents at that confidentiality level")
    outcomes, datas = [], []
    for f in files:
        datas.append((f, await _read(f)))
    billing.require_capacity(org.id, "storage_mb", sum(len(d) for _, d in datas) / 1048576)
    for f, data in datas:
        outcomes += ingest(db, org_id=org.id, user_id=user.id, filename=f.filename or "file", data=data,
                           category=category, financial_year=(financial_year or None) and financial_year[:20],
                           confidentiality=confidentiality, ip=client_ip(request))
    db.flush()
    maybe_process_inline(db, [o.version_id for o in outcomes if o.ok])
    return {"results": [{"filename": o.filename, "ok": o.ok, "message": o.message,
                         "document_id": str(o.document_id) if o.document_id else None,
                         "duplicate_of": str(o.duplicate_of) if o.duplicate_of else None} for o in outcomes]}


@router.get("/api/documents/{doc_id}")
def get_document(doc_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    doc, perms = _doc(db, user, doc_id)
    versions = db.execute(select(DocumentVersion).where(DocumentVersion.document_id == doc.id)
                          .order_by(DocumentVersion.version_no.desc())).scalars().all()
    current = next((v for v in versions if v.id == doc.current_version_id), None)
    extraction = _latest_extraction(db, current.id) if current else None
    can_review = P.docs_review in perms
    fields = []
    if extraction:
        for f in extraction.fields:
            hide = f.sensitive and not can_review
            fields.append({"id": str(f.id), "key": f.field_key, "label": f.label,
                           "value": None if hide else f.value, "hidden": hide, "confidence": f.confidence,
                           "source_page": f.source_page, "source_excerpt": None if hide else f.source_excerpt,
                           "excerpt_verified": f.excerpt_verified, "sensitive": f.sensitive, "discrepancy": f.discrepancy,
                           "status": f.status, "corrected_value": None if hide else f.corrected_value,
                           "review_note": f.review_note, "reviewed_at": f.reviewed_at.isoformat() if f.reviewed_at else None,
                           "applied_to": f.applied_to, "applied_at": f.applied_at.isoformat() if f.applied_at else None})
    out = _doc_out(doc, current, extraction)
    out |= {"versions": [_version_out(v) for v in versions], "can_review": can_review,
            "can_upload": P.docs_upload in perms,
            "extraction": None if not extraction else {
                "id": str(extraction.id), "detected_type": extraction.detected_type,
                "detected_type_label": TYPE_LABELS.get(extraction.detected_type, extraction.detected_type),
                "detected_category": extraction.detected_category,
                "classification_confidence": extraction.classification_confidence,
                "classification_reason": extraction.classification_reason, "provider": extraction.provider,
                "model": extraction.model, "status": extraction.status, "issues": extraction.issues or [],
                "fields": fields}}
    return out


class DocumentPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=300)
    category: str | None = None
    document_type: str | None = None
    financial_year: str | None = Field(None, max_length=20)
    expiry_date: date | None = None
    confidentiality: str | None = None


@router.patch("/api/documents/{doc_id}")
def update_document(doc_id: uuid.UUID, body: DocumentPatch, request: Request, db: Session = Depends(get_db, scope="function"),
                    user: User = Depends(current_user)) -> dict:
    doc, perms = _doc(db, user, doc_id, P.docs_upload)
    data = body.model_dump(exclude_unset=True)
    if "category" in data and data["category"] not in CATEGORIES:
        raise HTTPException(422, "Unknown category")
    if data.get("document_type") and data["document_type"] not in TYPE_LABELS:
        raise HTTPException(422, "Unknown document type")
    if "confidentiality" in data and (data["confidentiality"] not in CONFIDENTIALITY or CONF_PERM[data["confidentiality"]] not in perms):
        raise HTTPException(422, "You cannot set that confidentiality level")
    before = {k: (getattr(doc, k).isoformat() if isinstance(getattr(doc, k), date) else getattr(doc, k)) for k in data}
    for k, v in data.items():
        setattr(doc, k, v)
    audit.record(db, action="document.updated", entity_type="document", entity_id=doc.id, organisation_id=doc.organisation_id,
                 actor_user_id=user.id, before=before,
                 after={k: (v.isoformat() if isinstance(v, date) else v) for k, v in data.items()}, ip=client_ip(request))
    return {"ok": True}


@router.post("/api/documents/{doc_id}/versions")
async def replace_document(doc_id: uuid.UUID, request: Request, file: UploadFile = File(...), db: Session = Depends(get_db, scope="function"),
                           user: User = Depends(current_user)) -> dict:
    doc, _ = _doc(db, user, doc_id, P.docs_upload)
    data = await _read(file)
    [o] = ingest(db, org_id=doc.organisation_id, user_id=user.id, filename=file.filename or "file", data=data,
                 replace_document=doc, ip=client_ip(request))[:1]
    if not o.ok:
        raise HTTPException(422, o.message)
    db.flush()
    maybe_process_inline(db, [o.version_id])
    return {"ok": True, "message": o.message, "version_id": str(o.version_id)}


@router.post("/api/documents/{doc_id}/archive")
def archive_document(doc_id: uuid.UUID, request: Request, restore: bool = False, db: Session = Depends(get_db, scope="function"),
                     user: User = Depends(current_user)) -> dict:
    doc, _ = _doc(db, user, doc_id, P.docs_upload)
    doc.archived_at = None if restore else datetime.now(UTC)
    audit.record(db, action="document.restored" if restore else "document.archived", entity_type="document",
                 entity_id=doc.id, organisation_id=doc.organisation_id, actor_user_id=user.id, ip=client_ip(request))
    return {"ok": True}


@router.post("/api/documents/{doc_id}/reprocess")
def reprocess_document(doc_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"),
                       user: User = Depends(current_user)) -> dict:
    """Read the current version again (e.g. after setting the type or turning on AI). Earlier reviews are kept."""
    doc, _ = _doc(db, user, doc_id, P.docs_review)
    if not doc.current_version_id:
        raise HTTPException(409, "No file to read")
    v = db.get(DocumentVersion, doc.current_version_id)
    v.processing_status = "queued"
    audit.record(db, action="document.reprocess", entity_type="document", entity_id=doc.id,
                 organisation_id=doc.organisation_id, actor_user_id=user.id, ip=client_ip(request))
    db.flush()
    maybe_process_inline(db, [v.id])
    return {"ok": True, "processing_status": v.processing_status}


@router.post("/api/documents/{doc_id}/mark-verified")
def mark_verified(doc_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    doc, _ = _doc(db, user, doc_id, P.docs_review)
    ex = _latest_extraction(db, doc.current_version_id) if doc.current_version_id else None
    if ex and any(f.status == "pending" for f in ex.fields):
        raise HTTPException(409, "Confirm, correct or reject every extracted value first")
    if not doc.document_type:
        if not ex:
            raise HTTPException(409, "Set the document type first")
        doc.document_type = ex.detected_type
    doc.review_status = "verified"
    if ex:
        ex.status = "reviewed"
    audit.record(db, action="document.verified", entity_type="document", entity_id=doc.id,
                 organisation_id=doc.organisation_id, actor_user_id=user.id,
                 after={"document_type": doc.document_type}, ip=client_ip(request))
    return {"ok": True}


# ---------------------------------------------------------------- verification

class FieldReview(BaseModel):
    action: Literal["confirm", "correct", "reject", "reset"]
    value: str | float | int | bool | list | None = None
    note: str | None = Field(None, max_length=1000)


def _field(db: Session, user: User, field_id: uuid.UUID) -> tuple[ExtractedField, DocumentRecord]:
    f = db.get(ExtractedField, field_id)
    if f is None:
        raise HTTPException(404, "Not found")
    ex = db.get(DocumentExtraction, f.extraction_id)
    v = db.get(DocumentVersion, ex.version_id)
    doc, _ = _doc(db, user, v.document_id, P.docs_review)
    return f, doc


@router.patch("/api/extracted-fields/{field_id}")
def review_field(field_id: uuid.UUID, body: FieldReview, request: Request, db: Session = Depends(get_db, scope="function"),
                 user: User = Depends(current_user)) -> dict:
    f, doc = _field(db, user, field_id)
    if f.applied_at:
        raise HTTPException(409, "This value is already in the church record. Change it there instead.")
    before = {"status": f.status, "corrected_value": f.corrected_value}
    if body.action == "correct":
        if body.value in (None, ""):
            raise HTTPException(422, "Enter the correct value")
        f.corrected_value = body.value
    elif body.action != "reset":
        f.corrected_value = None
    f.status = {"confirm": "confirmed", "correct": "corrected", "reject": "rejected", "reset": "pending"}[body.action]
    f.review_note = body.note
    f.reviewed_by, f.reviewed_at = (None, None) if body.action == "reset" else (user.id, datetime.now(UTC))
    audit.record(db, action=f"extraction.field.{f.status}", entity_type="extracted_field", entity_id=f.id,
                 organisation_id=f.organisation_id, actor_user_id=user.id, before=before,
                 after={"status": f.status, "corrected_value": f.corrected_value, "field": f.field_key,
                        "document_id": str(doc.id), "note": body.note}, ip=client_ip(request))
    return {"ok": True, "status": f.status}


@router.post("/api/extracted-fields/{field_id}/apply")
def apply_extracted(field_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"),
                    user: User = Depends(current_user)) -> dict:
    f, doc = _field(db, user, field_id)
    org = get_org_or_404(db, f.organisation_id)
    perms = _perms(db, user, org)
    needed = P.finance_edit if f.field_key.startswith("total_") else P.church_profile_edit
    if needed not in perms:
        raise HTTPException(403, "You do not have permission to change this part of the church record")
    try:
        target = apply_field(db, f, user.id, client_ip(request))
    except ApplyError as e:
        raise HTTPException(409, str(e)) from None
    return {"ok": True, "applied_to": target}


# ---------------------------------------------------------------- file access

@router.get("/api/document-versions/{version_id}/link")
def file_link(version_id: uuid.UUID, disposition: Literal["inline", "attachment"] = "attachment",
              db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    v = db.get(DocumentVersion, version_id)
    if v is None:
        raise HTTPException(404, "Not found")
    doc, _ = _doc(db, user, v.document_id)
    if disposition == "inline" and v.extension not in INLINE_TYPES:
        disposition = "attachment"
    audit.record(db, action="document.link_issued", entity_type="document_version", entity_id=v.id,
                 organisation_id=v.organisation_id, actor_user_id=user.id, after={"disposition": disposition})
    return {"url": f"/api/files/{sign_download(v.id, user.id, disposition)}",
            "expires_in": get_settings().file_url_seconds}


@router.get("/api/document-versions/{version_id}/pages")
def version_pages(version_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    v = db.get(DocumentVersion, version_id)
    if v is None:
        raise HTTPException(404, "Not found")
    _doc(db, user, v.document_id)
    return {"pages": v.pages or [], "tables": v.tables or []}


def _render_pdf_page(data: bytes, page: int) -> bytes | None:
    """Render one PDF page to PNG so previews never run the PDF itself in the browser."""
    import io

    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(data)
    if not 1 <= page <= len(doc):
        return None
    buf = io.BytesIO()
    doc[page - 1].render(scale=1.5).to_pil().save(buf, "PNG")
    return buf.getvalue()


@router.get("/api/files/{token}")
def download(token: str, page: int | None = None) -> Response:
    """Signed, short-lived link. Access is re-checked under the user's own tenant context."""
    parsed = verify_download(token)
    if not parsed:
        raise HTTPException(404, "This link has expired. Open the document again to get a new one.")
    version_id, user_id, disposition = parsed
    with user_session(user_id) as db:
        user = db.get(User, user_id)
        v = db.get(DocumentVersion, version_id)
        if user is None or user.status != UserStatus.active or v is None:
            raise HTTPException(404, "Not found")
        doc, _ = _doc(db, user, v.document_id)
        data = storage().get(v.storage_key)
        audit.record(db, action="document.downloaded", entity_type="document_version", entity_id=v.id,
                     organisation_id=v.organisation_id, actor_user_id=user.id, after={"disposition": disposition})
        db.commit()
        name = v.original_filename.replace('"', "")
        mime = INLINE_TYPES.get(v.extension, "application/octet-stream") if disposition == "inline" else "application/octet-stream"
        if page is not None and disposition == "inline" and v.extension == "pdf":
            data = _render_pdf_page(data, page)
            if data is None:
                raise HTTPException(404, "No such page")
            mime, name = "image/png", f"page-{page}.png"
    return Response(data, media_type=mime, headers={
        "Content-Disposition": f'{disposition}; filename="{name}"', "Cache-Control": "no-store, private",
        "X-Content-Type-Options": "nosniff", "X-Frame-Options": "SAMEORIGIN",  # previewed in the app's own frame
        "Content-Security-Policy": "sandbox; default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'self'"})


# ---------------------------------------------------------------- AI settings

class AISettingsIn(BaseModel):
    enabled: bool


@router.get("/api/churches/{org_id}/ai-settings")
def get_ai_settings(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    org, perms = _church_org(db, user, org_id, P.docs_view)
    prof = db.get(ChurchProfile, org.id)
    logs = []
    if P.docs_review in perms:
        logs = [{"created_at": entry.created_at.isoformat(), "provider": entry.provider, "model": entry.model,
                 "purpose": entry.purpose, "input_chars": entry.input_chars, "redactions": entry.redactions,
                 "outcome": entry.outcome}
                for entry in db.execute(select(AIProcessingLog).where(AIProcessingLog.organisation_id == org.id)
                                        .order_by(AIProcessingLog.created_at.desc()).limit(50)).scalars()]
    prov = get_settings().llm_provider
    return {"enabled": prof.ai_extraction_enabled, "provider_configured": prov != "none", "provider": prov,
            "model": get_settings().llm_model if prov == "anthropic" else None,
            "can_change": P.ai_settings in perms, "log": logs}


@router.put("/api/churches/{org_id}/ai-settings")
def set_ai_settings(org_id: uuid.UUID, body: AISettingsIn, request: Request, db: Session = Depends(get_db, scope="function"),
                    user: User = Depends(current_user)) -> dict:
    org, _ = _church_org(db, user, org_id, P.ai_settings)
    prof = db.get(ChurchProfile, org.id)
    before = prof.ai_extraction_enabled
    prof.ai_extraction_enabled = body.enabled
    audit.record(db, action="church.ai_extraction_setting", entity_type="church_profile", entity_id=org.id,
                 organisation_id=org.id, actor_user_id=user.id, before={"enabled": before},
                 after={"enabled": body.enabled}, ip=client_ip(request))
    return {"ok": True, "enabled": body.enabled}

