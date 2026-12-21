"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ClassTag, DocPicker, fmtDate, money } from "@/components/compliance";
import { Alert, Field, Loading, Progress, StatusBadge } from "@/components/ui";
import { api, downloadBlob, errorText } from "@/lib/api";
import type { Light } from "@/lib/types";
import { useChurchId } from "@/lib/useChurchId";

type Check = { key: string; message: string; severity: "blocking" | "warning" | "info"; classification: string; source: string | null };
type Step = { key: string; number: number; label: string; help: string; actor: string; status: string; detail: string | null; checks: Check[]; record: Record<string, unknown> | null; data: Record<string, any> }; // eslint-disable-line @typescript-eslint/no-explicit-any
type Citation = { title: string; url: string; classification: string };
type Duty = { key: string; label: string; required: boolean; explanation: string; deadline: string | null; citations: Citation[]; classification: string };
type Year = {
  id: string; year_end: string; year_start: string; status: string; revision: number; deadline: string | null; days_to_deadline: number | null; progress: number;
  steps: Step[]; duties: { duties: Duty[]; notes: string[]; basis: string; registered: boolean; rule_set_key?: string; rule_set_version?: number };
  approval_rule: string; submitted_on: string | null; submission_reference: string | null; ready_for_approval: boolean; registered: boolean; next_year_id?: string;
  can: { manage: boolean; finance: boolean; approve: boolean; my_trustee_id: string | null; my_trustee_name: string | null };
};
const STEP_LIGHT: Record<string, Light> = { done: "green", not_required: "grey", ready: "amber", pending: "amber", blocked: "red" };
const STEP_TEXT: Record<string, string> = { done: "Done", not_required: "Not required", ready: "To do", pending: "To do", blocked: "Items outstanding" };
const BASIS: Record<string, string> = { verified_accounts: "verified accounts", self_declared: "figures typed in by hand", estimate: "the church's estimated income", none: "no income figure yet" };
const STATUS: Record<string, string> = { open: "In progress", awaiting_approval: "Waiting for trustee approval", approved: "Approved by trustees", submitted: "Filed", archived: "Complete and archived" };

