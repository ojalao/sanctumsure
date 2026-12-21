"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Alert, Field, Loading, StatusBadge } from "@/components/ui";
import { api, apiUpload, errorText } from "@/lib/api";
import type { DocDetail, ExtractedField, Light } from "@/lib/types";

type Pages = { pages: { page: number; text: string; ocr?: boolean }[]; tables: { page: number; rows: string[][]; sheet?: string }[] };
type Meta = { categories: Record<string, string>; types: Record<string, string>; confidentiality: string[] };

const STATUS: Record<ExtractedField["status"], { light: Light; text: string }> = {
  pending: { light: "amber", text: "To check" }, confirmed: { light: "green", text: "Confirmed" },
  corrected: { light: "green", text: "Corrected" }, rejected: { light: "red", text: "Rejected" },
};
const APPLY_LABEL: Record<string, string> = {
  legal_name: "Use as the church's legal name", charity_number: "Save as the charity number", financial_year_end: "Use as the financial year end",
  total_income: "Save as income for this year", total_expenditure: "Save as spending for this year", total_assets: "Save as assets for this year",
};

function target(t: string | null): string {
  if (!t) return "the church record";
  const fy = t.match(/^financial_year\[(\d{4}-\d{2}-\d{2})\]\.(\w+)$/);
  if (fy) return `the ${{ gross_income: "income", total_expenditure: "spending", gross_assets: "assets" }[fy[2]] ?? fy[2]} for the year ending ${new Date(fy[1]).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" })}`;
  return { "church_profile.legal_name": "the church's legal name", "church_profile.charity_number": "the charity number", "church_profile.financial_year_end": "the financial year end", verified_record: "the church's verified records" }[t] ?? "the church record";
}

const MONEY = new Set(["total_income", "total_expenditure", "total_assets", "liabilities", "net_assets", "restricted_funds", "unrestricted_funds"]);

function show(v: unknown, key?: string): string {
  if (v === null || v === undefined || v === "") return "Nothing found";
  if (key && MONEY.has(key) && !isNaN(Number(v))) return Number(v).toLocaleString("en-GB", { style: "currency", currency: "GBP", maximumFractionDigits: 2 });
  if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v)) return new Date(v).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
  if (Array.isArray(v)) return v.join("\n");
  if (typeof v === "boolean") return v ? "Yes" : "No";
  return String(v);
}

function Confidence({ value }: { value: number }) {
  const pct = Math.round(value * 100);
  const word = value >= 0.8 ? "High" : value >= 0.55 ? "Medium" : "Low";
  return <span className="text-xs text-slate-700" title={`${pct}%`}>{word} confidence ({pct}%)</span>;
}

