"""Document repository, versions, AI extraction and verification records."""
import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.base import TimestampMixin, uuid_pk

CATEGORIES = {
    "legal_constitutional": "Legal and constitutional",
    "trustee_information": "Trustee information",
    "financial_records": "Financial records",
    "governance": "Governance",
    "safeguarding": "Safeguarding",
    "property_assets": "Property and assets",
    "registration_applications": "Registration applications",
    "annual_compliance": "Annual compliance",
    "correspondence": "Correspondence",
    "other": "Other supporting evidence",
}
CONFIDENTIALITY = ["internal", "confidential", "restricted"]


class DocumentRecord(TimestampMixin, Base):
    __tablename__ = "document_records"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False, default="other")
    document_type: Mapped[str | None] = mapped_column(String(60))  # confirmed type, e.g. constitution
    financial_year: Mapped[str | None] = mapped_column(String(20))
    expiry_date: Mapped[date | None] = mapped_column(Date)
    review_status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)  # pending | in_review | verified | rejected
    approval_status: Mapped[str] = mapped_column(String(20), default="not_required", nullable=False)  # not_required | awaiting | approved
    confidentiality: Mapped[str] = mapped_column(String(20), default="confidential", nullable=False)
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("document_versions.id", use_alter=True, name="fk_doc_current_version"))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    versions: Mapped[list["DocumentVersion"]] = relationship(back_populates="document", foreign_keys="DocumentVersion.document_id",
                                                             order_by="DocumentVersion.version_no")


class DocumentVersion(Base):
    __tablename__ = "document_versions"
    __table_args__ = (UniqueConstraint("document_id", "version_no", name="uq_doc_version"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_records.id", ondelete="CASCADE"), nullable=False, index=True)
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    original_filename: Mapped[str] = mapped_column(String(300), nullable=False)
    extension: Mapped[str] = mapped_column(String(10), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    storage_key: Mapped[str] = mapped_column(String(300), nullable=False)
    source_archive: Mapped[str | None] = mapped_column(String(300))
    scan_status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)  # pending | clean | infected | rejected | error
    scan_engine: Mapped[str | None] = mapped_column(String(60))
    scan_detail: Mapped[str | None] = mapped_column(Text)
    scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_status: Mapped[str] = mapped_column(String(20), default="queued", nullable=False)  # queued | processing | extracted | failed | blocked
    processing_error: Mapped[str | None] = mapped_column(Text)
    is_scanned_image: Mapped[bool | None] = mapped_column(Boolean)
    ocr_confidence: Mapped[float | None] = mapped_column(Float)
    page_count: Mapped[int | None] = mapped_column(Integer)
    pages: Mapped[list | None] = mapped_column(JSONB)   # [{page, text}]
    tables: Mapped[list | None] = mapped_column(JSONB)  # [{page, rows}]
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    document: Mapped[DocumentRecord] = relationship(back_populates="versions", foreign_keys=[document_id])


class DocumentExtraction(Base):
    __tablename__ = "document_extractions"
    id: Mapped[uuid.UUID] = uuid_pk()
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    detected_type: Mapped[str] = mapped_column(String(60), nullable=False)
    detected_category: Mapped[str] = mapped_column(String(40), nullable=False)
    classification_confidence: Mapped[float] = mapped_column(Float, nullable=False)
    classification_reason: Mapped[str | None] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)  # rules | anthropic | fake
    model: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20), default="awaiting_review", nullable=False)  # awaiting_review | reviewed
    issues: Mapped[list | None] = mapped_column(JSONB)  # missing / conflicting information
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    fields: Mapped[list["ExtractedField"]] = relationship(back_populates="extraction", order_by="ExtractedField.position")


class ExtractedField(Base):
    """One extracted value. Never applied to church records until a person confirms or corrects it."""

    __tablename__ = "extracted_fields"
    id: Mapped[uuid.UUID] = uuid_pk()
    extraction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_extractions.id", ondelete="CASCADE"), nullable=False, index=True)
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    field_key: Mapped[str] = mapped_column(String(80), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    value: Mapped[dict | list | str | float | int | bool | None] = mapped_column(JSONB)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    source_page: Mapped[int | None] = mapped_column(Integer)
    source_excerpt: Mapped[str | None] = mapped_column(Text)
    excerpt_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sensitive: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    discrepancy: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)  # pending | confirmed | corrected | rejected
    corrected_value: Mapped[dict | list | str | float | int | bool | None] = mapped_column(JSONB)
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    applied_to: Mapped[str | None] = mapped_column(String(120))

    extraction: Mapped[DocumentExtraction] = relationship(back_populates="fields")


class AIProcessingLog(Base):
    """Every call to an external AI service: what, why, how much, what was redacted. No document content stored."""

    __tablename__ = "ai_processing_logs"
    id: Mapped[uuid.UUID] = uuid_pk()
    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("document_versions.id", ondelete="SET NULL"))
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    model: Mapped[str | None] = mapped_column(String(80))
    purpose: Mapped[str] = mapped_column(String(60), nullable=False)
    input_chars: Mapped[int] = mapped_column(Integer, nullable=False)
    redactions: Mapped[dict | None] = mapped_column(JSONB)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    request_id: Mapped[str | None] = mapped_column(String(120))
    outcome: Mapped[str] = mapped_column(String(30), nullable=False)  # ok | refused | error
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
