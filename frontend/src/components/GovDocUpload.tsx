"use client";
import Link from "next/link";
import { useState } from "react";
import { Alert } from "@/components/ui";
import { apiUpload, errorText } from "@/lib/api";

type Result = { filename: string; ok: boolean; message: string; document_id: string | null };

/** Onboarding step 9: upload the governing document straight from the wizard. */
export function GovDocUpload({ churchId }: { churchId: string }) {
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<Result[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  async function send(files: FileList | null) {
    if (!files?.length) return;
    setBusy(true); setErr(null);
    const form = new FormData();
    Array.from(files).forEach((f) => form.append("files", f));
    form.append("category", "legal_constitutional");
    try { setRes((await apiUpload<{ results: Result[] }>(`/api/churches/${churchId}/documents`, form)).results); }
    catch (e) { setErr(errorText(e)); }
    finally { setBusy(false); }
  }
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-700">Upload your constitution, trust deed or other governing document. A photo or scan is fine. We will read it and ask you to check what we found. You can add accounts, minutes and policies later on the Documents page, or continue without uploading.</p>
      <label htmlFor="govdoc" className="btn-accent cursor-pointer">{busy ? "Uploading and reading…" : "Choose files"}</label>
      <input id="govdoc" type="file" multiple className="sr-only" disabled={busy} onChange={(e) => send(e.target.files)}
        accept=".pdf,.doc,.docx,.rtf,.txt,.odt,.jpg,.jpeg,.png,.tif,.tiff,.heic,.zip" />
      {err && <Alert kind="error">{err}</Alert>}
      {res && <ul className="space-y-1 text-sm" aria-live="polite">{res.map((r, i) => (
        <li key={i} className={r.ok ? "text-emerald-800" : "text-red-800"}><strong>{r.ok ? "Accepted" : "Not accepted"}:</strong> {r.filename}. {r.message}.
          {r.document_id && <> <Link className="underline" href={`/app/churches/${churchId}/documents/${r.document_id}`} target="_blank">Check what was found (opens in a new tab)</Link></>}</li>))}</ul>}
    </div>
  );
}