export default function YearPage() {
  const id = useChurchId();
  const { yearId } = useParams<{ yearId: string }>();
  const [y, setY] = useState<Year | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [openStep, setOpenStep] = useState<string | null>(null);
  const load = async () => { try { setY(await api<Year>(`/api/compliance-years/${yearId}`)); } catch (e) { setErr(errorText(e)); } };
  useEffect(() => { load(); }, [yearId]); // eslint-disable-line react-hooks/exhaustive-deps

  async function run(fn: () => Promise<Year | unknown>, ok?: string) {
    setErr(null); setMsg(null);
    try {
      const r = await fn();
      if (r && typeof r === "object" && "steps" in (r as Year)) setY(r as Year); else await load();
      if (ok) setMsg(ok);
      return true;
    } catch (e) { setErr(errorText(e)); return false; }
  }
  if (!y) return err ? <Alert kind="error">{err}</Alert> : <Loading />;
  const editable = y.status === "open";
  const first = y.steps.find((s) => !["done", "not_required"].includes(s.status));

  return (
    <div className="space-y-6">
      <div>
        <p className="text-sm"><Link className="underline" href={`/app/churches/${id}/compliance`}>Annual compliance</Link></p>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="h1">Year ended {fmtDate(y.year_end)}</h1>
          <StatusBadge light={y.status === "archived" || y.status === "submitted" ? "green" : y.days_to_deadline !== null && y.days_to_deadline < 0 ? "red" : "amber"} text={STATUS[y.status] ?? y.status} />
        </div>
        <p className="mt-1 text-sm text-slate-700">Financial year {fmtDate(y.year_start)} to {fmtDate(y.year_end)}.{" "}
          {y.deadline ? <>Annual return and accounts due by <strong>{fmtDate(y.deadline)}</strong>{y.submitted_on ? `. Filed ${fmtDate(y.submitted_on)}, reference ${y.submission_reference}${y.submitted_on > y.deadline ? " (after the deadline)" : ""}` : y.days_to_deadline !== null && (y.days_to_deadline < 0 ? ` (${-y.days_to_deadline} days overdue)` : ` (${y.days_to_deadline} days left)`)}.</> : "No Charity Commission filing deadline applies while the church is not registered."}</p>
        <div className="mt-3 max-w-md"><Progress value={y.progress} /></div>
        <p className="mt-1 text-xs text-slate-600">{y.progress}% of steps complete</p>
      </div>
      {err && <Alert kind="error">{err}</Alert>}
      {msg && <Alert kind="success">{msg}</Alert>}
      {y.next_year_id && <Alert kind="success">Next year opened. <Link className="underline" href={`/app/churches/${id}/compliance/${y.next_year_id}`}>Go to the next year</Link></Alert>}

      <section aria-labelledby="duties-h" className="card space-y-2">
        <h2 id="duties-h" className="h2">What the law and the Commission require this year</h2>
        <p className="text-xs text-slate-600">Worked out from {BASIS[y.duties.basis] ?? y.duties.basis}{y.duties.rule_set_key ? `, using rule set ${y.duties.rule_set_key} version ${y.duties.rule_set_version} (in force for this year end)` : ""}.</p>
        <ul className="divide-y divide-navy-50">
          {y.duties.duties.map((d) => (
            <li key={d.key} className="py-2">
              <div className="flex flex-wrap items-center gap-2"><StatusBadge light={d.required ? "amber" : "grey"} text={d.required ? "Applies" : "Not required"} /><span className="font-medium">{d.label}</span>{d.required && <ClassTag c={d.classification} />}</div>
              <p className="mt-1 text-sm text-slate-700">{d.explanation}</p>
              <p className="text-xs">{d.citations.map((c, i) => <a key={i} className="mr-3 text-accent-700 underline" href={c.url} target="_blank" rel="noopener noreferrer">{c.title}</a>)}</p>
            </li>
          ))}
        </ul>
        {y.duties.notes.map((n) => <Alert key={n} kind="warning">{n}</Alert>)}
        <p className="pt-1"><button className="btn-ghost" onClick={() => downloadBlob(`/api/compliance-years/${y.id}/summary.docx`, `compliance-summary-${y.year_end}.docx`)}>Download year summary (Word)</button></p>
      </section>

      <section aria-labelledby="steps-h" className="space-y-2">
        <h2 id="steps-h" className="h2">Checklist</h2>
        {!editable && y.status !== "archived" && <Alert kind="info">The records are locked while the trustees approve them and after approval. {y.can.manage && y.status !== "submitted" && <button className="ml-2 underline" onClick={() => run(() => api(`/api/compliance-years/${y.id}/withdraw-approval`, { method: "POST" }), "Approval request withdrawn. You can make changes again.")}>Withdraw approval request to make changes</button>}</Alert>}
        <ol className="space-y-2">
          {y.steps.map((s) => {
            const expanded = openStep === s.key || (openStep === null && first?.key === s.key);
            return (
              <li key={s.key} className="card p-0">
                <button className="flex w-full items-center justify-between gap-3 px-5 py-3 text-left" aria-expanded={expanded} onClick={() => setOpenStep(expanded ? "" : s.key)}>
                  <span className="font-medium">{s.number}. {s.label}</span>
                  <StatusBadge light={STEP_LIGHT[s.status] ?? "grey"} text={STEP_TEXT[s.status] ?? s.status} />
                </button>
                {expanded && (
                  <div className="space-y-3 border-t border-navy-50 px-5 py-4">
                    <p className="text-sm text-slate-700">{s.help}</p>
                    {s.detail && <p className="text-sm"><strong>Recorded:</strong> {s.detail}</p>}
                    {s.checks.map((c) => (
                      <Alert key={c.key} kind={c.severity === "blocking" ? "error" : c.severity === "warning" ? "warning" : "info"}>
                        {c.message} <ClassTag c={c.classification} />{c.source && <> <a className="underline" href={c.source} target="_blank" rel="noopener noreferrer">Guidance</a></>}
                      </Alert>
                    ))}
                    <StepBody y={y} s={s} churchId={id} editable={editable} run={run} />
                  </div>
                )}
              </li>
            );
          })}
        </ol>
      </section>
    </div>
  );
}

