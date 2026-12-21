"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Alert, Loading, StatusBadge } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useChurchId } from "@/lib/useChurchId";

type Flag = { id: string; status: "open" | "reviewed"; workflow_labels: string[]; source_title: string; source_url: string; explanation: string | null; publication_date: string | null; effective_date: string | null; review_note: string | null; reviewed_at: string | null; created_at: string };
const fmt = (d: string | null) => (d ? new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }) : "not known");

function FlagCard({ f, cid, reload }: { f: Flag; cid: string; reload: () => void }) {
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  return (
    <li className="card space-y-2">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h2 className="font-semibold"><a className="underline" href={f.source_url} target="_blank" rel="noopener noreferrer">{f.source_title}</a></h2>
        <StatusBadge light={f.status === "open" ? "amber" : "green"} text={f.status === "open" ? "To check" : "Checked"} />
      </div>
      {f.explanation && <p className="text-sm">{f.explanation}</p>}
      <p className="text-xs text-slate-600">Published {fmt(f.publication_date)} · takes effect {fmt(f.effective_date)} · areas to check: {f.workflow_labels.join(", ")}</p>
      {f.status === "reviewed" ? <p className="text-sm"><span className="font-medium">Checked {fmt(f.reviewed_at)}:</span> {f.review_note}</p> : (
        <div className="space-y-2">
          <label className="label" htmlFor={`n-${f.id}`}>What did you check or change?</label>
          <textarea id={`n-${f.id}`} className="input" value={note} onChange={(e) => setNote(e.target.value)} />
          {err && <Alert kind="error">{err}</Alert>}
          <button className="btn-primary" disabled={note.trim().length < 5} onClick={async () => { setErr(null); try { await api(`/api/churches/${cid}/regulatory-flags/${f.id}/reviewed`, { body: { note } }); reload(); } catch (e) { setErr(errorText(e)); } }}>Mark as checked</button>
        </div>
      )}
    </li>
  );
}

export default function ChurchRegulatory() {
  const id = useChurchId();
  const [flags, setFlags] = useState<Flag[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = () => api<Flag[]>(`/api/churches/${id}/regulatory-flags`).then(setFlags).catch((e) => setErr(errorText(e)));
  useEffect(() => { load(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (err) return <Alert kind="error">{err}</Alert>;
  if (!flags) return <Loading />;
  return (
    <div className="max-w-3xl space-y-4">
      <h1 className="h1">Guidance updates to check</h1>
      <p className="text-sm text-slate-700">When official guidance or law changes in a way that could affect your records, SanctumSure&apos;s regulatory team explains the change here. Check the areas listed and record what you did. Questions? <Link className="underline" href="/app/assistant">Ask about charity rules</Link>.</p>
      {flags.length === 0 ? <p className="text-sm">There are no updates for your church to check.</p> : <ul className="space-y-3">{flags.map((f) => <FlagCard key={f.id} f={f} cid={id} reload={load} />)}</ul>}
    </div>
  );
}
