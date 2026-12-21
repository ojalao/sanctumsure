"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";

/** Plain-English labels that keep law, Commission guidance and good practice visibly separate (spec section 28). */
export const CLASS_LABEL: Record<string, string> = {
  legal_requirement: "Legal requirement",
  commission_guidance: "Charity Commission requirement or guidance",
  denominational_requirement: "Denominational requirement",
  good_practice: "Recommended good practice",
  platform_option: "SanctumSure default",
  platform: "SanctumSure check",
};

export const fmtDate = (d: string | null | undefined) =>
  d ? new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }) : "-";
export const money = (v: number | null | undefined) => (v === null || v === undefined ? "-" : `£${Number(v).toLocaleString("en-GB")}`);

export function ClassTag({ c }: { c: string }) {
  return <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-medium text-slate-700">{CLASS_LABEL[c] ?? c}</span>;
}

type Doc = { id: string; name: string; archived: boolean; document_type_label: string | null; suggested_type_label: string | null };

/** Choose one of the church's current documents. */
export function DocPicker({ churchId, id, value, onChange, label }: { churchId: string; id: string; value: string | null; onChange: (v: string | null) => void; label: string }) {
  const [docs, setDocs] = useState<Doc[]>([]);
  useEffect(() => { api<{ items: Doc[] }>(`/api/churches/${churchId}/documents`).then((r) => setDocs(r.items.filter((d) => !d.archived))).catch(() => setDocs([])); }, [churchId]);
  return (
    <div>
      <label htmlFor={id} className="label">{label}</label>
      <select id={id} className="input" value={value ?? ""} onChange={(e) => onChange(e.target.value || null)}>
        <option value="">Choose a document…</option>
        {docs.map((d) => <option key={d.id} value={d.id}>{d.name}{d.document_type_label || d.suggested_type_label ? ` (${d.document_type_label ?? d.suggested_type_label})` : ""}</option>)}
      </select>
      <p className="hint">Upload it on the Documents page first if it is not listed.</p>
    </div>
  );
}