function Confirm({ y, s, run, label = "Mark as done", extra, needDate, dateLabel }: {
  y: Year; s: Step; run: (fn: () => Promise<unknown>, ok?: string) => Promise<boolean>; label?: string; extra?: Record<string, unknown>; needDate?: boolean; dateLabel?: string;
}) {
  const [note, setNote] = useState("");
  const [on, setOn] = useState("");
  const done = s.status === "done" || s.status === "not_required";
  if (done) return y.status === "open" && y.can.manage && s.record ? <button className="btn-ghost" onClick={() => run(() => api(`/api/compliance-years/${y.id}/steps/${s.key}`, { method: "DELETE" }), "Step reopened")}>Undo</button> : null;
  if (y.status !== "open" || !(y.can.manage || (s.actor === "finance" && y.can.finance))) return null;
  return (
    <form className="grid gap-3 sm:grid-cols-[1fr_auto]" onSubmit={(e) => { e.preventDefault(); run(() => api(`/api/compliance-years/${y.id}/steps/${s.key}`, { body: { note: note || null, reviewed_on: on || null, ...extra } }), `${s.label}: done`); }}>
      <div className="grid gap-3 sm:grid-cols-2">
        {needDate && <Field id={`${s.key}-on`} label={dateLabel ?? "Date reviewed"}><input id={`${s.key}-on`} type="date" className="input" required value={on} onChange={(e) => setOn(e.target.value)} /></Field>}
        <Field id={`${s.key}-note`} label="Note (optional)"><input id={`${s.key}-note`} className="input" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      </div>
      <div className="flex items-end"><button className="btn-primary" disabled={s.status === "blocked"}>{label}</button></div>
    </form>
  );
}

function StepBody({ y, s, churchId, editable, run }: { y: Year; s: Step; churchId: string; editable: boolean; run: (fn: () => Promise<unknown>, ok?: string) => Promise<boolean> }) {
  const d = s.data;
  switch (s.key) {
    case "open":
      return null;
    case "confirm_details":
      return <><p className="text-sm">Check the details on the <Link className="underline" href={`/app/churches/${churchId}/onboarding`}>church profile</Link>, then confirm.</p><Confirm y={y} s={s} run={run} label="Details are correct" /></>;
    case "confirm_trustees":
      return (
        <>
          <p className="text-sm">Active trustees: {d.active?.join(", ") || "none"}. {d.joined?.length ? `Joined this year: ${d.joined.join(", ")}. ` : ""}{d.left?.length ? `Left this year: ${d.left.join(", ")}.` : ""} <Link className="underline" href={`/app/churches/${churchId}/trustees`}>Manage trustees</Link></p>
          <Confirm y={y} s={s} run={run} label="Trustee list is correct" />
        </>
      );
    case "governing_document":
      return <GoverningDoc y={y} s={s} churchId={churchId} run={run} />;
    case "upload_accounts":
      return <AccountsDocs y={y} s={s} churchId={churchId} editable={editable} run={run} />;
    case "extract_financials":
      return <Figures y={y} s={s} churchId={churchId} editable={editable} run={run} />;
    case "validate_figures":
      return <><p className="text-sm">Income {money(d.gross_income)} · Spending {money(d.total_expenditure)} · Assets {money(d.gross_assets)}{typeof d.income_change_pct === "number" ? ` · Income change on last year ${d.income_change_pct}%` : ""}</p><Confirm y={y} s={s} run={run} label="Figures checked" /></>;
    case "tar":
      return <Tar y={y} s={s} churchId={churchId} editable={editable} run={run} />;
    case "annual_return":
      return (
        <>
          {d.kind && <p className="text-sm">You will file an <strong>{d.kind === "annual_return" ? "annual return" : "annual update of your income and spending"}</strong> through the Commission&apos;s online service. The exact questions depend on your income and type of charity: <a className="underline" href={d.question_guide} target="_blank" rel="noopener noreferrer">see the Commission&apos;s question guide</a>.</p>}
          <dl className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">{(d.items ?? []).map((i: { label: string; value: unknown }) => <div key={i.label} className="flex justify-between gap-2 border-b border-navy-50 py-1"><dt>{i.label}</dt><dd className="font-medium">{typeof i.value === "number" && i.label.startsWith("Total") ? money(i.value) : typeof i.value === "boolean" ? (i.value ? "Yes" : "Not yet") : String(i.value ?? "-")}</dd></div>)}</dl>
          {d.documents_to_upload?.length > 0 && <p className="text-sm">Documents to upload with the return: {d.documents_to_upload.join(", ")}.</p>}
          {d.serious_incident_declaration && <p className="text-sm">The return includes a declaration that there were no unreported serious incidents (see step 12).</p>}
          <Confirm y={y} s={s} run={run} label="Information gathered" />
        </>
      );
    case "safeguarding":
      return <><p className="text-sm">Safeguarding lead: {d.lead ?? "not named"} · Last training: {fmtDate(d.last_training_on)} · Policy last reviewed: {fmtDate(d.policy_last_reviewed)}. <Link className="underline" href={`/app/churches/${churchId}/governance`}>Update on the Governance page</Link></p><Confirm y={y} s={s} run={run} needDate dateLabel="Date the trustees reviewed safeguarding" label="Safeguarding reviewed" /></>;
    case "conflicts":
      return <><p className="text-sm">{d.declared} of {d.trustees} trustees have made this year&apos;s conflicts of interest declaration (trustees do this from their own trustee tasks page).</p><Confirm y={y} s={s} run={run} label="Conflicts reviewed" /></>;
    case "serious_incidents":
      return <Incidents y={y} s={s} churchId={churchId} run={run} />;
    case "trustee_approval":
      return <Approval y={y} s={s} run={run} />;
    case "record_submission":
      return <Submission y={y} s={s} run={run} />;
    case "archive":
      return y.can.manage && ((y.registered && y.status === "submitted") || (!y.registered && y.status === "approved"))
        ? <button className="btn-primary" onClick={() => run(() => api(`/api/compliance-years/${y.id}/archive`, { method: "POST" }), "Year archived and next year opened")}>Archive this year</button>
        : null;
    default:
      return null;
  }
}

