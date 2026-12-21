"use client";
import { useEffect, useState } from "react";
import { ClassTag, DocPicker, fmtDate } from "@/components/compliance";
import { Alert, Field, Loading, StatusBadge } from "@/components/ui";
import { api, downloadBlob, errorText } from "@/lib/api";
import type { Light } from "@/lib/types";
import { useChurchId } from "@/lib/useChurchId";

type PolicyType = { key: string; label: string; classification: string; basis: string; source: string | null; has_template: boolean };
type Policy = { id: string; policy_type: string; type_label: string; classification: string; basis: string; source: string | null; title: string; status: string; state: string;
  adopted_on: string | null; last_reviewed_on: string | null; review_due: string | null; owner_name: string | null; from_template: string | null; document: { id: string; name: string } | null;
  reviews: { reviewed_on: string; outcome: string; notes: string | null }[] };
type Action = { id: string; text: string; due: string | null; done_on: string | null };
type SG = { lead_name: string | null; deputy_name: string | null; trustee_lead_id: string | null; policy_id: string | null; last_training_on: string | null; last_trustee_review_on: string | null; actions: Action[] };
type Risk = { id: string; title: string; category: string; likelihood: number; impact: number; score: number; level: string; controls: string | null; owner_name: string | null; review_due: string | null; status: string };
type Ins = { id: string; cover_type: string; insurer: string | null; starts_on: string | null; expires_on: string; days_to_expiry: number; state: string; notes: string | null; document: { id: string; name: string } | null };
type Incident = { id: string; became_aware_on: string; category: string; category_label: string; summary: string; status: string; reported_on: string | null; commission_reference: string | null; decision_reason: string | null };
type G = { policies: Policy[]; policy_types: PolicyType[]; template_notice: string; safeguarding: SG; risks: Risk[]; insurance: Ins[]; trustees: { id: string; name: string }[];
  incident_categories: Record<string, string>; incident_guidance: string; incidents: Incident[] | null; can: { edit: boolean; incidents: boolean; record_incidents: boolean } };

const STATE: Record<string, [Light, string]> = { current: ["green", "Up to date"], due_soon: ["amber", "Review due soon"], overdue: ["red", "Review overdue"], no_review_date: ["amber", "No review date"], draft: ["grey", "Draft"], retired: ["grey", "Retired"], expired: ["red", "Expired"] };
const LEVEL: Record<string, Light> = { high: "red", medium: "amber", low: "green" };
const INC: Record<string, [Light, string]> = { under_consideration: ["amber", "Trustees considering"], reported: ["green", "Reported to the Commission"], decided_not_reportable: ["grey", "Trustees decided not reportable"] };

