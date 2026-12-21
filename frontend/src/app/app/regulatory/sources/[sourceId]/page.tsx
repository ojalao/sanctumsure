"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Alert, Loading } from "@/components/ui";
import { api, errorText } from "@/lib/api";

type Entry = { id: string; key: string; version: number; heading: string; body: string; classification: string; classification_label: string; anchor_url: string | null; verified_on: string; superseded_at: string | null };
type Source = { id: string; title: string; url: string; monitor_method: string; last_checked_at: string | null; last_check_status: string | null; reviewed_at: string | null; pending_updates: number; entries: Entry[]; history: Entry[]; versions: { id: string; fetched_at: string; publisher_updated_at: string | null; change_note: string | null; hash: string }[] };
const CLASSES: Record<string, string> = { legal_requirement: "Legal requirement", commission_guidance: "Charity Commission guidance", denominational_requirement: "Denominational requirement", good_practice: "Good practice", platform_option: "SanctumSure setting" };
const fmt = (d: string | null) => (d ? new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "Never");

function EntryForm({ initial, onSave, onCancel, withKey }: { initial?: Entry; withKey?: boolean; onSave: (b: Record<string, unknown>) => Promise<void>; onCancel: () => void }) {
  const [b, setB] = useState({ key: "", heading: initial?.heading ?? "", body: initial?.body ?? "", classification: initial?.classification ?? "commission_guidance", anchor_url: initial?.anchor_url ?? "" });
  const [err, setErr] = useState<string | null>(null);
  const id = initial?.id ?? "new";
  return (
    <div className="space-y-2 rounded-md border border-navy-100 p-3">
      {withKey && <div><label className="label" htmlFor={`k-${id}`}>Short key</label><input id={`k-${id}`} className="input" value={b.key} onChange={(e) => setB({ ...b, key: e.target.value })} /><p className="hint">Lower case letters, numbers and underscores, for example ar_late_filing.</p></div>}
      <div><label className="label" htmlFor={`h-${id}`}>Heading</label><input id={`h-${id}`} className="input" value={b.heading} onChange={(e) => setB({ ...b, heading: e.target.value })} /></div>
      <div><label className="label" htmlFor={`b-${id}`}>Summary</label><textarea id={`b-${id}`} className="input min-h-28" value={b.body} onChange={(e) => setB({ ...b, body: e.target.value })} /><p className="hint">Summarise only what the official source says. Don&apos;t add advice of your own.</p></div>
      <div className="grid gap-2 sm:grid-cols-2">
        <div><label className="label" htmlFor={`c-${id}`}>Type</label><select id={`c-${id}`} className="input" value={b.classification} onChange={(e) => setB({ ...b, classification: e.target.value })}>{Object.entries(CLASSES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
        <div><label className="label" htmlFor={`a-${id}`}>Link to the exact section (optional)</label><input id={`a-${id}`} className="input" value={b.anchor_url} onChange={(e) => setB({ ...b, anchor_url: e.target.value })} /></div>
      </div>
      {err && <Alert kind="error">{err}</Alert>}
      <div className="flex gap-2">
        <button className="btn-primary" onClick={async () => { setErr(null); try { await onSave({ ...b, key: withKey ? b.key : undefined, anchor_url: b.anchor_url || null }); } catch (e) { setErr(errorText(e)); } }}>Save</button>
        <button className="btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}

export default function SourcePage() {
  const { sourceId } = useParams<{ sourceId: string }>();
  const [s, setS] = useState<Source | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const load = () => api<Source>(`/api/regulatory/sources/${sourceId}`).then(setS).catch((e) => setErr(errorText(e)));
  useEffect(() => { load(); }, [sourceId]); // eslint-disable-line react-hooks/exhaustive-deps
  if (err) return <Alert kind="error">{err}</Alert>;
  if (!s) return <Loading />;
  const act = async (fn: () => Promise<unknown>, ok: string) => { setMsg(null); setErr(null); try { await fn(); setMsg(ok); setEditing(null); load(); } catch (e) { setMsg(errorText(e)); } };
  return (
    <div className="max-w-4xl space-y-5">
      <p className="text-sm"><Link className="underline" href="/app/regulatory">Regulatory updates</Link></p>
      <div>
        <h1 className="h1">{s.title}</h1>
        <p className="mt-1 text-sm"><a className="text-accent-700 underline" href={s.url} target="_blank" rel="noopener noreferrer">Open the official page</a> · {s.monitor_method === "manual" ? "Checked by hand" : `Last checked ${fmt(s.last_checked_at)}`} · Summaries last reviewed {fmt(s.reviewed_at)}</p>
      </div>
      {msg && <Alert kind="info">{msg}</Alert>}
      {s.pending_updates > 0 && <Alert kind="warning">This source has {s.pending_updates} change{s.pending_updates > 1 ? "s" : ""} waiting for review. The assistant warns people that its summary may be out of date until then.</Alert>}
      <div className="flex flex-wrap gap-2">
        {s.monitor_method !== "manual" && <button className="btn-ghost" onClick={() => act(() => api(`/api/regulatory/sources/${s.id}/check`, { method: "POST" }), "Checked for changes.")}>Check for changes now</button>}
        <button className="btn-ghost" onClick={() => act(() => api(`/api/regulatory/sources/${s.id}/reviewed`, { method: "POST" }), "Marked as reviewed: the summaries match the official page.")}>Confirm summaries match the official page</button>
        <button className="btn-ghost" onClick={() => setEditing("new")}>Add an entry</button>
      </div>
      {editing === "new" && <EntryForm withKey onCancel={() => setEditing(null)} onSave={(b) => act(() => api(`/api/regulatory/sources/${s.id}/entries`, { body: b }), "Entry added.")} />}
      <section aria-labelledby="entries" className="space-y-3">
        <h2 id="entries" className="h2">Knowledge entries ({s.entries.length})</h2>
        {s.entries.map((e) => (
          <article key={e.id} className="card space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold">{e.heading}</h3><span className="rounded bg-navy-50 px-1.5 py-0.5 text-xs">{e.classification_label}</span></div>
            <p className="text-sm">{e.body}</p>
            <p className="text-xs text-slate-600">Version {e.version} · checked {fmt(e.verified_on)}</p>
            {editing === e.id ? <EntryForm initial={e} onCancel={() => setEditing(null)} onSave={(b) => act(() => api(`/api/regulatory/entries/${e.id}/revise`, { body: b }), "New version saved. The old wording is kept in the history.")} />
              : <div className="flex gap-3 text-sm"><button className="underline" onClick={() => setEditing(e.id)}>Correct this entry</button><button className="underline" onClick={() => act(() => api(`/api/regulatory/entries/${e.id}/retire`, { method: "POST" }), "Entry withdrawn. It stays in the history.")}>Withdraw</button></div>}
          </article>
        ))}
      </section>
      {s.history.length > 0 && (
        <details className="card"><summary className="cursor-pointer font-semibold">Earlier wording ({s.history.length})</summary>
          <ul className="mt-2 space-y-2 text-sm">{s.history.map((e) => <li key={e.id}><span className="font-medium">{e.heading}</span> (v{e.version}, replaced {fmt(e.superseded_at)}): {e.body}</li>)}</ul>
        </details>
      )}
      {s.versions.length > 0 && (
        <details className="card"><summary className="cursor-pointer font-semibold">Snapshots of the official page ({s.versions.length})</summary>
          <ul className="mt-2 space-y-1 text-sm">{s.versions.map((v) => <li key={v.id}>{fmt(v.fetched_at)}: publisher date {fmt(v.publisher_updated_at)}{v.change_note ? `, "${v.change_note}"` : ""} <span className="font-mono text-xs text-slate-600">{v.hash}</span></li>)}</ul>
        </details>
      )}
    </div>
  );
}
