"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Alert, Field, Loading, StatusBadge } from "@/components/ui";
import { ApiError, api, downloadBlob, errorText } from "@/lib/api";
import { useChurchId } from "@/lib/useChurchId";

type Evidence = { type: string; id: string; label: string };
type Sentence = { text: string; evidence: Evidence[] };
type Draft = { id: string; section_key: string; text: string; sentences: Sentence[]; method: string; model: string | null; status: string; approved_at: string | null };
type Check = { section: string; severity: "blocking" | "warning" | "info"; message: string; classification: string; source: string | null; key: string | null };
type Question = { key: string; section: string; label: string; kind: "text" | "longtext" | "date" | "money" | "bool" | "narrative" };
type TrusteeRow = { id: string; full_name: string; trustee_role: string | null; country_of_residence: string | null; confirmed: boolean; eligibility: string | null; conflicts: string | null };
type Approvals = { trustees: number; needed: number; approved: number; changes_requested: number; met: boolean; by_trustee: Record<string, string | null> };
type App = {
  id: string; status: string; status_label: string; revision: number; answers: Record<string, unknown>; sources: Record<string, Source>;
  approval_rule: "majority" | "all"; sections: Record<string, string>; section_status: Record<string, "complete" | "review" | "outstanding">;
  questions: Question[]; checks: Check[]; blocking: number; drafts: Draft[]; trustees: TrusteeRow[]; approvals: Approvals | null;
  submission: { submitted_at: string | null; reference: string | null; channel: string | null };
  outcome: { date: string | null; charity_number: string | null; notes: string | null; evidence_document_id: string | null };
  can_prepare: boolean; can_record_submission: boolean; my_trustee_id: string | null; can_approve: boolean; can_download_pack: boolean;
};
type Source = { type: string; document?: string; page?: number | null; year_end?: string; verified?: boolean };
type Activity = { id: string; name: string; description: string | null; frequency: string | null; who_benefits: string | null; open_to_public: boolean | null; approximate_attendance: number | null };

/** Plain-English labels that keep law, Commission guidance and good practice visibly separate (spec section 28). */
const CLASS_LABEL: Record<string, string> = {
  legal_requirement: "Legal requirement",
  commission_guidance: "Charity Commission requirement or guidance",
  denominational_requirement: "Denominational requirement",
  good_practice: "Recommended good practice",
  platform: "SanctumSure check",
};
const SECTION_LIGHT = { complete: "green", review: "amber", outstanding: "red" } as const;
const SECTION_TEXT = { complete: "Complete", review: "Check warnings", outstanding: "Information missing" };
const NARRATIVE_HELP: Record<string, string> = {
  purpose_description: "Built from the objects in your verified governing document and your church profile.",
  activities_description: "Built only from the activities you list below. Nothing is added that you have not recorded.",
  public_benefit: "Built from the activities you list, who they are for, and whether they are open to the public.",
};

function sourceText(s: Source): string {
  if (s.type === "church_profile") return "Church profile";
  if (s.type === "document") return `Verified document: ${s.document}${s.page ? `, page ${s.page}` : ""}`;
  if (s.type === "financial_year") return `Financial records, year ending ${s.year_end}${s.verified ? " (from verified accounts)" : " (entered by the church)"}`;
  if (s.type === "approved_draft") return "Approved draft";
  if (s.type === "entered") return "Entered by hand on this page";
  return s.type.replace(/_/g, " ");
}

function fmt(q: Question, v: unknown): string {
  if (v === null || v === undefined || v === "") return "Not answered";
  if (q.kind === "bool") return v ? "Yes" : "No";
  if (q.kind === "money") return `£${Number(v).toLocaleString("en-GB")}`;
  if (q.kind === "date") return new Date(String(v)).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
  return String(v);
}