function GoverningDoc({ y, s, churchId, run }: { y: Year; s: Step; churchId: string; run: (fn: () => Promise<unknown>, ok?: string) => Promise<boolean> }) {
  const [changed, setChanged] = useState<"" | "no" | "yes">("");
  const [doc, setDoc] = useState<string | null>(null);
  const [note, setNote] = useState("");
  if (s.status === "done") return <Confirm y={y} s={s} run={run} />;
  if (!editable(y)) return null;
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); run(() => api(`/api/compliance-years/${y.id}/steps/governing_document`, { body: { changed: changed === "yes", evidence_document_id: doc, note: note || null } }), "Governing document reviewed"); }}>
      <fieldset><legend className="label">Did the governing document change during the year?</legend>
        <label className="mr-4 text-sm"><input type="radio" name="gd" checked={changed === "no"} onChange={() => setChanged("no")} /> No</label>
        <label className="text-sm"><input type="radio" name="gd" checked={changed === "yes"} onChange={() => setChanged("yes")} /> Yes</label>
      </fieldset>
      {changed === "yes" && <>
        <DocPicker churchId={churchId} id="gd-doc" label="Amended governing document or resolution" value={doc} onChange={setDoc} />
        <Field id="gd-note" label="What changed"><input id="gd-note" className="input" value={note} onChange={(e) => setNote(e.target.value)} required /></Field>
        <Alert kind="info">If the church is registered, check whether the change needs the Commission&apos;s consent or must be notified to it.</Alert>
      </>}
      <button className="btn-primary" disabled={!changed}>Save</button>
    </form>
  );
}
const editable = (y: Year) => y.status === "open" && y.can.manage;