export default function Governance() {
  const id = useChurchId();
  const [g, setG] = useState<G | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const load = async () => { try { setG(await api<G>(`/api/churches/${id}/governance`)); } catch (e) { setErr(errorText(e)); } };
  useEffect(() => { load(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  async function run(fn: () => Promise<unknown>, ok?: string) {
    setErr(null); setMsg(null);
    try { await fn(); await load(); if (ok) setMsg(ok); return true; } catch (e) { setErr(errorText(e)); return false; }
  }
  if (!g) return err ? <Alert kind="error">{err}</Alert> : <Loading />;
  return (
    <div className="space-y-6">
      <div>
        <h1 className="h1">Governance and safeguarding</h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-700">Keep the church&apos;s policies, safeguarding oversight, serious incident decisions, risks and insurance in one place, with reminders before reviews and renewals are due. Each policy says whether it is a legal requirement, Commission guidance or good practice.</p>
      </div>
      {err && <Alert kind="error">{err}</Alert>}
      {msg && <Alert kind="success">{msg}</Alert>}
      <Policies g={g} churchId={id} run={run} />
      <Safeguarding g={g} churchId={id} run={run} />
      {g.can.incidents && <Incidents g={g} churchId={id} run={run} />}
      <Risks g={g} churchId={id} run={run} />
      <Insurance g={g} churchId={id} run={run} />
    </div>
  );
}

type P = { g: G; churchId: string; run: (fn: () => Promise<unknown>, ok?: string) => Promise<boolean> };

function Policies({ g, churchId, run }: P) {
  const [type, setType] = useState("");
  const [adopt, setAdopt] = useState<{ id: string; on: string; doc: string | null } | null>(null);
  const [review, setReview] = useState<{ id: string; on: string; outcome: string; notes: string; doc: string | null } | null>(null);
  const held = new Set(g.policies.filter((p) => p.status !== "retired").map((p) => p.policy_type));
  const missing = g.policy_types.filter((t) => t.key !== "other" && !held.has(t.key));
  return (
    <section aria-labelledby="pol-h" className="card space-y-3">
      <h2 id="pol-h" className="h2">Policies</h2>
      {g.policies.length === 0 && <p className="text-sm text-slate-700">No policies recorded yet.</p>}
      <ul className="divide-y divide-navy-50">
        {g.policies.map((p) => (
          <li key={p.id} className="space-y-1 py-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-medium">{p.title} <ClassTag c={p.classification} /></span>
              <StatusBadge light={(STATE[p.state] ?? ["grey"])[0]} text={(STATE[p.state] ?? ["grey", p.state])[1]} />
            </div>
            <p className="text-xs text-slate-600">{p.basis} {p.source && <a className="underline" href={p.source} target="_blank" rel="noopener noreferrer">Source</a>}</p>
            <p className="text-sm">{p.adopted_on ? `Adopted ${fmtDate(p.adopted_on)} · ` : ""}{p.last_reviewed_on ? `Last reviewed ${fmtDate(p.last_reviewed_on)} · ` : ""}{p.review_due ? `Next review ${fmtDate(p.review_due)}` : ""}{p.document ? ` · ${p.document.name}` : ""}</p>
            {g.can.edit && p.status !== "retired" && (
              <div className="flex flex-wrap gap-2 pt-1">
                {p.from_template && p.status === "draft" && <button className="btn-ghost" onClick={() => downloadBlob(`/api/churches/${churchId}/policy-templates/${p.from_template}.docx`, `example-template-${p.from_template}.docx`)}>Download example template</button>}
                {p.status === "draft" && <button className="btn-primary" onClick={() => setAdopt({ id: p.id, on: "", doc: p.document?.id ?? null })}>Record adoption</button>}
                {p.status === "adopted" && <button className="btn-ghost" onClick={() => setReview({ id: p.id, on: "", outcome: "no_change", notes: "", doc: null })}>Record a review</button>}
                <button className="btn-ghost" onClick={() => run(() => api(`/api/policies/${p.id}/retire`, { method: "POST" }), "Policy retired")}>Retire</button>
              </div>
            )}
            {adopt?.id === p.id && (
              <form className="grid gap-3 rounded-md border border-navy-100 p-3 sm:grid-cols-3" onSubmit={async (e) => { e.preventDefault(); if (await run(() => api(`/api/policies/${p.id}/adopt`, { body: { adopted_on: adopt.on, document_id: adopt.doc } }), "Adoption recorded")) setAdopt(null); }}>
                <Field id="ad-on" label="Date the trustees adopted it"><input id="ad-on" type="date" className="input" required value={adopt.on} onChange={(e) => setAdopt({ ...adopt, on: e.target.value })} /></Field>
                <DocPicker churchId={churchId} id="ad-doc" label="The final, completed policy" value={adopt.doc} onChange={(v) => setAdopt({ ...adopt, doc: v })} />
                <div className="flex items-end gap-2"><button className="btn-primary">Save</button><button type="button" className="btn-ghost" onClick={() => setAdopt(null)}>Cancel</button></div>
              </form>
            )}
            {review?.id === p.id && (
              <form className="grid gap-3 rounded-md border border-navy-100 p-3 sm:grid-cols-2" onSubmit={async (e) => { e.preventDefault(); if (await run(() => api(`/api/policies/${p.id}/reviews`, { body: { reviewed_on: review.on, outcome: review.outcome, notes: review.notes || null, document_id: review.doc } }), "Review recorded")) setReview(null); }}>
                <Field id="rv-on" label="Date reviewed"><input id="rv-on" type="date" className="input" required value={review.on} onChange={(e) => setReview({ ...review, on: e.target.value })} /></Field>
                <Field id="rv-out" label="Outcome"><select id="rv-out" className="input" value={review.outcome} onChange={(e) => setReview({ ...review, outcome: e.target.value })}><option value="no_change">Reviewed, no changes</option><option value="updated">Updated</option></select></Field>
                {review.outcome === "updated" && <DocPicker churchId={churchId} id="rv-doc" label="Updated policy" value={review.doc} onChange={(v) => setReview({ ...review, doc: v })} />}
                <Field id="rv-n" label="Notes (optional)"><input id="rv-n" className="input" value={review.notes} onChange={(e) => setReview({ ...review, notes: e.target.value })} /></Field>
                <div className="flex items-end gap-2"><button className="btn-primary">Save</button><button type="button" className="btn-ghost" onClick={() => setReview(null)}>Cancel</button></div>
              </form>
            )}
          </li>
        ))}
      </ul>
      {g.can.edit && (
        <div className="space-y-2 border-t border-navy-50 pt-3">
          <div className="flex flex-wrap items-end gap-3">
            <Field id="new-pol" label="Add a policy"><select id="new-pol" className="input" value={type} onChange={(e) => setType(e.target.value)}><option value="">Choose a type…</option>{g.policy_types.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}</select></Field>
            <button className="btn-primary" disabled={!type} onClick={() => run(() => api(`/api/churches/${churchId}/policies`, { body: { policy_type: type } }), "Policy added")}>Add (I have our own policy)</button>
            {g.policy_types.find((t) => t.key === type)?.has_template && <button className="btn-ghost" onClick={() => run(() => api(`/api/churches/${churchId}/policies`, { body: { policy_type: type, from_template: true } }), "Draft started from the example template. Download it, complete it, then upload the finished policy.")}>Start from an example template</button>}
          </div>
          <p className="text-xs text-slate-600">{g.template_notice}</p>
          {missing.length > 0 && <p className="text-sm text-slate-700">Not yet recorded: {missing.map((m) => m.label).join(", ")}.</p>}
        </div>
      )}
    </section>
  );
}

function Safeguarding({ g, churchId, run }: P) {
  const [f, setF] = useState(g.safeguarding);
  const [act, setAct] = useState({ text: "", due: "" });
  useEffect(() => setF(g.safeguarding), [g.safeguarding]);
  const sgPolicies = g.policies.filter((p) => p.policy_type === "safeguarding");
  return (
    <section aria-labelledby="sg-h" className="card space-y-3">
      <h2 id="sg-h" className="h2">Safeguarding oversight</h2>
      <Alert kind="info">Record oversight only: who leads, when the policy was reviewed and when training happened. Never record details of a case or anything that could identify a child, an adult at risk, or anyone involved. Follow your safeguarding policy and your denomination&apos;s procedures for actual concerns.</Alert>
      <form className="grid gap-3 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); run(() => api(`/api/churches/${churchId}/safeguarding`, { method: "PUT", body: { lead_name: f.lead_name || null, deputy_name: f.deputy_name || null, trustee_lead_id: f.trustee_lead_id || null, policy_id: f.policy_id || null, last_training_on: f.last_training_on || null, last_trustee_review_on: f.last_trustee_review_on || null } }), "Safeguarding oversight saved"); }}>
        <fieldset disabled={!g.can.edit} className="contents">
          <Field id="sg-lead" label="Safeguarding lead"><input id="sg-lead" className="input" value={f.lead_name ?? ""} onChange={(e) => setF({ ...f, lead_name: e.target.value })} /></Field>
          <Field id="sg-dep" label="Deputy"><input id="sg-dep" className="input" value={f.deputy_name ?? ""} onChange={(e) => setF({ ...f, deputy_name: e.target.value })} /></Field>
          <Field id="sg-tr" label="Trustee with oversight"><select id="sg-tr" className="input" value={f.trustee_lead_id ?? ""} onChange={(e) => setF({ ...f, trustee_lead_id: e.target.value })}><option value="">Not chosen</option>{g.trustees.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></Field>
          <Field id="sg-pol" label="Safeguarding policy"><select id="sg-pol" className="input" value={f.policy_id ?? ""} onChange={(e) => setF({ ...f, policy_id: e.target.value })}><option value="">Not chosen</option>{sgPolicies.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}</select></Field>
          <Field id="sg-trn" label="Lead's last safeguarding training"><input id="sg-trn" type="date" className="input" value={f.last_training_on ?? ""} onChange={(e) => setF({ ...f, last_training_on: e.target.value })} /></Field>
          <Field id="sg-rev" label="Last trustee review of safeguarding"><input id="sg-rev" type="date" className="input" value={f.last_trustee_review_on ?? ""} onChange={(e) => setF({ ...f, last_trustee_review_on: e.target.value })} /></Field>
          {g.can.edit && <div><button className="btn-primary">Save</button></div>}
        </fieldset>
      </form>
      <h3 className="font-semibold">Outstanding actions</h3>
      {g.safeguarding.actions.length === 0 ? <p className="text-sm text-slate-700">None recorded.</p> : (
        <ul className="text-sm">{g.safeguarding.actions.map((a) => (
          <li key={a.id} className="flex flex-wrap items-center gap-2 py-1">
            <span className={a.done_on ? "line-through text-slate-500" : ""}>{a.text}</span>{a.due && <span className="text-xs text-slate-600">due {fmtDate(a.due)}</span>}
            {a.done_on ? <span className="text-xs text-emerald-700">done {fmtDate(a.done_on)}</span> : g.can.edit && <button className="text-xs underline" onClick={() => run(() => api(`/api/churches/${churchId}/safeguarding/actions/${a.id}/done`, { method: "POST" }), "Action completed")}>Mark done</button>}
          </li>))}</ul>
      )}
      {g.can.edit && (
        <form className="flex flex-wrap items-end gap-3" onSubmit={async (e) => { e.preventDefault(); if (await run(() => api(`/api/churches/${churchId}/safeguarding/actions`, { body: { text: act.text, due: act.due || null } }), "Action added")) setAct({ text: "", due: "" }); }}>
          <div className="min-w-64 flex-1"><Field id="sg-act" label="New action" hint="For example: book refresher training for the youth team. No names or case details."><input id="sg-act" className="input" required value={act.text} onChange={(e) => setAct({ ...act, text: e.target.value })} /></Field></div>
          <Field id="sg-due" label="Due"><input id="sg-due" type="date" className="input" value={act.due} onChange={(e) => setAct({ ...act, due: e.target.value })} /></Field>
          <button className="btn-ghost">Add action</button>
        </form>
      )}
    </section>
  );
}

function Incidents({ g, churchId, run }: P) {
  const [f, setF] = useState({ became_aware_on: "", category: "", summary: "" });
  const [dec, setDec] = useState<{ id: string; status: string; reported_on: string; ref: string; reason: string } | null>(null);
  return (
    <section id="incidents" aria-labelledby="inc-h" className="card space-y-3">
      <h2 id="inc-h" className="h2">Serious incident log</h2>
      <Alert kind="warning">The trustees are responsible for deciding whether an incident must be reported to the Charity Commission, and the Commission says to report promptly. SanctumSure shows the guidance and records the trustees&apos; decision. It does not decide for you. <a className="underline" href={g.incident_guidance} target="_blank" rel="noopener noreferrer">Read the Commission&apos;s guidance</a>. Keep summaries brief and do not name or identify anyone.</Alert>
      <ul className="divide-y divide-navy-50">
        {(g.incidents ?? []).map((i) => (
          <li key={i.id} className="space-y-1 py-2">
            <div className="flex flex-wrap items-center justify-between gap-2"><span className="font-medium">{i.category_label}</span><StatusBadge light={INC[i.status][0]} text={INC[i.status][1]} /></div>
            <p className="text-sm">{fmtDate(i.became_aware_on)}: {i.summary}</p>
            {i.status === "reported" && <p className="text-xs text-slate-600">Reported {fmtDate(i.reported_on)}{i.commission_reference ? `, reference ${i.commission_reference}` : ""}</p>}
            {i.decision_reason && <p className="text-xs text-slate-600">Trustees&apos; reason: {i.decision_reason}</p>}
            {g.can.record_incidents && <button className="text-xs underline" onClick={() => setDec({ id: i.id, status: i.status === "under_consideration" ? "reported" : i.status, reported_on: i.reported_on ?? "", ref: i.commission_reference ?? "", reason: i.decision_reason ?? "" })}>Record the trustees&apos; decision</button>}
            {dec?.id === i.id && (
              <form className="grid gap-3 rounded-md border border-navy-100 p-3 sm:grid-cols-2" onSubmit={async (e) => { e.preventDefault(); if (await run(() => api(`/api/serious-incidents/${i.id}`, { method: "PATCH", body: { status: dec.status, reported_on: dec.reported_on || null, commission_reference: dec.ref || null, decision_reason: dec.reason || null } }), "Decision recorded")) setDec(null); }}>
                <Field id="d-st" label="Trustees' decision"><select id="d-st" className="input" value={dec.status} onChange={(e) => setDec({ ...dec, status: e.target.value })}><option value="reported">Reported to the Commission</option><option value="decided_not_reportable">Decided it does not need to be reported</option><option value="under_consideration">Still considering</option></select></Field>
                {dec.status === "reported" && <><Field id="d-on" label="Date reported"><input id="d-on" type="date" className="input" value={dec.reported_on} onChange={(e) => setDec({ ...dec, reported_on: e.target.value })} /></Field>
                  <Field id="d-ref" label="Commission reference (if given)"><input id="d-ref" className="input" value={dec.ref} onChange={(e) => setDec({ ...dec, ref: e.target.value })} /></Field></>}
                <Field id="d-r" label={dec.status === "decided_not_reportable" ? "Trustees' reason (required)" : "Notes"}><input id="d-r" className="input" value={dec.reason} onChange={(e) => setDec({ ...dec, reason: e.target.value })} /></Field>
                <div className="flex items-end gap-2"><button className="btn-primary">Save</button><button type="button" className="btn-ghost" onClick={() => setDec(null)}>Cancel</button></div>
              </form>
            )}
          </li>
        ))}
      </ul>
      {g.can.record_incidents && (
        <form className="grid gap-3 border-t border-navy-50 pt-3 sm:grid-cols-3" onSubmit={async (e) => { e.preventDefault(); if (await run(() => api(`/api/churches/${churchId}/serious-incidents`, { body: f }), "Recorded for the trustees to consider")) setF({ became_aware_on: "", category: "", summary: "" }); }}>
          <Field id="i-on" label="Date the church became aware"><input id="i-on" type="date" className="input" required value={f.became_aware_on} onChange={(e) => setF({ ...f, became_aware_on: e.target.value })} /></Field>
          <Field id="i-cat" label="Type of incident"><select id="i-cat" className="input" required value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}><option value="">Choose…</option>{Object.entries(g.incident_categories).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
          <Field id="i-sum" label="Brief summary (no names)"><input id="i-sum" className="input" required minLength={5} maxLength={600} value={f.summary} onChange={(e) => setF({ ...f, summary: e.target.value })} /></Field>
          <div><button className="btn-ghost">Record for the trustees</button></div>
        </form>
      )}
    </section>
  );
}

function Risks({ g, churchId, run }: P) {
  const blank = { title: "", category: "financial", likelihood: 3, impact: 3, controls: "", owner_name: "", review_due: "" };
  const [f, setF] = useState(blank);
  return (
    <section aria-labelledby="risk-h" className="card space-y-3">
      <h2 id="risk-h" className="h2">Risk register</h2>
      <p className="text-xs text-slate-600">Recommended good practice. Score = likelihood × impact (1 to 5 each).</p>
      {g.risks.length > 0 && (
        <table className="w-full text-sm"><thead><tr className="text-left"><th className="py-1 pr-2">Risk</th><th className="pr-2">Score</th><th className="pr-2">Controls</th><th className="pr-2">Owner</th><th>Status</th></tr></thead>
          <tbody>{g.risks.map((r) => <tr key={r.id} className="border-t border-navy-50 align-top"><td className="py-1 pr-2">{r.title}<span className="block text-xs text-slate-600">{r.category}</span></td><td className="pr-2"><StatusBadge light={LEVEL[r.level]} text={`${r.score} ${r.level}`} /></td><td className="pr-2">{r.controls ?? "-"}</td><td className="pr-2">{r.owner_name ?? "-"}</td>
            <td>{r.status}{g.can.edit && r.status === "open" && <button className="ml-2 text-xs underline" onClick={() => run(() => api(`/api/risks/${r.id}`, { method: "PUT", body: { ...r, controls: r.controls, owner_name: r.owner_name, review_due: r.review_due, status: "closed" } }), "Risk closed")}>Close</button>}</td></tr>)}</tbody></table>
      )}
      {g.can.edit && (
        <form className="grid gap-3 border-t border-navy-50 pt-3 sm:grid-cols-4" onSubmit={async (e) => { e.preventDefault(); if (await run(() => api(`/api/churches/${churchId}/risks`, { body: { ...f, controls: f.controls || null, owner_name: f.owner_name || null, review_due: f.review_due || null } }), "Risk added")) setF(blank); }}>
          <Field id="r-t" label="Risk"><input id="r-t" className="input" required value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
          <Field id="r-c" label="Category"><select id="r-c" className="input" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>{["governance", "financial", "operational", "safeguarding", "property", "compliance", "reputational", "people", "other"].map((c) => <option key={c}>{c}</option>)}</select></Field>
          <Field id="r-l" label="Likelihood (1-5)"><input id="r-l" type="number" min={1} max={5} className="input" value={f.likelihood} onChange={(e) => setF({ ...f, likelihood: Number(e.target.value) })} /></Field>
          <Field id="r-i" label="Impact (1-5)"><input id="r-i" type="number" min={1} max={5} className="input" value={f.impact} onChange={(e) => setF({ ...f, impact: Number(e.target.value) })} /></Field>
          <Field id="r-ctl" label="Controls in place"><input id="r-ctl" className="input" value={f.controls} onChange={(e) => setF({ ...f, controls: e.target.value })} /></Field>
          <Field id="r-o" label="Owner"><input id="r-o" className="input" value={f.owner_name} onChange={(e) => setF({ ...f, owner_name: e.target.value })} /></Field>
          <Field id="r-d" label="Review by"><input id="r-d" type="date" className="input" value={f.review_due} onChange={(e) => setF({ ...f, review_due: e.target.value })} /></Field>
          <div className="flex items-end"><button className="btn-ghost">Add risk</button></div>
        </form>
      )}
    </section>
  );
}

function Insurance({ g, churchId, run }: P) {
  const blank = { cover_type: "", insurer: "", starts_on: "", expires_on: "", document_id: null as string | null };
  const [f, setF] = useState(blank);
  return (
    <section aria-labelledby="ins-h" className="card space-y-3">
      <h2 id="ins-h" className="h2">Insurance</h2>
      {g.insurance.length === 0 ? <p className="text-sm text-slate-700">No insurance recorded.</p> : (
        <ul className="divide-y divide-navy-50 text-sm">{g.insurance.map((i) => (
          <li key={i.id} className="flex flex-wrap items-center justify-between gap-2 py-2"><span><strong>{i.cover_type}</strong>{i.insurer ? ` with ${i.insurer}` : ""} · expires {fmtDate(i.expires_on)}{i.document ? ` · ${i.document.name}` : ""}</span>
            <StatusBadge light={i.state === "expired" ? "red" : i.state === "due_soon" ? "amber" : "green"} text={i.state === "expired" ? "Expired" : i.state === "due_soon" ? `Renews in ${i.days_to_expiry} days` : "Current"} /></li>))}</ul>
      )}
      {g.can.edit && (
        <form className="grid gap-3 border-t border-navy-50 pt-3 sm:grid-cols-3" onSubmit={async (e) => { e.preventDefault(); if (await run(() => api(`/api/churches/${churchId}/insurance`, { body: { ...f, insurer: f.insurer || null, starts_on: f.starts_on || null } }), "Insurance added")) setF(blank); }}>
          <Field id="in-t" label="Type of cover" hint="For example buildings, public liability, employer's liability."><input id="in-t" className="input" required value={f.cover_type} onChange={(e) => setF({ ...f, cover_type: e.target.value })} /></Field>
          <Field id="in-i" label="Insurer"><input id="in-i" className="input" value={f.insurer} onChange={(e) => setF({ ...f, insurer: e.target.value })} /></Field>
          <DocPicker churchId={churchId} id="in-doc" label="Certificate (optional)" value={f.document_id} onChange={(v) => setF({ ...f, document_id: v })} />
          <Field id="in-s" label="Starts"><input id="in-s" type="date" className="input" value={f.starts_on} onChange={(e) => setF({ ...f, starts_on: e.target.value })} /></Field>
          <Field id="in-e" label="Expires"><input id="in-e" type="date" className="input" required value={f.expires_on} onChange={(e) => setF({ ...f, expires_on: e.target.value })} /></Field>
          <div className="flex items-end"><button className="btn-ghost">Add insurance</button></div>
        </form>
      )}
    </section>
  );
}