export default function Application() {
  const id = useChurchId();
  const [app, setApp] = useState<App | null | undefined>(undefined);
  const [canStart, setCanStart] = useState(false);
  const [acts, setActs] = useState<Activity[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [edit, setEdit] = useState<string | null>(null);
  const [val, setVal] = useState<string>("");
  const [section, setSection] = useState("A");

  const load = async () => {
    try {
      const r = await api<{ application: App | null; can_prepare: boolean }>(`/api/churches/${id}/applications/current`);
      setApp(r.application); setCanStart(r.can_prepare);
      setActs(await api<Activity[]>(`/api/churches/${id}/activities`));
    } catch (e) { setErr(errorText(e)); }
  };
  useEffect(() => { load(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  async function run(fn: () => Promise<App | void>, ok?: string) {
    setErr(null); setMsg(null);
    try { const r = await fn(); if (r) setApp(r); else await load(); if (ok) setMsg(ok); }
    catch (e) { setErr(errorText(e)); }
  }

  if (app === undefined) return err ? <Alert kind="error">{err}</Alert> : <Loading />;

  if (app === null)
    return (
      <div className="max-w-3xl space-y-4">
        <h1 className="h1">Registration application</h1>
        {err && <Alert kind="error">{err}</Alert>}
        <p className="text-sm text-slate-700">SanctumSure prepares your answers to the Charity Commission&apos;s registration questions from the information you have already recorded and verified. You then submit them yourself through the Commission&apos;s online service. SanctumSure never submits on your behalf.</p>
        <p className="text-sm">Not sure whether the church needs to register? <Link className="underline" href={`/app/churches/${id}/eligibility`}>Check the registration position first</Link>.</p>
        {canStart ? <button className="btn-primary" onClick={() => run(() => api<App>(`/api/churches/${id}/applications`, { method: "POST" }), "Application started. We filled in what we could from your verified records.")}>Start preparing the application</button>
          : <Alert>Ask your church administrator, secretary or compliance officer to start the application.</Alert>}
      </div>
    );

  const editable = app.can_prepare && ["draft", "awaiting_approval", "approved"].includes(app.status);
  const qs = app.questions.filter((q) => q.section === section);
  const checks = app.checks.filter((c) => c.section === section);
  const approved = app.drafts.filter((d) => d.status === "approved");
  const openDrafts = app.drafts.filter((d) => d.status === "draft");

  async function save(q: Question) {
    let v: unknown = val;
    if (q.kind === "bool") v = val === "" ? null : val === "yes";
    else if (q.kind === "money") v = val === "" ? null : Number(val);
    else if (val === "") v = null;
    await run(() => api<App>(`/api/applications/${app!.id}/answers`, { method: "PATCH", body: { answers: { [q.key]: v } } }), "Saved.");
    setEdit(null);
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="h1">Registration application</h1>
          <p className="mt-1 max-w-3xl text-sm text-slate-700">Your answers to the Charity Commission&apos;s registration questions. SanctumSure never submits for you: when the trustees have approved, you submit through the Commission&apos;s online service and record the reference here.</p>
        </div>
        <div className="text-right text-sm">
          <StatusBadge light={app.status === "registered" ? "green" : app.status === "refused" ? "red" : app.blocking ? "red" : "amber"} text={app.status_label} />
          <p className="mt-1 text-slate-600">Version {app.revision} · {app.blocking} item{app.blocking === 1 ? "" : "s"} outstanding</p>
        </div>
      </div>
      {err && <Alert kind="error">{err}</Alert>}
      {msg && <Alert kind="success">{msg}</Alert>}
      {app.status === "awaiting_approval" && <Alert kind="warning">Waiting for trustee approval. Changing any answer now sends the application back to draft, and the trustees will need to approve again.</Alert>}

      <nav aria-label="Application sections" className="flex flex-wrap gap-2">
        {Object.entries(app.sections).map(([k, label]) => (
          <button key={k} onClick={() => setSection(k)} aria-current={section === k ? "true" : undefined}
            className={`rounded-lg border px-3 py-2 text-left text-sm ${section === k ? "border-navy-700 bg-navy-50" : "border-navy-100 bg-white"}`}>
            <span className="block font-medium">{k}. {label}</span>
            <StatusBadge light={SECTION_LIGHT[app.section_status[k]]} text={SECTION_TEXT[app.section_status[k]]} />
          </button>
        ))}
      </nav>

      <section className="card space-y-4" aria-labelledby="sec-h">
        <h2 id="sec-h" className="h2">{section}. {app.sections[section]}</h2>
        {checks.length > 0 && (
          <ul className="space-y-2" aria-label="Checks for this section">
            {checks.map((c, i) => (
              <li key={i} className={`rounded-md border p-3 text-sm ${c.severity === "blocking" ? "border-red-200 bg-red-50" : c.severity === "warning" ? "border-amber-200 bg-amber-50" : "border-navy-100 bg-navy-50"}`}>
                <span className="font-medium">{c.severity === "blocking" ? "Must fix: " : c.severity === "warning" ? "Check: " : "Note: "}</span>{c.message}
                <span className="mt-1 block text-xs text-slate-700">{CLASS_LABEL[c.classification] ?? c.classification}{c.source && <> · <a className="underline" href={c.source} target="_blank" rel="noreferrer">source</a></>}</span>
              </li>
            ))}
          </ul>
        )}
        {section === "D" ? (
          <TrusteeSummary app={app} churchId={id} />
        ) : section === "H" ? (
          <Alert>Supporting evidence comes from documents you have uploaded and verified. <Link className="underline" href={`/app/churches/${id}/documents`}>Go to Documents</Link>.</Alert>
        ) : (
          <dl className="divide-y divide-navy-100">
            {qs.filter((q) => q.kind !== "narrative").map((q) => {
              const src = app.sources[q.key];
              return (
                <div key={q.key} className="grid gap-2 py-3 sm:grid-cols-3">
                  <dt className="text-sm font-medium">{q.label}{src && <span className="block text-xs font-normal text-slate-600">From: {sourceText(src)}</span>}</dt>
                  <dd className="text-sm sm:col-span-2">
                    {edit === q.key ? (
                      <div className="space-y-2">
                        {q.kind === "bool" ? (
                          <select aria-label={q.label} className="input" value={val} onChange={(e) => setVal(e.target.value)}><option value="">Not answered</option><option value="yes">Yes</option><option value="no">No</option></select>
                        ) : q.kind === "longtext" ? (
                          <textarea aria-label={q.label} className="input" rows={4} value={val} onChange={(e) => setVal(e.target.value)} />
                        ) : (
                          <input aria-label={q.label} className="input" type={q.kind === "date" ? "date" : q.kind === "money" ? "number" : "text"} value={val} onChange={(e) => setVal(e.target.value)} />
                        )}
                        <div className="flex gap-2"><button className="btn-primary" onClick={() => save(q)}>Save</button><button className="btn-ghost" onClick={() => setEdit(null)}>Cancel</button></div>
                      </div>
                    ) : (
                      <div className="flex items-start justify-between gap-3">
                        <span className="whitespace-pre-line">{fmt(q, app.answers[q.key])}</span>
                        {editable && <button className="text-sm underline" onClick={() => { const v = app.answers[q.key]; setEdit(q.key); setVal(q.kind === "bool" ? (v === true ? "yes" : v === false ? "no" : "") : v == null ? "" : String(v)); }} aria-label={`Change ${q.label}`}>Change</button>}
                      </div>
                    )}
                  </dd>
                </div>
              );
            })}
          </dl>
        )}
        {section === "A" && editable && <p className="text-xs text-slate-600">To pick up changes you have since made to the church profile, documents or finances, <button className="underline" onClick={() => run(() => api<App>(`/api/applications/${app.id}/refresh`, { method: "POST" }), "Refreshed from your latest verified records.")}>refresh from records</button>. Answers you changed by hand are kept.</p>}
      </section>

      {section === "C" && (
        <>
          <Activities churchId={id} acts={acts} editable={editable} onChange={load} setErr={setErr} />
          {["purpose_description", "activities_description", "public_benefit"].map((key) => {
            const q = app.questions.find((x) => x.key === key)!;
            const ok = approved.find((d) => d.section_key === key);
            const open = openDrafts.find((d) => d.section_key === key);
            return (
              <section key={key} className="card space-y-3" aria-labelledby={`n-${key}`}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 id={`n-${key}`} className="h2">{q.label}</h3>
                  <StatusBadge light={ok && app.answers[key] === ok.text ? "green" : open ? "amber" : "grey"} text={ok && app.answers[key] === ok.text ? "Approved" : open ? "Draft to check" : "Not drafted"} />
                </div>
                <p className="text-sm text-slate-700">{NARRATIVE_HELP[key]} Every sentence shows where it came from. Read it carefully and change anything that is not accurate before approving.</p>
                {ok && <blockquote className="rounded-md border-l-4 border-accent-700 bg-navy-50 p-3 text-sm">{ok.text}</blockquote>}
                {open && <DraftEditor draft={open} editable={editable} run={run} />}
                {editable && (
                  <div className="flex flex-wrap gap-2">
                    <button className="btn-ghost" onClick={() => run(() => api<App>(`/api/applications/${app.id}/drafts`, { body: { section_key: key } }), "Draft created from your records.")}>{ok || open ? "Draft again from records" : "Draft from records"}</button>
                    <button className="btn-ghost" onClick={() => run(() => api<App>(`/api/applications/${app.id}/drafts`, { body: { section_key: key, method: "ai" } }), "Draft reworded with AI, using only your recorded facts.")}>Reword with AI</button>
                  </div>
                )}
              </section>
            );
          })}
        </>
      )}

      <ApprovalPanel app={app} run={run} />
      <SubmissionPanel app={app} churchId={id} run={run} />
    </div>
  );
}

function DraftEditor({ draft, editable, run }: { draft: Draft; editable: boolean; run: (fn: () => Promise<App | void>, ok?: string) => Promise<void> }) {
  const [text, setText] = useState(draft.text);
  const [editing, setEditing] = useState(false);
  useEffect(() => { setText(draft.text); setEditing(false); }, [draft.id, draft.text]);
  const handEdited = draft.method === "manual" || draft.text !== draft.sentences.map((s) => s.text).join(" ");
  return (
    <div className="space-y-2">
      <p className="text-xs text-slate-600">{draft.method === "ai" ? `Reworded by AI (${draft.model}) from your recorded facts` : handEdited ? "Edited by hand" : "Drafted from your records"}. Not yet approved.</p>
      {editing ? (
        <textarea aria-label="Draft wording" className="input" rows={5} value={text} onChange={(e) => setText(e.target.value)} />
      ) : (
        <blockquote className="rounded-md border border-navy-100 p-3 text-sm">{draft.text}</blockquote>
      )}
      <details className="text-sm">
        <summary className="cursor-pointer underline">Where each sentence came from</summary>
        <ol className="mt-2 list-decimal space-y-1 pl-5">
          {draft.sentences.map((s, i) => <li key={i}>{s.text} <span className="text-xs text-slate-600">(based on: {s.evidence.map((e) => e.label).join(", ")})</span></li>)}
        </ol>
        {handEdited && <p className="mt-1 text-xs text-amber-900">The wording has been changed by hand. Check that it still says only what the church actually does.</p>}
      </details>
      {editable && (
        <div className="flex flex-wrap gap-2">
          {editing ? (
            <>
              <button className="btn-ghost" onClick={() => run(() => api<App>(`/api/narrative-drafts/${draft.id}`, { method: "PATCH", body: { text } }), "Your changes to the draft are saved.")}>Save wording</button>
              <button className="btn-ghost" onClick={() => { setText(draft.text); setEditing(false); }}>Cancel</button>
            </>
          ) : (
            <>
              <button className="btn-ghost" onClick={() => setEditing(true)}>Change the wording</button>
              <button className="btn-primary" onClick={() => run(() => api<App>(`/api/narrative-drafts/${draft.id}/approve`, { method: "POST" }), "Approved and added to the application.")}>I have checked this. Approve it</button>
            </>
          )}
        </div>
      )}
    </div>
  );
}

function Activities({ churchId, acts, editable, onChange, setErr }: { churchId: string; acts: Activity[]; editable: boolean; onChange: () => void; setErr: (s: string | null) => void }) {
  const EMPTY = { name: "", frequency: "", description: "", who_benefits: "", open_to_public: "" };
  const [f, setF] = useState(EMPTY);
  async function add(e: React.FormEvent) {
    e.preventDefault(); setErr(null);
    try {
      await api(`/api/churches/${churchId}/activities`, { body: { name: f.name, frequency: f.frequency || null, description: f.description || null, who_benefits: f.who_benefits || null, open_to_public: f.open_to_public === "" ? null : f.open_to_public === "yes" } });
      setF(EMPTY); onChange();
    } catch (e) { setErr(errorText(e)); }
  }
  async function remove(a: Activity) {
    try { await api(`/api/activities/${a.id}`, { method: "DELETE" }); onChange(); } catch (e) { setErr(errorText(e)); }
  }
  return (
    <section className="card space-y-3" aria-labelledby="acts-h">
      <h3 id="acts-h" className="h2">What the church actually does</h3>
      <p className="text-sm text-slate-700">List the activities the church really carries out. The application describes only these, so leave out anything you do not do.</p>
      <ul className="divide-y divide-navy-100">
        {acts.map((a) => (
          <li key={a.id} className="flex items-start justify-between gap-3 py-2 text-sm">
            <span><span className="font-medium">{a.name}</span>{a.frequency && ` (${a.frequency})`}{a.description && `: ${a.description}`}<br /><span className="text-slate-600">{a.who_benefits ? `For ${a.who_benefits}. ` : ""}{a.open_to_public === true ? "Open to the public." : a.open_to_public === false ? "Not open to the public." : "Public access not recorded."}</span></span>
            {editable && <button className="text-sm underline" onClick={() => remove(a)} aria-label={`Remove ${a.name}`}>Remove</button>}
          </li>
        ))}
        {acts.length === 0 && <li className="py-2 text-sm">No activities recorded yet.</li>}
      </ul>
      {editable && (
        <form onSubmit={add} className="grid gap-3 sm:grid-cols-2">
          <Field id="an" label="Activity"><input id="an" className="input" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="e.g. Sunday worship" /></Field>
          <Field id="af" label="How often"><input id="af" className="input" value={f.frequency} onChange={(e) => setF({ ...f, frequency: e.target.value })} placeholder="e.g. Weekly" /></Field>
          <Field id="ad" label="Short description"><input id="ad" className="input" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
          <Field id="aw" label="Who it is for"><input id="aw" className="input" value={f.who_benefits} onChange={(e) => setF({ ...f, who_benefits: e.target.value })} placeholder="e.g. anyone who wishes to attend" /></Field>
          <Field id="ap" label="Open to the public?"><select id="ap" className="input" value={f.open_to_public} onChange={(e) => setF({ ...f, open_to_public: e.target.value })}><option value="">Not sure</option><option value="yes">Yes</option><option value="no">No</option></select></Field>
          <div className="self-end"><button className="btn-primary">Add activity</button></div>
        </form>
      )}
    </section>
  );
}

function TrusteeSummary({ app, churchId }: { app: App; churchId: string }) {
  const word = (o: string | null) => (o === "clear" ? "Completed" : o === "needs_review" ? "Needs review" : "Not completed");
  const light = (o: string | null) => (o === "clear" ? "green" : o === "needs_review" ? "red" : "amber") as "green" | "red" | "amber";
  return (
    <div className="space-y-2">
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">Trustee readiness</caption>
          <thead className="bg-navy-50"><tr><th className="p-2">Trustee</th><th className="p-2">Details confirmed</th><th className="p-2">Eligibility declaration</th><th className="p-2">Conflicts declaration</th></tr></thead>
          <tbody>{app.trustees.map((t) => (
            <tr key={t.id} className="border-t border-navy-100">
              <td className="p-2 font-medium">{t.full_name}<br /><span className="text-xs text-slate-600">{t.trustee_role}{t.country_of_residence && t.country_of_residence !== "United Kingdom" ? ` · lives in ${t.country_of_residence}` : ""}</span></td>
              <td className="p-2"><StatusBadge light={t.confirmed ? "green" : "amber"} text={t.confirmed ? "Yes" : "Not yet"} /></td>
              <td className="p-2"><StatusBadge light={light(t.eligibility)} text={word(t.eligibility)} /></td>
              <td className="p-2"><StatusBadge light={light(t.conflicts)} text={word(t.conflicts)} /></td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      <p className="text-xs text-slate-600">Each trustee confirms their own details and makes their own declarations from their trustee account. Invite them from the <Link className="underline" href={`/app/churches/${churchId}/trustees`}>Trustees page</Link>. The Commission also needs a trustee declaration form signed by hand, which is in the application pack.</p>
    </div>
  );
}

function ApprovalPanel({ app, run }: { app: App; run: (fn: () => Promise<App | void>, ok?: string) => Promise<void> }) {
  const [name, setName] = useState("");
  const [comment, setComment] = useState("");
  if (["submitted", "registered", "refused", "withdrawn"].includes(app.status)) return null;
  const a = app.approvals;
  const mine = app.my_trustee_id && a ? a.by_trustee[app.my_trustee_id] : null;
  return (
    <section className="card space-y-3" aria-labelledby="ap-h">
      <h2 id="ap-h" className="h2">Trustee approval</h2>
      {app.status === "draft" && (
        <>
          <p className="text-sm text-slate-700">When nothing is outstanding, ask the trustees to approve this exact version. They each approve from their own account.</p>
          {app.can_prepare && (
            <div className="flex flex-wrap items-end gap-3">
              <Field id="rule" label="How many trustees must approve"><select id="rule" className="input" value={app.approval_rule} onChange={(e) => run(() => api<App>(`/api/applications/${app.id}/approval-rule`, { method: "PUT", body: { approval_rule: e.target.value } }))}><option value="majority">A majority of trustees</option><option value="all">All trustees</option></select></Field>
              <button className="btn-primary" disabled={app.blocking > 0} onClick={() => run(() => api<App>(`/api/applications/${app.id}/request-approval`, { method: "POST" }), "The trustees have been asked to approve.")}>Ask trustees to approve</button>
              {app.blocking > 0 && <span className="text-sm text-slate-700">Fix the {app.blocking} outstanding item{app.blocking === 1 ? "" : "s"} first.</span>}
            </div>
          )}
        </>
      )}
      {a && (
        <p className="text-sm"><strong>{a.approved}</strong> of {a.trustees} trustees have approved version {app.revision}. {a.needed} needed.{a.changes_requested > 0 && ` ${a.changes_requested} asked for changes.`}</p>
      )}
      {app.status === "approved" && <Alert kind="success">The trustees have approved this version. You can now download the pack and submit it through the Charity Commission&apos;s service.</Alert>}
      {app.status === "awaiting_approval" && app.can_approve && !mine && (
        <div className="space-y-2 rounded-md border border-navy-100 p-3">
          <p className="text-sm">As a trustee, read every section above before you decide. Your approval applies to version {app.revision} only.</p>
          <Field id="sn" label="Type your full name to sign"><input id="sn" className="input" value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <Field id="cm" label="Comment (optional, needed if you ask for changes)"><textarea id="cm" className="input" rows={2} value={comment} onChange={(e) => setComment(e.target.value)} /></Field>
          <div className="flex flex-wrap gap-2">
            <button className="btn-primary" onClick={() => run(() => api<App>(`/api/applications/${app.id}/approvals`, { body: { decision: "approved", signed_name: name, comment: comment || null, revision: app.revision } }), "Thank you. Your approval is recorded.")}>I approve this application</button>
            <button className="btn-ghost" onClick={() => run(() => api<App>(`/api/applications/${app.id}/approvals`, { body: { decision: "changes_requested", signed_name: name, comment: comment || null, revision: app.revision } }), "Your request for changes is recorded.")}>Ask for changes</button>
          </div>
        </div>
      )}
      {mine && <p className="text-sm">You have {mine === "approved" ? "approved" : "asked for changes to"} this version.</p>}
    </section>
  );
}

function SubmissionPanel({ app, churchId, run }: { app: App; churchId: string; run: (fn: () => Promise<App | void>, ok?: string) => Promise<void> }) {
  const today = new Date().toISOString().slice(0, 10);
  const [s, setS] = useState({ submitted_on: today, reference: "", confirm: false });
  const [o, setO] = useState({ outcome: "registered", decision_date: today, charity_number: "", evidence_document_id: "", notes: "" });
  const [docs, setDocs] = useState<{ id: string; name: string }[]>([]);
  const [packErr, setPackErr] = useState<string | null>(null);
  useEffect(() => {
    if (app.status === "submitted") api<{ items: { id: string; name: string }[] }>(`/api/churches/${churchId}/documents`).then((r) => setDocs(r.items)).catch(() => setDocs([]));
  }, [app.status, churchId]);

  async function pack() {
    setPackErr(null);
    try {
      await downloadBlob(`/api/applications/${app.id}/pack`, `registration-pack-v${app.revision}.zip`);
    } catch (e) { setPackErr(e instanceof ApiError ? e.message : "The pack could not be downloaded."); }
  }

  return (
    <section className="card space-y-4" aria-labelledby="sub-h">
      <h2 id="sub-h" className="h2">Application pack and submission</h2>
      {app.can_download_pack && (
        <div className="space-y-2">
          <p className="text-sm text-slate-700">The pack has a summary of every answer, the outstanding-matters checklist, the trustee details (confidential), your verified supporting documents, and step-by-step guidance for the Commission&apos;s online service.{app.status === "draft" && " While the application is still a draft, the pack is marked as a draft."}</p>
          <button className="btn-ghost" onClick={pack}>Download the application pack</button>
          {packErr && <Alert kind="error">{packErr}</Alert>}
        </div>
      )}
      {app.status === "approved" && app.can_record_submission && (
        <form className="space-y-3 rounded-md border border-navy-100 p-3" onSubmit={(e) => { e.preventDefault(); run(() => api<App>(`/api/applications/${app.id}/submission`, { body: { submitted_on: s.submitted_on, reference: s.reference, confirm_submitted_by_church: s.confirm } }), "Submission recorded. Record the Commission's decision when it arrives."); }}>
          <h3 className="font-medium">Record your submission</h3>
          <p className="text-sm text-slate-700">Submit the application yourself through the <a className="underline" href="https://www.gov.uk/guidance/how-to-register-your-charity-cc21b" target="_blank" rel="noreferrer">Charity Commission&apos;s online registration service</a>, then record it here.</p>
          <Field id="sd" label="Date you submitted"><input id="sd" type="date" max={today} className="input" value={s.submitted_on} onChange={(e) => setS({ ...s, submitted_on: e.target.value })} /></Field>
          <Field id="sr" label="Reference the Commission gave you"><input id="sr" className="input" required value={s.reference} onChange={(e) => setS({ ...s, reference: e.target.value })} /></Field>
          <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={s.confirm} onChange={(e) => setS({ ...s, confirm: e.target.checked })} /> I confirm we submitted this application through the Charity Commission&apos;s own service.</label>
          <button className="btn-primary">Record submission</button>
        </form>
      )}
      {app.submission.submitted_at && <p className="text-sm">Submitted on {new Date(app.submission.submitted_at).toLocaleDateString("en-GB")} through {app.submission.channel}. Reference: <strong>{app.submission.reference}</strong>.</p>}
      {app.status === "submitted" && app.can_record_submission && (
        <form className="space-y-3 rounded-md border border-navy-100 p-3" onSubmit={(e) => { e.preventDefault(); run(() => api<App>(`/api/applications/${app.id}/outcome`, { body: { outcome: o.outcome, decision_date: o.decision_date, charity_number: o.charity_number || null, evidence_document_id: o.evidence_document_id || null, notes: o.notes || null } }), "Decision recorded."); }}>
          <h3 className="font-medium">Record the Commission&apos;s decision</h3>
          <p className="text-sm text-slate-700">Only record a decision once you have it in writing from the Charity Commission. To record a registration, first upload the Commission&apos;s email or letter on the <Link className="underline" href={`/app/churches/${churchId}/documents`}>Documents page</Link>.</p>
          <Field id="oo" label="Decision"><select id="oo" className="input" value={o.outcome} onChange={(e) => setO({ ...o, outcome: e.target.value })}><option value="registered">Registered</option><option value="refused">Refused</option><option value="withdrawn">We withdrew the application</option></select></Field>
          <Field id="od" label="Date of decision"><input id="od" type="date" max={today} className="input" value={o.decision_date} onChange={(e) => setO({ ...o, decision_date: e.target.value })} /></Field>
          {o.outcome === "registered" && (
            <>
              <Field id="oc" label="Registered charity number" hint="6 or 7 digits, exactly as in the Commission's decision."><input id="oc" className="input" inputMode="numeric" value={o.charity_number} onChange={(e) => setO({ ...o, charity_number: e.target.value.trim() })} /></Field>
              <Field id="oe" label="The Commission's confirmation"><select id="oe" className="input" value={o.evidence_document_id} onChange={(e) => setO({ ...o, evidence_document_id: e.target.value })}><option value="">Choose the uploaded email or letter</option>{docs.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
            </>
          )}
          <Field id="on" label="Notes (optional)"><textarea id="on" className="input" rows={2} value={o.notes} onChange={(e) => setO({ ...o, notes: e.target.value })} /></Field>
          <button className="btn-primary">Record decision</button>
        </form>
      )}
      {app.status === "registered" && <Alert kind="success">Registered with the Charity Commission. Charity number <strong>{app.outcome.charity_number}</strong>, decision dated {app.outcome.date && new Date(app.outcome.date).toLocaleDateString("en-GB")}. Annual compliance now applies: see <Link className="underline" href={`/app/churches/${churchId}/compliance`}>Annual Compliance</Link>.</Alert>}
      {["refused", "withdrawn"].includes(app.status) && app.can_prepare && <button className="btn-ghost" onClick={() => run(() => api<App>(`/api/churches/${churchId}/applications`, { method: "POST" }), "A new application has been started.")}>Start a new application</button>}
      {app.status === "refused" && <Alert kind="error">The Commission refused this application{app.outcome.date && ` on ${new Date(app.outcome.date).toLocaleDateString("en-GB")}`}. Take professional advice before applying again.</Alert>}
    </section>
  );
}