function AccountsDocs({ y, s, churchId, editable: ed, run }: { y: Year; s: Step; churchId: string; editable: boolean; run: (fn: () => Promise<unknown>, ok?: string) => Promise<boolean> }) {
  const d = s.data;
  const [acc, setAcc] = useState<string | null>(d.accounts?.id ?? null);
  const [ex, setEx] = useState<string | null>(d.examiner_report?.id ?? null);
  return (
    <div className="space-y-3">
      <p className="text-sm">Accounts: {d.accounts ? <Link className="underline" href={`/app/churches/${churchId}/documents/${d.accounts.id}`}>{d.accounts.name}</Link> : "not chosen"}{d.examiner_report_needed && <> · Examiner&apos;s or auditor&apos;s report: {d.examiner_report ? d.examiner_report.name : "not chosen"}</>}</p>
      {ed && y.can.finance && (
        <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); run(() => api(`/api/compliance-years/${y.id}/documents`, { method: "PUT", body: { accounts_document_id: acc, ...(d.examiner_report_needed ? { examiner_report_document_id: ex } : {}) } }), "Documents saved"); }}>
          <DocPicker churchId={churchId} id="acc" label="The year's accounts" value={acc} onChange={setAcc} />
          {d.examiner_report_needed && <DocPicker churchId={churchId} id="exr" label="Independent examiner's or auditor's report" value={ex} onChange={setEx} />}
          <div><button className="btn-primary">Save documents</button></div>
        </form>
      )}
      <p className="text-xs text-slate-600">Tip: verify the accounts on the document page and apply the income and spending figures, so step 6 uses verified figures.</p>
    </div>
  );
}

function Figures({ y, s, churchId, editable: ed, run }: { y: Year; s: Step; churchId: string; editable: boolean; run: (fn: () => Promise<unknown>, ok?: string) => Promise<boolean> }) {
  const d = s.data;
  const [f, setF] = useState({ gross_income: d.gross_income ?? "", total_expenditure: d.total_expenditure ?? "", gross_assets: d.gross_assets ?? "" });
  const num = (v: unknown) => (v === "" || v === null ? null : Number(v));
  return (
    <div className="space-y-3">
      <p className="text-sm">Income {money(d.gross_income)} · Spending {money(d.total_expenditure)} · Gross assets {money(d.gross_assets)} {d.source && <>({d.source === "verified_accounts" ? "from verified accounts" : "typed in by hand"})</>}</p>
      {s.status !== "done" && ed && y.can.finance && (
        <>
          <form className="grid gap-3 sm:grid-cols-4" onSubmit={(e) => { e.preventDefault(); run(() => api(`/api/churches/${churchId}/financial-years`, { method: "PUT", body: { year_end: y.year_end, gross_income: num(f.gross_income), total_expenditure: num(f.total_expenditure), gross_assets: num(f.gross_assets) } }), "Figures saved"); }}>
            <Field id="gi" label="Total income (£)"><input id="gi" className="input" inputMode="decimal" value={f.gross_income} onChange={(e) => setF({ ...f, gross_income: e.target.value })} /></Field>
            <Field id="te" label="Total spending (£)"><input id="te" className="input" inputMode="decimal" value={f.total_expenditure} onChange={(e) => setF({ ...f, total_expenditure: e.target.value })} /></Field>
            <Field id="ga" label="Gross assets (£)" hint="Needed for the audit test."><input id="ga" className="input" inputMode="decimal" value={f.gross_assets} onChange={(e) => setF({ ...f, gross_assets: e.target.value })} /></Field>
            <div className="flex items-end"><button className="btn-ghost">Save figures</button></div>
          </form>
          {d.gross_income !== null && d.gross_income !== undefined && <Confirm y={y} s={s} run={run} label="Use these hand-typed figures" />}
        </>
      )}
    </div>
  );
}

