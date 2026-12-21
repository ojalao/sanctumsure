"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Alert, Field, Loading, StatusBadge } from "@/components/ui";
import { api, apiUpload, errorText } from "@/lib/api";
import type { DocSummary, Light } from "@/lib/types";
import { useChurchId } from "@/lib/useChurchId";

type ListResp = { items: DocSummary[]; categories: Record<string, string>; types: Record<string, string>; confidentiality: string[]; can_upload: boolean; can_review: boolean };
type Summary = { total: number; awaiting_review: number; verified: number; key_documents: { key: string; label: string; status: string; count: number }[]; expiring: { id: string; name: string; expiry_date: string }[] };
type UploadResult = { filename: string; ok: boolean; message: string; document_id: string | null; duplicate_of: string | null };
type AISettings = { enabled: boolean; provider_configured: boolean; provider: string; model: string | null; can_change: boolean; log: { created_at: string; model: string | null; input_chars: number; redactions: Record<string, number>; outcome: string }[] };

const ACCEPT = ".pdf,.doc,.docx,.rtf,.txt,.odt,.xls,.xlsx,.csv,.ods,.ppt,.pptx,.jpg,.jpeg,.png,.tif,.tiff,.heic,.eml,.msg,.zip";
const CONF_LABEL: Record<string, string> = { internal: "Internal (everyone with access to this church)", confidential: "Confidential (not read-only users)", restricted: "Restricted (administrators, secretary and trustees)" };

function reviewLight(d: DocSummary): { light: Light; text: string } {
  const v = d.current_version;
  if (v?.processing_status === "failed") return { light: "red", text: "Could not be read" };
  if (v && ["queued", "processing"].includes(v.processing_status)) return { light: "grey", text: "Being read" };
  if (d.review_status === "verified") return { light: "green", text: "Verified" };
  if (d.review_status === "rejected") return { light: "red", text: "Rejected" };
  return { light: "amber", text: d.fields_awaiting_review ? `${d.fields_awaiting_review} values to check` : "Awaiting review" };
}
const KEY_LIGHT: Record<string, Light> = { verified: "green", in_review: "amber", missing: "red" };
const KEY_TEXT: Record<string, string> = { verified: "Verified", in_review: "Uploaded, awaiting review", missing: "Not uploaded" };

