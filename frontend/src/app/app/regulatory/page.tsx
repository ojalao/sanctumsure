"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Alert, Loading } from "@/components/ui";
import { api, errorText } from "@/lib/api";

type Src = { id: string; key: string; title: string; publisher: string; url: string; monitor_method: string; workflow_labels: string[]; last_checked_at: string | null; last_check_status: string | null; last_check_error: string | null; reviewed_at: string | null; chunks: number; pending_updates: number };
type Upd = { id: string; source: { id: string; title: string; url: string; key: string }; detected_by: string; publication_date: string | null; effective_date: string | null; publisher_note: string | null; diff_excerpt: string | null; explanation: string | null; affected_workflows: string[]; workflow_labels: string[]; affected_rule_keys: string[]; affected_church_count: number | null; status: string; reviewed_at: string | null; churches_notified_at: string | null; created_at: string; rule_proposals: { id: string; key: string; version: number; status: string }[] };
type Rule = { key: string; value: unknown; description: string; classification: string; citation_title: string; citation_url: string; verification_note: string | null };
type RS = { id: string; key: string; version: number; title: string; effective_from: string; effective_to: string | null; status: string; rules: Rule[] };

const WORKFLOWS: Record<string, string> = { eligibility: "Registration eligibility", registration: "Registration application", trustees: "Trustees", annual_compliance: "Annual compliance", accounts: "Accounts", governance: "Governance", safeguarding: "Safeguarding", serious_incidents: "Serious incidents", data_protection: "Data protection" };
const PUBLISHER: Record<string, string> = { charity_commission: "Charity Commission", gov_uk: "GOV.UK", legislation_gov_uk: "legislation.gov.uk", ico: "ICO", hmrc: "HMRC", denomination: "Denomination" };
const CHECK: Record<string, string> = { unchanged: "No change", changed: "Changed", baseline: "First snapshot taken", error: "Check failed" };
const fmt = (d: string | null) => (d ? new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "Never");

function ProposeRule({ u, onDone }: { u: Upd; onDone: () => void }) {
  const [sets, setSets] = useState<RS[] | null>(null);
  const [key, setKey] = useState(u.affected_rule_keys[0] ?? "");
  const [vals, setVals] = useState<Record<string, string>>({});
  const [from, setFrom] = useState(u.effective_date ?? "");
  const [summary, setSummary] = useState(u.explanation ?? "");
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api<RS[]>("/api/rules").then(setSets); }, []);
  const base = sets?.filter((s) => s.key === key && s.status === "active").sort((a, b) => b.effective_from.localeCompare(a.effective_from) || b.version - a.version)[0];
  useEffect(() => { if (base) setVals(Object.fromEntries(base.rules.map((r) => [r.key, JSON.stringify(r.value)]))); }, [base?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!u.affected_rule_keys.length) return <p className="text-sm text-slate-700">This source isn&apos;t linked to any rule set.</p>;
  if (!sets) return <Loading />;
  const submit = async () => {
    setErr(null);
    try {
      if (!base) throw new Error("No active version of this rule set to start from");
      const rules = base.rules.map((r) => ({ ...r, value: JSON.parse(vals[r.key]) }));
      await api("/api/rules/proposals", { body: { key, title: base.title, effective_from: from, change_summary: summary, rules, source_update_id: u.id } });
      onDone();
    } catch (e) { setErr(e instanceof SyntaxError ? "Each value must be valid JSON, for example 40000, true or \"text\"" : errorText(e)); }
  };
  return (
    <div className="space-y-3 rounded-md border border-navy-100 p-3">
      <p className="text-sm text-slate-700">This creates a new version for approval. It changes nothing until a <strong>different</strong> regulatory administrator approves it on the Regulatory rules page.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <div><label className="label" htmlFor={`rk-${u.id}`}>Rule set</label><select id={`rk-${u.id}`} className="input" value={key} onChange={(e) => setKey(e.target.value)}>{u.affected_rule_keys.map((k) => <option key={k}>{k}</option>)}</select></div>
        <div><label className="label" htmlFor={`rf-${u.id}`}>New version applies from</label><input id={`rf-${u.id}`} type="date" className="input" value={from} onChange={(e) => setFrom(e.target.value)} /></div>
      </div>
      {base && <p className="text-xs text-slate-600">Starting from v{base.version} ({base.title}, from {base.effective_from}).</p>}
      {base?.rules.map((r) => (
        <div key={r.key} className="grid gap-1 sm:grid-cols-3 sm:items-center">
          <label htmlFor={`rv-${u.id}-${r.key}`} className="text-sm sm:col-span-2">{r.description}</label>
          <input id={`rv-${u.id}-${r.key}`} className="input font-mono text-xs" value={vals[r.key] ?? ""} onChange={(e) => setVals({ ...vals, [r.key]: e.target.value })} />
        </div>
      ))}
      <div><label className="label" htmlFor={`rs-${u.id}`}>What changes and why</label><textarea id={`rs-${u.id}`} className="input" value={summary} onChange={(e) => setSummary(e.target.value)} /></div>
      {err && <Alert kind="error">{err}</Alert>}
      <button className="btn-primary" onClick={submit} disabled={!from || summary.length < 10}>Propose this version</button>
    </div>
  );
}

