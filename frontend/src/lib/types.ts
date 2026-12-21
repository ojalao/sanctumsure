export type Membership = { id: string; organisation_id: string; organisation_name: string; organisation_type: string; role: string; status: string; expires_at: string | null };
export type Me = { id: string; email: string; full_name: string; mfa_enabled: boolean; memberships: Membership[]; product_name: string };
export type Light = "green" | "amber" | "red" | "grey";
export type DashItem = { key: string; label: string; status: string; detail: string; light: Light; outcome?: string };
export type Citation = { rule_key: string; title: string; url: string; classification: string };
export type Assessment = {
  id: string; outcome: string; effective_outcome: string; assessed_at: string; is_current: boolean;
  rule_set_versions: Record<string, number>; answers: Record<string, unknown>;
  result: { label: string; summary: string; reasons: { text: string }[]; citations: Citation[]; flags: string[]; after_exception_ends: string | null; disclaimer: string };
  override: { outcome: string; label: string; reason: string; at: string } | null;
};
export type Meta = { product_name: string; tagline: string; environment: string; roles: Record<string, string>; denomination_bodies: { key: string; name: string; family: string }[]; affiliation_conditions: { key: string; label: string; applies_to_bodies: string[] | null }[] };