function FieldCard({ f, canReview, onChange }: { f: ExtractedField; canReview: boolean; onChange: () => void }) {
  const [editing, setEditing] = useState(false);
  const [val, setVal] = useState(show(f.corrected_value ?? f.value));
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  async function act(action: string, body: Record<string, unknown> = {}) {
    setErr(null);
    try { await api(`/api/extracted-fields/${f.id}`, { method: "PATCH", body: { action, ...body } }); setEditing(false); onChange(); }
    catch (e) { setErr(errorText(e)); }
  }
  async function apply() {
    setErr(null);
    try { await api(`/api/extracted-fields/${f.id}/apply`, { method: "POST" }); onChange(); }
    catch (e) { setErr(errorText(e)); }
  }
  const st = STATUS[f.status];
  const shown = f.status === "corrected" ? f.corrected_value : f.value;
  return (
    <li className="rounded-lg border border-navy-100 bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">{f.label}{f.sensitive && <span className="ml-2 text-xs font-normal text-slate-600">(personal information)</span>}</h3>
        <StatusBadge light={st.light} text={st.text} />
      </div>
      {f.hidden ? <p className="mt-2 text-sm text-slate-700">Hidden: you do not have permission to see personal information in documents.</p> : (
        <>
          <p className="mt-2 whitespace-pre-line text-sm">{show(shown, f.key)}</p>
          {f.status === "corrected" && <p className="text-xs text-slate-600">Originally read as: {show(f.value, f.key)}</p>}
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
            <Confidence value={f.confidence} />
            <span className="text-xs text-slate-700">{f.source_page ? `Page ${f.source_page}` : "Page not known"}</span>
            {!f.excerpt_verified && <span className="text-xs font-medium text-red-800">The quoted words were not found in the document: check carefully</span>}
          </div>
          {f.source_excerpt && <blockquote className="mt-2 border-l-4 border-accent-600 bg-navy-50 px-3 py-2 text-xs text-slate-800">“{f.source_excerpt.slice(0, 400)}{f.source_excerpt.length > 400 ? "…" : ""}”</blockquote>}
        </>
      )}
      {f.discrepancy && <div className="mt-2"><Alert kind="warning">Does not match your records. {f.discrepancy}.</Alert></div>}
      {f.review_note && <p className="mt-2 text-xs text-slate-700">Note: {f.review_note}</p>}
      {f.applied_at && <p className="mt-2 text-xs text-emerald-800" role="status">Saved as {target(f.applied_to)}.</p>}
      {err && <div className="mt-2"><Alert kind="error">{err}</Alert></div>}
      {canReview && !f.applied_at && !f.hidden && (
        editing ? (
          <div className="mt-3 space-y-2">
            <Field id={`v-${f.id}`} label="Correct value"><textarea id={`v-${f.id}`} className="input" rows={Math.min(6, val.split("\n").length + 1)} value={val} onChange={(e) => setVal(e.target.value)} /></Field>
            <Field id={`n-${f.id}`} label="Why are you changing it? (optional)"><input id={`n-${f.id}`} className="input" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
            <div className="flex gap-2"><button className="btn-primary" onClick={() => act("correct", { value: Array.isArray(f.value) ? val.split("\n").filter(Boolean) : val, note: note || null })}>Save correction</button><button className="btn-ghost" onClick={() => setEditing(false)}>Cancel</button></div>
          </div>
        ) : (
          <div className="mt-3 flex flex-wrap gap-2">
            {f.status === "pending" ? (<>
              <button className="btn-accent" onClick={() => act("confirm")}>Correct as shown</button>
              <button className="btn-ghost" onClick={() => setEditing(true)}>Change it</button>
              <button className="btn-ghost" onClick={() => act("reject")}>Not right, ignore it</button>
            </>) : (<>
              {["confirmed", "corrected"].includes(f.status) && APPLY_LABEL[f.key] && <button className="btn-primary" onClick={apply}>{APPLY_LABEL[f.key]}</button>}
              <button className="btn-ghost" onClick={() => act("reset")}>Undo my review</button>
            </>)}
          </div>
        )
      )}
    </li>
  );
}