function UpdateCard({ u, reload }: { u: Upd; reload: () => void }) {
  const [expl, setExpl] = useState(u.explanation ?? "");
  const [eff, setEff] = useState(u.effective_date ?? "");
  const [wf, setWf] = useState<string[]>(u.affected_workflows);
  const [propose, setPropose] = useState(false);
  const [msg, setMsg] = useState<{ kind: "error" | "success"; text: string } | null>(null);
  const locked = !!u.churches_notified_at;
  const save = async (status?: string) => {
    setMsg(null);
    try { await api(`/api/regulatory/updates/${u.id}`, { method: "PATCH", body: { explanation: expl, effective_date: eff || null, affected_workflows: wf, ...(status ? { status } : {}) } }); reload(); }
    catch (e) { setMsg({ kind: "error", text: errorText(e) }); }
  };
  const notify = async () => {
    setMsg(null);
    try { const r = await api<{ flagged: number; affected: number }>(`/api/regulatory/updates/${u.id}/notify-churches`, { method: "POST" }); setMsg({ kind: "success", text: `${r.flagged} church${r.flagged === 1 ? "" : "es"} asked to check their records.` }); reload(); }
    catch (e) { setMsg({ kind: "error", text: errorText(e) }); }
  };
  return (
    <li className="card space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="font-semibold"><a className="underline" href={u.source.url} target="_blank" rel="noopener noreferrer">{u.source.title}</a></h3>
          <p className="text-xs text-slate-600">{u.detected_by === "monitor" ? "Found by the monitor" : "Recorded by a person"} {fmt(u.created_at)} · published {fmt(u.publication_date)} · {u.affected_church_count ?? "?"} churches may be affected</p>
        </div>
        <span className="rounded bg-navy-50 px-2 py-0.5 text-xs font-semibold">{u.status === "new" ? "To review" : u.status === "reviewed" ? (locked ? "Churches told" : "Reviewed") : "Dismissed"}</span>
      </div>
      {u.publisher_note && <p className="text-sm"><span className="font-medium">Publisher&apos;s change note:</span> {u.publisher_note}</p>}
      {u.diff_excerpt && <details><summary className="cursor-pointer text-sm font-medium">What changed on the page</summary><pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap rounded bg-slate-50 p-2 text-xs">{u.diff_excerpt}</pre></details>}
      <div><label className="label" htmlFor={`ex-${u.id}`}>Explanation for churches</label><textarea id={`ex-${u.id}`} className="input" value={expl} disabled={locked} onChange={(e) => setExpl(e.target.value)} aria-describedby={`ex-${u.id}-h`} /><p id={`ex-${u.id}-h`} className="hint">Plain English: what changed, and what churches should check. Needed before you can mark it reviewed or dismiss it.</p></div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div><label className="label" htmlFor={`ef-${u.id}`}>Effective date (if known)</label><input id={`ef-${u.id}`} type="date" className="input" value={eff} disabled={locked} onChange={(e) => setEff(e.target.value)} /></div>
        <fieldset><legend className="label">Areas affected</legend><div className="flex flex-wrap gap-x-4 gap-y-1">{Object.entries(WORKFLOWS).map(([k, l]) => <label key={k} className="flex items-center gap-1 text-sm"><input type="checkbox" disabled={locked} checked={wf.includes(k)} onChange={(e) => setWf(e.target.checked ? [...wf, k] : wf.filter((x) => x !== k))} />{l}</label>)}</div></fieldset>
      </div>
      {u.rule_proposals.length > 0 && <p className="text-sm">Rule changes: {u.rule_proposals.map((p) => `${p.key} v${p.version} (${p.status.replace("_", " ")})`).join(", ")} · <Link className="underline" href="/app/rules">Regulatory rules</Link></p>}
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      {locked && <p className="text-sm font-medium text-emerald-800">{u.affected_church_count} church{u.affected_church_count === 1 ? " was" : "es were"} asked to check their records on {fmt(u.churches_notified_at)}.</p>}
      {!locked && (
        <div className="flex flex-wrap gap-2">
          <button className="btn-ghost" onClick={() => save()}>Save</button>
          {u.status !== "reviewed" && <button className="btn-primary" onClick={() => save("reviewed")}>Mark reviewed</button>}
          {u.status === "new" && <button className="btn-ghost" onClick={() => save("dismissed")}>Dismiss (no impact)</button>}
          {u.status === "reviewed" && <button className="btn-accent" onClick={notify}>Ask affected churches to check</button>}
          <button className="btn-ghost" aria-expanded={propose} onClick={() => setPropose(!propose)}>Propose a rule change</button>
        </div>
      )}
      {propose && !locked && <ProposeRule u={u} onDone={() => { setPropose(false); reload(); }} />}
    </li>
  );
}

export default function Regulatory() {
  const [srcs, setSrcs] = useState<Src[] | null>(null);
  const [ups, setUps] = useState<Upd[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [checked, setChecked] = useState<string | null>(null);
  const load = async () => {
    try { const [s, u] = await Promise.all([api<Src[]>("/api/regulatory/sources"), api<Upd[]>("/api/regulatory/updates")]); setSrcs(s); setUps(u); }
    catch (e) { setErr(errorText(e)); }
  };
  useEffect(() => { load(); }, []);
  const checkAll = async () => {
    setBusy(true); setChecked(null);
    try { const c = await api<Record<string, number>>("/api/regulatory/check-all", { method: "POST" }); setChecked(Object.entries(c).map(([k, n]) => `${n} ${CHECK[k]?.toLowerCase() ?? k}`).join(", ") || "Nothing to check"); await load(); }
    catch (e) { setErr(errorText(e)); } finally { setBusy(false); }
  };
  if (err) return <Alert kind="error">{err}</Alert>;
  if (!srcs || !ups) return <Loading />;
  const open = ups.filter((u) => u.status === "new" || (u.status === "reviewed" && !u.churches_notified_at));
  const done = ups.filter((u) => !open.includes(u));
  return (
    <div className="space-y-6">
      <div>
        <h1 className="h1">Regulatory updates</h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-700">GOV.UK sources are checked for changes automatically. A change is only a prompt: a regulatory administrator explains it, decides whether churches should check their records, and proposes any rule change, which a second administrator must approve. Nothing here changes a rule by itself.</p>
      </div>
      <section aria-labelledby="todo" className="space-y-3">
        <h2 id="todo" className="h2">To deal with ({open.length})</h2>
        {open.length === 0 ? <p className="text-sm text-slate-700">Nothing waiting.</p> : <ul className="space-y-3">{open.map((u) => <UpdateCard key={u.id} u={u} reload={load} />)}</ul>}
      </section>
      <section aria-labelledby="srcs" className="card">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="srcs" className="h2">Sources ({srcs.length})</h2>
          <button className="btn-ghost" onClick={checkAll} disabled={busy}>{busy ? "Checking…" : "Check GOV.UK sources now"}</button>
        </div>
        {checked && <p className="mt-2 text-sm" role="status">Checked: {checked}.</p>}
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead><tr><th className="py-1 pr-2">Source</th><th className="pr-2">Checked</th><th className="pr-2">Result</th><th className="pr-2">Entries</th><th>Last reviewed</th></tr></thead>
            <tbody>
              {srcs.map((s) => (
                <tr key={s.id} className="border-t border-navy-100 align-top">
                  <td className="py-2 pr-2"><Link className="font-medium underline" href={`/app/regulatory/sources/${s.id}`}>{s.title}</Link><p className="text-xs text-slate-600">{PUBLISHER[s.publisher] ?? s.publisher} · {s.workflow_labels.join(", ")}</p></td>
                  <td className="pr-2">{s.monitor_method === "manual" ? "By hand" : fmt(s.last_checked_at)}</td>
                  <td className="pr-2">{s.pending_updates > 0 ? <span className="font-semibold text-amber-800">{s.pending_updates} to review</span> : s.last_check_status ? CHECK[s.last_check_status] : "—"}{s.last_check_error && <p className="text-xs text-red-800">{s.last_check_error}</p>}</td>
                  <td className="pr-2">{s.chunks}</td>
                  <td>{fmt(s.reviewed_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      {done.length > 0 && (
        <section aria-labelledby="hist" className="space-y-3">
          <h2 id="hist" className="h2">Earlier updates</h2>
          <ul className="space-y-3">{done.map((u) => <UpdateCard key={u.id} u={u} reload={load} />)}</ul>
        </section>
      )}
    </div>
  );
}