export default function Documents() {
  const id = useChurchId();
  const [list, setList] = useState<ListResp | null>(null);
  const [sum, setSum] = useState<Summary | null>(null);
  const [ai, setAi] = useState<AISettings | null>(null);
  const [filters, setFilters] = useState({ q: "", category: "", review_status: "", archived: false });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState<UploadResult[] | null>(null);
  const [meta, setMeta] = useState({ category: "", financial_year: "", confidentiality: "confidential" });
  const [drag, setDrag] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const load = () => {
    api<ListResp>(`/api/churches/${id}/documents`, { params: { ...filters, archived: filters.archived ? "true" : undefined } }).then(setList).catch((e) => setErr(errorText(e)));
    api<Summary>(`/api/churches/${id}/documents/summary`).then(setSum).catch(() => {});
    api<AISettings>(`/api/churches/${id}/ai-settings`).then(setAi).catch(() => {});
  };
  useEffect(() => { load(); }, [id, filters]); // eslint-disable-line react-hooks/exhaustive-deps

  async function send(files: FileList | File[]) {
    if (!files.length) return;
    setBusy(true); setErr(null); setResults(null);
    const form = new FormData();
    Array.from(files).forEach((f) => form.append("files", f));
    Object.entries(meta).forEach(([k, v]) => v && form.append(k, v));
    try { setResults((await apiUpload<{ results: UploadResult[] }>(`/api/churches/${id}/documents`, form)).results); load(); }
    catch (e) { setErr(errorText(e)); }
    finally { setBusy(false); if (fileRef.current) fileRef.current.value = ""; }
  }

  async function toggleAi(enabled: boolean) {
    try { await api(`/api/churches/${id}/ai-settings`, { method: "PUT", body: { enabled } }); load(); } catch (e) { setErr(errorText(e)); }
  }

  if (!list) return err ? <Alert kind="error">{err}</Alert> : <Loading />;
  return (
    <div className="space-y-6">
      <div>
        <h1 className="h1">Documents</h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-700">Upload your constitution, accounts, minutes and policies. Each file is checked for viruses and harmful content, stored encrypted, and read automatically. Nothing read from a document is used until someone at the church has checked it against the original.</p>
      </div>
      {err && <Alert kind="error">{err}</Alert>}

      {sum && (
        <section aria-labelledby="keydocs" className="card">
          <h2 id="keydocs" className="h2">Documents you will need to register</h2>
          <ul className="mt-3 grid gap-2 sm:grid-cols-2">
            {sum.key_documents.map((k) => (
              <li key={k.key} className="flex items-center justify-between gap-3 rounded-md border border-navy-100 p-3 text-sm">
                <span>{k.label}</span><StatusBadge light={KEY_LIGHT[k.status]} text={KEY_TEXT[k.status]} />
              </li>
            ))}
          </ul>
          {sum.expiring.length > 0 && <div className="mt-3"><Alert kind="warning">Expiring within 60 days: {sum.expiring.map((e, i) => <span key={e.id}>{i > 0 && ", "}<Link className="underline" href={`/app/churches/${id}/documents/${e.id}`}>{e.name}</Link> ({e.expiry_date})</span>)}</Alert></div>}
        </section>
      )}

      {list.can_upload && (
        <section aria-labelledby="upload" className="card space-y-4">
          <h2 id="upload" className="h2">Upload documents</h2>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field id="cat" label="Category" hint="Leave blank and we will suggest one."><select id="cat" className="input" value={meta.category} onChange={(e) => setMeta({ ...meta, category: e.target.value })}><option value="">Suggest for me</option>{Object.entries(list.categories).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
            <Field id="fy" label="Financial year (optional)" hint="For example 2025 or 2024-25."><input id="fy" className="input" maxLength={20} value={meta.financial_year} onChange={(e) => setMeta({ ...meta, financial_year: e.target.value })} /></Field>
            <Field id="conf" label="Who can see it"><select id="conf" className="input" value={meta.confidentiality} onChange={(e) => setMeta({ ...meta, confidentiality: e.target.value })}>{list.confidentiality.map((c) => <option key={c} value={c}>{CONF_LABEL[c]}</option>)}</select></Field>
          </div>
          <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)} onDrop={(e) => { e.preventDefault(); setDrag(false); send(e.dataTransfer.files); }}
            className={`rounded-lg border-2 border-dashed p-6 text-center ${drag ? "border-accent-600 bg-accent-50" : "border-navy-100"}`}>
            <label htmlFor="files" className="btn-accent cursor-pointer">{busy ? "Uploading and reading…" : "Choose files"}</label>
            <input ref={fileRef} id="files" type="file" multiple accept={ACCEPT} className="sr-only" disabled={busy} onChange={(e) => e.target.files && send(e.target.files)} />
            <p className="hint mt-2">or drag them here. PDF, Word, Excel, PowerPoint, OpenDocument, RTF, text, CSV, photos and scans (JPG, PNG, TIFF, HEIC), emails (EML, MSG) or a ZIP of these. Up to 25 MB each.</p>
          </div>
          {results && (
            <ul className="space-y-1 text-sm" aria-live="polite">
              {results.map((r, i) => (
                <li key={i} className={r.ok ? "text-emerald-800" : "text-red-800"}>
                  <strong>{r.ok ? "Accepted" : "Not accepted"}:</strong> {r.filename}. {r.message}.
                  {r.ok && r.document_id && <> <Link className="underline" href={`/app/churches/${id}/documents/${r.document_id}`}>Check what was found</Link></>}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <section aria-labelledby="repo" className="space-y-3">
        <h2 id="repo" className="h2">All documents</h2>
        <div className="flex flex-wrap items-end gap-3">
          <div className="w-56"><Field id="q" label="Search"><input id="q" className="input" value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} /></Field></div>
          <div className="w-56"><Field id="fc" label="Category"><select id="fc" className="input" value={filters.category} onChange={(e) => setFilters({ ...filters, category: e.target.value })}><option value="">All</option>{Object.entries(list.categories).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field></div>
          <div className="w-48"><Field id="fs" label="Review status"><select id="fs" className="input" value={filters.review_status} onChange={(e) => setFilters({ ...filters, review_status: e.target.value })}><option value="">All</option><option value="in_review">Awaiting review</option><option value="verified">Verified</option><option value="pending">Not yet read</option></select></Field></div>
          <label className="flex items-center gap-2 pb-2 text-sm"><input type="checkbox" checked={filters.archived} onChange={(e) => setFilters({ ...filters, archived: e.target.checked })} /> Show archived</label>
        </div>
        <div className="overflow-x-auto rounded-xl border border-navy-100 bg-white">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">Documents</caption>
            <thead className="bg-navy-50 text-navy-900"><tr><th className="p-3">Document</th><th className="p-3">Type</th><th className="p-3">Category</th><th className="p-3">Version</th><th className="p-3">Uploaded</th><th className="p-3">Status</th></tr></thead>
            <tbody>
              {list.items.map((d) => { const s = reviewLight(d); return (
                <tr key={d.id} className="border-t border-navy-100">
                  <td className="p-3"><Link className="font-medium text-navy-900 underline" href={`/app/churches/${id}/documents/${d.id}`}>{d.name}</Link><br /><span className="text-xs text-slate-600">{d.current_version?.original_filename}{d.financial_year && ` · ${d.financial_year}`}{d.confidentiality === "restricted" && " · Restricted"}</span></td>
                  <td className="p-3">{d.document_type_label ?? (d.suggested_type_label ? <span>{d.suggested_type_label} <span className="text-xs text-slate-600">(suggested)</span></span> : "Not known")}</td>
                  <td className="p-3">{d.category_label}</td>
                  <td className="p-3">{d.current_version?.version_no ?? "-"}</td>
                  <td className="p-3">{new Date(d.created_at).toLocaleDateString("en-GB")}</td>
                  <td className="p-3"><StatusBadge light={s.light} text={s.text} /></td>
                </tr>); })}
              {list.items.length === 0 && <tr><td className="p-3" colSpan={6}>No documents yet.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>

      {ai && (
        <section aria-labelledby="aiset" className="card space-y-3">
          <h2 id="aiset" className="h2">AI reading (optional)</h2>
          <p className="text-sm text-slate-700">Every document is read on our own servers using built-in rules. You can also let an AI service read documents to find more detail. If you turn this on, bank details, National Insurance numbers, email addresses, phone numbers, dates of birth and postcodes are removed before anything is sent. Your documents are not used to train AI models, and every value it finds still has to be checked by a person here.</p>
          {!ai.provider_configured && <Alert>AI reading is not set up on this server yet, so documents are read with the built-in rules only.</Alert>}
          {ai.provider_configured && (
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <StatusBadge light={ai.enabled ? "green" : "grey"} text={ai.enabled ? "On for this church" : "Off for this church"} />
              {ai.can_change && <button className="btn-ghost" onClick={() => toggleAi(!ai.enabled)}>{ai.enabled ? "Turn off" : "Turn on"}</button>}
              {!ai.can_change && <span className="text-slate-600">Only a church administrator can change this.</span>}
            </div>
          )}
          {ai.log.length > 0 && (
            <details className="text-sm"><summary className="cursor-pointer font-medium">AI activity log ({ai.log.length})</summary>
              <ul className="mt-2 space-y-1">{ai.log.map((l, i) => <li key={i}>{new Date(l.created_at).toLocaleString("en-GB")}: {l.model ?? "AI"}, {l.input_chars.toLocaleString()} characters sent, {Object.values(l.redactions ?? {}).reduce((a, b) => a + b, 0)} items removed first, result {l.outcome}</li>)}</ul>
            </details>
          )}
        </section>
      )}
    </div>
  );
}