export default function DocumentReview() {
  const { id, docId } = useParams<{ id: string; docId: string }>();
  const [d, setD] = useState<DocDetail | null>(null);
  const [meta, setMeta] = useState<Meta | null>(null);
  const [pages, setPages] = useState<Pages | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [tab, setTab] = useState<"original" | "text">("original");
  const [err, setErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = async () => {
    try {
      const doc = await api<DocDetail>(`/api/documents/${docId}`);
      setD(doc);
      const v = doc.current_version;
      if (v) {
        api<Pages>(`/api/document-versions/${v.id}/pages`).then(setPages).catch(() => {});
        if (v.previewable) api<{ url: string }>(`/api/document-versions/${v.id}/link`, { params: { disposition: "inline" } }).then((r) => setPreview(r.url)).catch(() => {});
        else setTab("text");
      }
    } catch (e) { setErr(errorText(e)); }
  };
  useEffect(() => { load(); api<Meta>(`/api/churches/${id}/documents`).then(setMeta).catch(() => {}); }, [docId]); // eslint-disable-line react-hooks/exhaustive-deps

  async function patch(body: Record<string, unknown>) {
    setErr(null);
    try { await api(`/api/documents/${docId}`, { method: "PATCH", body }); setNotice("Saved"); load(); } catch (e) { setErr(errorText(e)); }
  }
  async function post(path: string, done: string) {
    setErr(null); setNotice(null);
    try { await api(`/api/documents/${docId}/${path}`, { method: "POST" }); setNotice(done); load(); } catch (e) { setErr(errorText(e)); }
  }
  async function download(versionId: string) {
    try { const r = await api<{ url: string }>(`/api/document-versions/${versionId}/link`); window.location.href = r.url; } catch (e) { setErr(errorText(e)); }
  }
  async function replace(files: FileList | null) {
    if (!files?.[0]) return;
    const form = new FormData(); form.append("file", files[0]);
    try { await apiUpload(`/api/documents/${docId}/versions`, form); setNotice("New version uploaded and read"); load(); } catch (e) { setErr(errorText(e)); }
  }

  if (!d) return err ? <Alert kind="error">{err}</Alert> : <Loading />;
  const ex = d.extraction;
  const v = d.current_version;
  const pending = ex?.fields.filter((f) => f.status === "pending").length ?? 0;
  return (
    <div className="space-y-6">
      <div>
        <Link href={`/app/churches/${id}/documents`} className="text-sm text-accent-700 underline">Back to documents</Link>
        <h1 className="h1 mt-2">{d.name}</h1>
        <p className="text-sm text-slate-700">{v?.original_filename} · version {v?.version_no} · {d.category_label}{d.archived && " · Archived"}</p>
      </div>
      {err && <Alert kind="error">{err}</Alert>}
      {notice && <Alert kind="success">{notice}</Alert>}
      {v?.processing_status === "failed" && <Alert kind="error">This file could not be read: {v.processing_error}. You can still keep it here, or upload a clearer copy as a new version.</Alert>}
      {v && ["queued", "processing"].includes(v.processing_status) && <Alert>This file is waiting to be read. Refresh the page in a minute.</Alert>}

      <div className="grid items-start gap-6 xl:grid-cols-2">
        <section aria-labelledby="orig" className="card space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h2 id="orig" className="h2">Original document</h2>
            <div role="tablist" className="flex gap-1">
              {v?.previewable && <button role="tab" aria-selected={tab === "original"} className={tab === "original" ? "btn-primary" : "btn-ghost"} onClick={() => setTab("original")}>File</button>}
              <button role="tab" aria-selected={tab === "text"} className={tab === "text" ? "btn-primary" : "btn-ghost"} onClick={() => setTab("text")}>Text read</button>
            </div>
          </div>
          {tab === "original" && preview && (v?.extension === "pdf"
            ? <div className="max-h-[70vh] space-y-3 overflow-auto">{Array.from({ length: Math.min(v.page_count ?? 1, 20) }, (_, i) => (
                // eslint-disable-next-line @next/next/no-img-element
                <img key={i} src={`${preview}?page=${i + 1}`} alt={`Page ${i + 1} of ${d.name}`} className="w-full rounded border border-navy-100" />))}
                {(v.page_count ?? 0) > 20 && <p className="hint">Showing the first 20 pages. Download the file to see the rest.</p>}</div>
            : v?.extension === "txt" ? <iframe title={`Preview of ${d.name}`} src={preview} className="h-[70vh] w-full rounded border border-navy-100 bg-white" />
            // eslint-disable-next-line @next/next/no-img-element
            : <img src={preview} alt={`Scan of ${d.name}`} className="max-h-[70vh] w-full rounded border border-navy-100 object-contain" />)}
          {tab === "text" && (
            <div className="max-h-[70vh] space-y-4 overflow-auto">
              {pages?.pages.map((p) => (
                <div key={p.page}><h3 className="text-xs font-semibold uppercase text-slate-600">Page {p.page}{p.ocr && " (read from the scan)"}</h3><pre className="mt-1 whitespace-pre-wrap rounded bg-navy-50 p-3 font-sans text-xs">{p.text || "(no text found)"}</pre></div>
              ))}
              {!pages?.pages.length && <p className="text-sm text-slate-700">No text has been read from this file.</p>}
            </div>
          )}
          {v?.is_scanned_image && <p className="hint">This was read from a scan or photo{v.ocr_confidence != null && `, with ${Math.round(v.ocr_confidence * 100)}% reading confidence`}. Check the values carefully.</p>}
          <p className="hint">Security scan: {v?.scan_status === "clean" ? "passed" : v?.scan_status} ({v?.scan_engine}).</p>
        </section>

        <section aria-labelledby="found" className="space-y-4">
          <div className="card space-y-2">
            <h2 id="found" className="h2">What we found</h2>
            {ex ? (<>
              <p className="text-sm">This looks like a <strong>{ex.detected_type_label.toLowerCase()}</strong> <Confidence value={ex.classification_confidence} />.</p>
              <p className="text-xs text-slate-700">{ex.classification_reason}</p>
              <p className="text-xs text-slate-600">Read by {ex.provider === "rules" ? "SanctumSure's built-in rules" : `AI (${ex.model}) plus built-in rules`}.</p>
              {meta && d.can_upload && (
                <div className="grid gap-3 pt-2 sm:grid-cols-2">
                  <Field id="dtype" label="Document type"><select id="dtype" className="input" value={d.document_type ?? ""} onChange={(e) => patch({ document_type: e.target.value || null })}><option value="">Use the suggestion ({ex.detected_type_label})</option>{Object.entries(meta.types).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
                  <Field id="dcat" label="Category"><select id="dcat" className="input" value={d.category} onChange={(e) => patch({ category: e.target.value })}>{Object.entries(meta.categories).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
                  <Field id="dexp" label="Expiry or review date" hint="We will remind you before it passes."><input id="dexp" type="date" className="input" defaultValue={d.expiry_date ?? ""} onBlur={(e) => e.target.value !== (d.expiry_date ?? "") && patch({ expiry_date: e.target.value || null })} /></Field>
                  <Field id="dfy" label="Financial year"><input id="dfy" className="input" maxLength={20} defaultValue={d.financial_year ?? ""} onBlur={(e) => e.target.value !== (d.financial_year ?? "") && patch({ financial_year: e.target.value || null })} /></Field>
                </div>
              )}
            </>) : <p className="text-sm text-slate-700">Nothing has been read from this file yet.</p>}
          </div>

          {ex && ex.issues.length > 0 && <Alert kind="warning"><strong>Things to follow up:</strong><ul className="ml-5 list-disc">{ex.issues.map((i, n) => <li key={n}>{i}</li>)}</ul></Alert>}

          {ex && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="h2">Check each value against the original</h2>
                <StatusBadge light={pending ? "amber" : "green"} text={pending ? `${pending} still to check` : "All checked"} />
              </div>
              {!d.can_review && <Alert>You can view these values but not confirm them.</Alert>}
              <ul className="space-y-3">{ex.fields.map((f) => <FieldCard key={f.id} f={f} canReview={d.can_review} onChange={load} />)}</ul>
              {ex.fields.length === 0 && <p className="text-sm text-slate-700">No specific values were found. You can still mark the document as checked.</p>}
            </div>
          )}

          {d.can_review && (
            <div className="card flex flex-wrap items-center gap-3">
              <StatusBadge light={d.review_status === "verified" ? "green" : "amber"} text={d.review_status === "verified" ? "Document verified" : "Not yet verified"} />
              {d.review_status !== "verified" && <button className="btn-accent" disabled={pending > 0} onClick={() => post("mark-verified", "Document marked as checked and verified")}>Mark document as verified</button>}
              <button className="btn-ghost" onClick={() => post("reprocess", "Read again")}>Read again</button>
              {pending > 0 && <span className="text-xs text-slate-600">Check every value first.</span>}
            </div>
          )}
        </section>
      </div>

      <section aria-labelledby="vers" className="card space-y-3">
        <h2 id="vers" className="h2">Versions</h2>
        <ul className="divide-y divide-navy-100 text-sm">
          {d.versions.map((x) => (
            <li key={x.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span>Version {x.version_no}: {x.original_filename} ({Math.ceil(x.size_bytes / 1024)} KB, {new Date(x.created_at).toLocaleString("en-GB")}){x.source_archive && `, from ${x.source_archive}`}</span>
              <button className="btn-ghost" onClick={() => download(x.id)}>Download</button>
            </li>
          ))}
        </ul>
        {d.can_upload && (
          <div className="flex flex-wrap items-center gap-3">
            <label htmlFor="replace" className="btn-ghost cursor-pointer">Upload a new version</label>
            <input id="replace" type="file" className="sr-only" onChange={(e) => replace(e.target.files)} />
            {meta && <select aria-label="Who can see it" className="input w-auto" value={d.confidentiality} onChange={(e) => patch({ confidentiality: e.target.value })}>{meta.confidentiality.map((c) => <option key={c} value={c}>{c[0].toUpperCase() + c.slice(1)}</option>)}</select>}
            <button className="btn-ghost" onClick={() => fetchArchive(d.archived)}>{d.archived ? "Restore from archive" : "Archive"}</button>
          </div>
        )}
      </section>
    </div>
  );

  async function fetchArchive(archived: boolean) {
    setErr(null);
    try { await api(`/api/documents/${docId}/archive`, { method: "POST", params: archived ? { restore: "true" } : undefined }); setNotice(archived ? "Restored" : "Archived"); load(); } catch (e) { setErr(errorText(e)); }
  }
}