type Section = { key: string; heading: string; text: string; placeholder: boolean; evidence: { type: string; label?: string }[] };
function Tar({ y, s, churchId, editable: ed, run }: { y: Year; s: Step; churchId: string; editable: boolean; run: (fn: () => Promise<unknown>, ok?: string) => Promise<boolean> }) {
  const d = s.data;
  const sections: Section[] = d.sections ?? [];
  const [txt, setTxt] = useState<Record<string, string>>({});
  const [doc, setDoc] = useState<string | null>(d.document?.id ?? null);
  useEffect(() => { setTxt(Object.fromEntries(sections.map((x) => [x.key, x.text]))); }, [JSON.stringify(sections)]); // eslint-disable-line react-hooks/exhaustive-deps
  const canEdit = ed && y.can.manage;
  return (
    <div className="space-y-3">
      {d.document && <p className="text-sm">Report uploaded: {d.document.name}</p>}
      {canEdit && !d.document && (
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-64 flex-1"><DocPicker churchId={churchId} id="tar-doc" label="Already have a report? Choose it" value={doc} onChange={setDoc} /></div>
          <button className="btn-ghost" disabled={!doc} onClick={() => run(() => api(`/api/compliance-years/${y.id}/documents`, { method: "PUT", body: { tar_document_id: doc } }), "Report attached")}>Use this report</button>
          <span className="text-sm text-slate-600">or</span>
          <button className="btn-accent" onClick={() => run(() => api(`/api/compliance-years/${y.id}/tar/draft`, { method: "POST" }), "Draft prepared from your records")}>{sections.length ? "Prepare a fresh draft" : "Prepare a draft from our records"}</button>
        </div>
      )}
      {sections.length > 0 && (
        <>
          <Alert kind="info">This draft is written only from the church&apos;s own records. Where the records do not say something, there is a [bracketed prompt] for the trustees to fill in. Nothing is invented. Check the Commission&apos;s guidance for what your report must include.</Alert>
          {sections.map((x) => (
            <div key={x.key}>
              <label htmlFor={`tar-${x.key}`} className="label">{x.heading} {x.evidence.length > 0 && <span className="text-xs font-normal text-slate-600">· from {x.evidence.map((e) => e.label ?? e.type.replace(/_/g, " ")).join(", ")}</span>}</label>
              <textarea id={`tar-${x.key}`} className="input min-h-24" readOnly={!canEdit} value={txt[x.key] ?? ""} onChange={(e) => setTxt({ ...txt, [x.key]: e.target.value })} />
            </div>
          ))}
          <div className="flex flex-wrap gap-2">
            {canEdit && <button className="btn-ghost" onClick={() => run(() => api(`/api/compliance-years/${y.id}/tar`, { method: "PUT", body: { sections: Object.entries(txt).map(([key, text]) => ({ key, text })) } }), "Report saved")}>Save report</button>}
            {canEdit && d.status !== "reviewed" && <button className="btn-primary" disabled={d.has_placeholders} title={d.has_placeholders ? "Fill in every bracketed prompt first" : undefined} onClick={() => run(() => api(`/api/compliance-years/${y.id}/tar/reviewed`, { method: "POST" }), "Report marked as reviewed")}>Mark as reviewed</button>}
            <button className="btn-ghost" onClick={() => downloadBlob(`/api/compliance-years/${y.id}/tar.docx`, `trustees-report-${y.year_end}.docx`)}>Download (Word)</button>
          </div>
          {d.has_placeholders && <p className="text-xs text-slate-600">Save your changes, then mark as reviewed once no [bracketed prompts] remain.</p>}
        </>
      )}
    </div>
  );
}

function Incidents({ y, s, churchId, run }: { y: Year; s: Step; churchId: string; run: (fn: () => Promise<unknown>, ok?: string) => Promise<boolean> }) {
  const d = s.data;
  const needDecl = y.duties.duties.some((x) => x.key === "serious_incident_declaration" && x.required);
  const [decl, setDecl] = useState(false);
  return (
    <div className="space-y-3">
      <p className="text-sm">Matters recorded for this year: {d.in_year} ({d.reported} reported to the Commission, {d.not_reportable} decided not reportable, {d.undecided} still under consideration). <Link className="underline" href={`/app/churches/${churchId}/governance#incidents`}>Serious incident log</Link></p>
      <p className="text-sm">The trustees are responsible for deciding whether something must be reported. SanctumSure records their decision; it does not make it. <a className="underline" href="https://www.gov.uk/guidance/how-to-report-a-serious-incident-in-your-charity" target="_blank" rel="noopener noreferrer">Commission guidance on serious incidents</a></p>
      {needDecl && s.status !== "done" && y.status === "open" && y.can.manage && (
        <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={decl} onChange={(e) => setDecl(e.target.checked)} />
          The trustees can declare in the annual return that there were no serious incidents during the year that should have been reported to the Commission but were not.</label>
      )}
      <Confirm y={y} s={s} run={run} needDate dateLabel="Date the trustees considered this" label="Serious incidents reviewed" extra={needDecl ? { declaration_confirmed: decl } : {}} />
    </div>
  );
}

