export type Membership = { id: string; organisation_id: string; organisation_name: string; organisation_type: string; role: string; status: string; expires_at: string | null };
export type Me = { id: string; email: string; full_name: string; mfa_enabled: boolean; memberships: Membership[]; product_name: string };
export type Light = "green" | "amber" | "red" | "grey";
export type DashItem = { key: string; label: string; status: string; detail: string; light: Light; outcome?: string; missing?: string[] };
export type Citation = { rule_key: string; title: string; url: string; classification: string };
export type Assessment = {
  id: string; outcome: string; effective_outcome: string; assessed_at: string; is_current: boolean;
  rule_set_versions: Record<string, number>; answers: Record<string, unknown>;
  result: { label: string; summary: string; reasons: { text: string }[]; citations: Citation[]; flags: string[]; after_exception_ends: string | null; disclaimer: string };
  override: { outcome: string; label: string; reason: string; at: string } | null;
};
export type Meta = { product_name: string; tagline: string; environment: string; roles: Record<string, string>; denomination_bodies: { key: string; name: string; family: string }[]; affiliation_conditions: { key: string; label: string; applies_to_bodies: string[] | null }[] };

export type DocVersion = { id: string; version_no: number; original_filename: string; extension: string; size_bytes: number; sha256: string; source_archive: string | null; scan_status: string; scan_engine: string | null; scan_detail: string | null; processing_status: string; processing_error: string | null; is_scanned_image: boolean | null; ocr_confidence: number | null; page_count: number | null; previewable: boolean; created_at: string };
export type DocSummary = { id: string; name: string; category: string; category_label: string; document_type: string | null; document_type_label: string | null; suggested_type: string | null; suggested_type_label: string | null; financial_year: string | null; expiry_date: string | null; review_status: string; approval_status: string; confidentiality: string; archived: boolean; created_at: string; current_version: DocVersion | null; fields_awaiting_review: number | null };
export type ExtractedField = { id: string; key: string; label: string; value: unknown; hidden: boolean; confidence: number; source_page: number | null; source_excerpt: string | null; excerpt_verified: boolean; sensitive: boolean; discrepancy: string | null; status: "pending" | "confirmed" | "corrected" | "rejected"; corrected_value: unknown; review_note: string | null; reviewed_at: string | null; applied_to: string | null; applied_at: string | null };
export type DocDetail = DocSummary & { versions: DocVersion[]; can_review: boolean; can_upload: boolean; extraction: null | { id: string; detected_type: string; detected_type_label: string; detected_category: string; classification_confidence: number; classification_reason: string; provider: string; model: string | null; status: string; issues: string[]; fields: ExtractedField[] } };
