"""Ingestion pipeline: check → scan → store → extract → classify → extract fields →
compare with the church record → wait for human verification.

Nothing extracted is written to church records here. That only happens in
apply_field(), after a named person has confirmed or corrected the value.
"""
import hashlib
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.documents import ai as ai_mod
from app.documents.classify import TYPE_CATEGORY, Result, analyse
from app.documents.extract import ExtractionError, extract
from app.documents.intake import IncomingFile, IntakeError, expand
from app.documents.redact import redact
from app.documents.scanner import scanner
from app.documents.storage import storage
from app.models import (AIProcessingLog, ChurchProfile, DocumentExtraction, DocumentRecord, DocumentVersion,
                        ExtractedField, FinancialYear)
from app.services import audit, billing

log = logging.getLogger(__name__)

SENSITIVE_KEYS = {"attendees", "trustees_appointed", "trustees_resigning", "safeguarding_lead"}


@dataclass
class UploadOutcome:
    filename: str
    ok: bool
    message: str
    document_id: uuid.UUID | None = None
    version_id: uuid.UUID | None = None
    duplicate_of: uuid.UUID | None = None


# ---------------------------------------------------------------- intake

def ingest(db: Session, *, org_id: uuid.UUID, user_id: uuid.UUID, filename: str, data: bytes,
           category: str | None = None, financial_year: str | None = None, confidentiality: str = "confidential",
           replace_document: DocumentRecord | None = None, ip: str | None = None) -> list[UploadOutcome]:
    """Accept one uploaded file (or ZIP). Each contained file is checked and scanned on its own."""
    try:
        items, rejected = expand(filename, data)
    except IntakeError as e:
        items, rejected = [], [str(e)]
    if replace_document is not None and (len(items) != 1 or rejected or items[0].source_archive):
        return [UploadOutcome(filename, False, "A replacement must be a single file, not an archive")]
    out = []
    for msg in rejected:
        audit.record(db, action="document.rejected", entity_type="document", organisation_id=org_id,
                     actor_user_id=user_id, after={"filename": filename[:200], "reason": msg[:500]}, ip=ip)
        out.append(UploadOutcome(msg.split(":", 1)[0], False, msg))
    out += [_accept(db, f, org_id=org_id, user_id=user_id, category=category, financial_year=financial_year,
                    confidentiality=confidentiality, replace_document=replace_document, ip=ip) for f in items]
    return out


def _accept(db: Session, f: IncomingFile, **kw) -> UploadOutcome:
    org_id, user_id, ip = kw["org_id"], kw["user_id"], kw["ip"]
    result = scanner().scan(f.data, f.extension)
    if result.status != "clean":
        audit.record(db, action="document.blocked_by_scan", entity_type="document", organisation_id=org_id,
                     actor_user_id=user_id, after={"filename": f.filename, "engine": result.engine, "detail": result.detail}, ip=ip)
        return UploadOutcome(f.filename, False, f"Blocked by the security scan: {result.detail}")

    sha = hashlib.sha256(f.data).hexdigest()
    dup = db.execute(select(DocumentVersion.document_id).where(
        DocumentVersion.organisation_id == org_id, DocumentVersion.sha256 == sha)).scalars().first()

    doc = kw["replace_document"]
    if doc is None:
        doc = DocumentRecord(organisation_id=org_id, name=f.filename.rsplit(".", 1)[0][:300],
                             category=kw["category"] or "other", financial_year=kw["financial_year"],
                             confidentiality=kw["confidentiality"], created_by=user_id)
        db.add(doc)
        db.flush()
        version_no = 1
    else:
        version_no = (db.scalar(select(func.max(DocumentVersion.version_no)).where(DocumentVersion.document_id == doc.id)) or 0) + 1
        doc.review_status = "pending"
    key = storage().put(org_id, f.data)
    v = DocumentVersion(document_id=doc.id, organisation_id=org_id, version_no=version_no, original_filename=f.filename,
                        extension=f.extension, mime_type=f.mime_type, size_bytes=len(f.data), sha256=sha,
                        storage_key=key, source_archive=f.source_archive, scan_status="clean", scan_engine=result.engine,
                        scan_detail=result.detail, scanned_at=datetime.now(UTC), processing_status="queued",
                        uploaded_by=user_id)
    db.add(v)
    db.flush()
    doc.current_version_id = v.id
    audit.record(db, action="document.uploaded" if version_no == 1 else "document.version_added", entity_type="document",
                 entity_id=doc.id, organisation_id=org_id, actor_user_id=user_id,
                 after={"filename": f.filename, "version": version_no, "sha256": sha, "scan": result.engine}, ip=ip)
    msg = "Uploaded and queued for reading"
    if dup and dup != doc.id:
        msg += ". The same file was uploaded before"
    return UploadOutcome(f.filename, True, msg, doc.id, v.id, dup if dup != doc.id else None)