type Appr = { trustees: number; needed: number; approved: number; changes_requested: number; met: boolean; by_trustee: { trustee_id: string; name: string; decision: string | null; comment: string | null }[] };
function Approval({ y, s, run }: { y: Year; s: Step; run: (fn: () => Promise<unknown>, ok?: string) => Promise<boolean> }) {
  const a: Appr = s.data as Appr;
  const [name, setName] = useState("");
  const [comment, setComment] = useState("");
  const mine = a.by_trustee.find((t) => t.trustee_id === y.can.my_trustee_id);
  return (
    <div className="space-y-3">
      <p className="text-sm">{a.approved} of {a.trustees} trustees have approved. {y.approval_rule === "all" ? "All trustees" : `A majority (${a.needed})`} must approve.</p>
      <ul className="text-sm">{a.by_trustee.map((t) => <li key={t.trustee_id}>{t.name}: {t.decision === "approved" ? "Approved" : t.decision === "changes_requested" ? `Asked for changes${t.comment ? `: ${t.comment}` : ""}` : "No decision yet"}</li>)}</ul>
      {y.status === "open" && y.can.manage && (
        <div className="flex flex-wrap items-center gap-3">
          <label className="text-sm">Approval needed from <select className="input inline-block w-auto" value={y.approval_rule} onChange={(e) => run(() => api(`/api/compliance-years/${y.id}/approval-rule`, { method: "PUT", body: { approval_rule: e.target.value } }))}><option value="majority">a majority of trustees</option><option value="all">all trustees</option></select></label>
          <button className="btn-primary" disabled={!y.ready_for_approval} onClick={() => run(() => api(`/api/compliance-years/${y.id}/request-approval`, { method: "POST" }), "Trustees have been asked to approve")}>Ask the trustees to approve</button>
        </div>
      )}
      {y.status === "awaiting_approval" && y.can.approve && mine?.decision !== "approved" && (
        <form className="space-y-3 rounded-md border border-navy-100 p-3" onSubmit={(e) => e.preventDefault()}>
          <p className="text-sm">You are approving the accounts, trustees&apos; report and annual return information for this year, as shown on this page (revision {y.revision}).</p>
          <Field id="ap-name" label={`Type your full name (${y.can.my_trustee_name})`}><input id="ap-name" className="input" value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <Field id="ap-c" label="Comment (needed if you ask for changes)"><input id="ap-c" className="input" value={comment} onChange={(e) => setComment(e.target.value)} /></Field>
          <div className="flex gap-2">
            <button className="btn-accent" onClick={() => run(() => api(`/api/compliance-years/${y.id}/approvals`, { body: { decision: "approved", signed_name: name, comment: comment || null, revision: y.revision } }), "Your approval is recorded")}>I approve</button>
            <button className="btn-ghost" onClick={() => run(() => api(`/api/compliance-years/${y.id}/approvals`, { body: { decision: "changes_requested", signed_name: name, comment: comment || null, revision: y.revision } }), "Your request for changes is recorded")}>Ask for changes</button>
          </div>
        </form>
      )}
    </div>
  );
}

function Submission({ y, s, run }: { y: Year; s: Step; run: (fn: () => Promise<unknown>, ok?: string) => Promise<boolean> }) {
  const [f, setF] = useState({ submitted_on: "", reference: "", confirm: false });
  if (s.status !== "ready" && s.status !== "blocked") return null;
  if (y.status !== "approved") return <p className="text-sm text-slate-600">Available once the trustees have approved.</p>;
  if (!y.can.manage) return null;
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); run(() => api(`/api/compliance-years/${y.id}/submission`, { body: { submitted_on: f.submitted_on, reference: f.reference, confirm_filed_by_church: f.confirm } }), "Filing recorded"); }}>
      <p className="text-sm">File the annual return and upload the documents through the <a className="underline" href="https://www.gov.uk/guidance/prepare-a-charity-annual-return" target="_blank" rel="noopener noreferrer">Charity Commission&apos;s online service</a>. SanctumSure does not file for you. Then record the details here.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field id="sub-on" label="Date filed"><input id="sub-on" type="date" className="input" required value={f.submitted_on} onChange={(e) => setF({ ...f, submitted_on: e.target.value })} /></Field>
        <Field id="sub-ref" label="Submission reference from the Commission"><input id="sub-ref" className="input" required value={f.reference} onChange={(e) => setF({ ...f, reference: e.target.value })} /></Field>
      </div>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.checked })} /> I confirm the church filed this through the Charity Commission&apos;s online service</label>
      <button className="btn-primary">Record filing</button>
    </form>
  );
}