# ---------------------------------------------------------------- processing

def _church(db: Session, org_id: uuid.UUID) -> ChurchProfile | None:
    return db.get(ChurchProfile, org_id)


def _norm_name(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\b(the|church|charity|of)\b", "", s.lower()))


def discrepancies(db: Session, org_id: uuid.UUID, res: Result) -> None:
    """Compare extracted values with what the church has already told us. Flags only; never overwrites."""
    prof = _church(db, org_id)
    vals = {f.key: f for f in res.fields}
    if prof is None:
        return
    if (f := vals.get("legal_name")) and prof.legal_name and isinstance(f.value, str) \
            and _norm_name(f.value) != _norm_name(prof.legal_name):
        f.discrepancy = f"Church record says \"{prof.legal_name}\""  # type: ignore[attr-defined]
    if (f := vals.get("charity_number")) and prof.charity_number and str(f.value) != prof.charity_number:
        f.discrepancy = f"Church record says {prof.charity_number}"  # type: ignore[attr-defined]
    fye = _as_date(vals["financial_year_end"].value) if "financial_year_end" in vals else None
    if fye and prof.financial_year_end_month and (fye.month, fye.day) != (prof.financial_year_end_month, prof.financial_year_end_day):
        vals["financial_year_end"].discrepancy = (  # type: ignore[attr-defined]
            f"Church record has a year end of {prof.financial_year_end_day}/{prof.financial_year_end_month}")
    if fye and (f := vals.get("total_income")):
        fy = db.execute(select(FinancialYear).where(FinancialYear.organisation_id == org_id,
                                                    FinancialYear.year_end == fye)).scalar_one_or_none()
        amt = _as_decimal(f.value)
        if fy and fy.gross_income is not None and amt is not None and abs(fy.gross_income - amt) > 1:
            f.discrepancy = f"Recorded income for this year is £{fy.gross_income:,.2f} ({fy.source.replace('_', ' ')})"  # type: ignore[attr-defined]


def _as_date(v) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _as_decimal(v) -> Decimal | None:
    try:
        return Decimal(str(v).replace(",", "").replace("£", "").strip())
    except (InvalidOperation, ValueError):
        return None


def _run_ai(db: Session, v: DocumentVersion, pages: list[dict]) -> ai_mod.AIResult | None:
    prov = ai_mod.provider()
    prof = _church(db, v.organisation_id)
    if prov is None or prof is None or not prof.ai_extraction_enabled:
        return None
    if not billing.require_capacity(v.organisation_id, "ai_documents_per_month", soft=True):
        log.info("AI reading skipped for %s: plan allowance used or subscription ended", v.id)
        return None
    red_pages, totals = [], {}
    for p in pages:
        text, counts = redact(p.get("text") or "")
        red_pages.append({"page": p["page"], "text": text})
        for k, n in counts.items():
            totals[k] = totals.get(k, 0) + n
    entry = AIProcessingLog(organisation_id=v.organisation_id, version_id=v.id, provider=prov.name,
                            model=getattr(prov, "model", None), purpose="document_extraction",
                            input_chars=sum(len(p["text"]) for p in red_pages), redactions=totals, outcome="error")
    try:
        out = prov.analyse(red_pages, v.original_filename)
    except ai_mod.AIUnavailable as e:
        log.warning("AI extraction unavailable for %s: %s", v.id, e)
        db.add(entry)
        return None
    entry.model, entry.input_tokens, entry.output_tokens = out.model, out.input_tokens, out.output_tokens
    entry.request_id, entry.outcome = out.request_id, out.outcome
    db.add(entry)
    return out if out.outcome == "ok" else None


def process_version(db: Session, version_id: uuid.UUID) -> DocumentVersion:
    v = db.get(DocumentVersion, version_id)
    if v is None:
        raise LookupError(version_id)
    if v.scan_status != "clean":  # defence in depth: never read an unscanned file
        v.processing_status = "blocked"
        return v
    v.processing_status = "processing"
    db.flush()
    try:
        ex = extract(storage().get(v.storage_key), v.extension)
    except ExtractionError as e:
        v.processing_status, v.processing_error = "failed", str(e)
        return v
    v.pages, v.tables = ex.pages, ex.tables[:200]
    v.page_count, v.is_scanned_image, v.ocr_confidence = len(ex.pages), ex.is_scanned_image, ex.ocr_confidence
    doc = db.get(DocumentRecord, v.document_id)

    rules = analyse(ex.pages, v.original_filename, doc.document_type)
    provider, model, res = "rules", None, rules
    ai_out = _run_ai(db, v, ex.pages)
    if ai_out is not None:
        res, model = ai_out.result, ai_out.model
        provider = ai_mod.provider().name
        if doc.document_type:  # a person already confirmed the type; keep it
            res.doc_type, res.category = doc.document_type, TYPE_CATEGORY.get(doc.document_type, "other")
        have = {f.key for f in res.fields}
        res.fields += [f for f in rules.fields if f.key not in have]  # keep rule finds the AI missed
    if ex.is_scanned_image and (ex.ocr_confidence or 0) < 0.6:
        res.issues.append("The scan is hard to read. Check the values carefully or upload a clearer copy.")
    discrepancies(db, v.organisation_id, res)

    extraction = DocumentExtraction(version_id=v.id, organisation_id=v.organisation_id, detected_type=res.doc_type,
                                    detected_category=res.category, classification_confidence=res.confidence,
                                    classification_reason=res.reason, provider=provider, model=model, issues=res.issues)
    db.add(extraction)
    db.flush()
    ocr_factor = ex.ocr_confidence if ex.is_scanned_image and ex.ocr_confidence else 1.0
    for i, f in enumerate(res.fields):
        db.add(ExtractedField(extraction_id=extraction.id, organisation_id=v.organisation_id, position=i,
                              field_key=f.key, label=f.label, value=f.value,
                              confidence=round(f.confidence * min(1.0, 0.5 + ocr_factor / 2), 2),
                              source_page=f.page, source_excerpt=(f.excerpt or "")[:2000] or None,
                              excerpt_verified=f.verified, sensitive=f.sensitive or f.key in SENSITIVE_KEYS,
                              discrepancy=getattr(f, "discrepancy", None)))
    if doc.category == "other" and res.doc_type != "other":
        doc.category = res.category  # filing suggestion only; the person can change it
    doc.review_status = "in_review"
    v.processing_status = "extracted"
    return v


def process_queued(db: Session, limit: int = 5) -> int:
    """Worker loop body: claim queued versions with SKIP LOCKED so several workers can run."""
    ids = db.execute(select(DocumentVersion.id).where(DocumentVersion.processing_status == "queued")
                     .order_by(DocumentVersion.created_at).limit(limit).with_for_update(skip_locked=True)).scalars().all()
    for vid in ids:
        try:
            process_version(db, vid)
        except Exception:  # noqa: BLE001 - one bad file must not stop the queue
            log.exception("Processing failed for %s", vid)
            v = db.get(DocumentVersion, vid)
            v.processing_status, v.processing_error = "failed", "Unexpected error while reading the file"
        db.commit()
    return len(ids)


def maybe_process_inline(db: Session, version_ids: list[uuid.UUID]) -> None:
    if get_settings().process_inline:
        for vid in version_ids:
            process_version(db, vid)


# ---------------------------------------------------------------- applying verified values

PROFILE_TARGETS = {"legal_name": "legal_name", "charity_number": "charity_number"}
MONEY_TARGETS = {"total_income": "gross_income", "total_expenditure": "total_expenditure", "total_assets": "gross_assets"}


class ApplyError(ValueError):
    pass


def apply_field(db: Session, fld: ExtractedField, user_id: uuid.UUID, ip: str | None = None) -> str:
    """Write a confirmed/corrected value into the church record. Returns a description of the target."""
    if fld.status not in ("confirmed", "corrected"):
        raise ApplyError("Only confirmed or corrected values can be applied")
    if fld.applied_at:
        raise ApplyError("This value has already been applied")
    value = fld.corrected_value if fld.status == "corrected" else fld.value
    org_id = fld.organisation_id
    prof = _church(db, org_id)
    target: str
    if fld.field_key in PROFILE_TARGETS and prof is not None:
        col = PROFILE_TARGETS[fld.field_key]
        before = getattr(prof, col)
        setattr(prof, col, str(value)[:300])
        target = f"church_profile.{col}"
        audit.record(db, action="church.profile.updated_from_document", entity_type="church_profile", entity_id=org_id,
                     organisation_id=org_id, actor_user_id=user_id, before={col: before}, after={col: str(value), "field_id": str(fld.id)}, ip=ip)
    elif fld.field_key == "financial_year_end" and prof is not None:
        d = _as_date(value)
        if not d:
            raise ApplyError("Not a valid date")
        before = {"month": prof.financial_year_end_month, "day": prof.financial_year_end_day}
        prof.financial_year_end_month, prof.financial_year_end_day = d.month, d.day
        target = "church_profile.financial_year_end"
        audit.record(db, action="church.profile.updated_from_document", entity_type="church_profile", entity_id=org_id,
                     organisation_id=org_id, actor_user_id=user_id, before=before, after={"month": d.month, "day": d.day}, ip=ip)
    elif fld.field_key in MONEY_TARGETS:
        fye_field = db.execute(select(ExtractedField).where(
            ExtractedField.extraction_id == fld.extraction_id, ExtractedField.field_key == "financial_year_end",
            ExtractedField.status.in_(["confirmed", "corrected"]))).scalar_one_or_none()
        if fye_field is None:
            raise ApplyError("Confirm the financial year end from this document first")
        fye = _as_date(fye_field.corrected_value if fye_field.status == "corrected" else fye_field.value)
        amt = _as_decimal(value)
        if fye is None or amt is None:
            raise ApplyError("Not a valid amount or year end")
        fy = db.execute(select(FinancialYear).where(FinancialYear.organisation_id == org_id,
                                                    FinancialYear.year_end == fye)).scalar_one_or_none()
        if fy is None:
            fy = FinancialYear(organisation_id=org_id, year_end=fye)
            db.add(fy)
        col = MONEY_TARGETS[fld.field_key]
        before = getattr(fy, col)
        setattr(fy, col, amt)
        fy.source = "verified_accounts"
        target = f"financial_year[{fye.isoformat()}].{col}"
        audit.record(db, action="finance.updated_from_document", entity_type="financial_year", entity_id=fye.isoformat(),
                     organisation_id=org_id, actor_user_id=user_id, before={col: str(before) if before is not None else None},
                     after={col: str(amt), "field_id": str(fld.id)}, ip=ip)
    else:
        target = "verified_record"  # kept as verified evidence; used by the application builder (Phase 3)
    fld.applied_at, fld.applied_to = datetime.now(UTC), target
    return target
