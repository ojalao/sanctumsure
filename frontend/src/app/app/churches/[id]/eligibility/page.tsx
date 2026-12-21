"use client";
import { useEffect, useState } from "react";
import { Alert, Field, Loading, OUTCOME_HELP } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { Assessment } from "@/lib/types";
import { useChurchId } from "@/lib/useChurchId";

const CLASS: Record<string, string> = { legal_requirement: "Legal requirement", commission_guidance: "Charity Commission guidance", denominational_requirement: "Denominational requirement", good_practice: "Recommended good practice", platform_option: "Platform setting" };
const OUTCOMES = ["registration_required", "eligible_for_voluntary_registration", "currently_excepted_prepare_for_2031", "already_registered", "potentially_part_of_another_charity", "further_assessment_required", "outside_jurisdiction"];
const TONE: Record<string, string> = { registration_required: "border-red-300 bg-red-50", currently_excepted_prepare_for_2031: "border-amber-300 bg-amber-50", further_assessment_required: "border-amber-300 bg-amber-50", eligible_for_voluntary_registration: "border-emerald-300 bg-emerald-50", already_registered: "border-emerald-300 bg-emerald-50", potentially_part_of_another_charity: "border-amber-300 bg-amber-50", outside_jurisdiction: "border-slate-300 bg-slate-50" };

export default function Eligibility() {
  const id = useChurchId();
  const { meta } = useSession();
  const [hist, setHist] = useState<Assessment[] | null>(null);
  const [perms, setPerms] = useState<string[]>([]);
  const [q, setQ] = useState({ charitable_purposes_exclusive: "yes", governing_document_status: "complete", income_basis: "estimate", trustees_overseas: "0", multiple_property: "no" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [ov, setOv] = useState({ outcome: "", reason: "" });

  const load = () => api<Assessment[]>(`/api/churches/${id}/assessments`).then(setHist);
  useEffect(() => { load(); api<{ permissions: string[] }>(`/api/orgs/${id}/my-permissions`).then((r) => setPerms(r.permissions)); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  async function run() {
    setBusy(true); setErr(null);
    try {
      await api(`/api/churches/${id}/assessments`, { body: {
        charitable_purposes_exclusive: q.charitable_purposes_exclusive, governing_document_status: q.governing_document_status, income_basis: q.income_basis,
        trustees_overseas: Number(q.trustees_overseas || 0), property_arrangements: q.multiple_property === "yes" ? ["church_trustees", "other_trust"] : ["church_trustees"], use_profile: true } });
      await load();
    } catch (e) { setErr(errorText(e)); } finally { setBusy(false); }
  }
  async function override(aid: string) {
    try { await api(`/api/churches/${id}/assessments/${aid}/override`, { body: ov }); setOv({ outcome: "", reason: "" }); await load(); }
    catch (e) { setErr(errorText(e)); }
  }
  if (!hist) return <Loading />;
  const cur = hist.find((h) => h.is_current);
  const sel = (k: keyof typeof q, opts: [string, string][], label: string, hint?: string) => (
    <Field id={k} label={label} hint={hint}><select id={k} className="input" value={q[k]} onChange={(e) => setQ({ ...q, [k]: e.target.value })}>{opts.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
  );

  return (
    <div className="space-y-6">
      <div><h1 className="h1">Registration eligibility</h1><p className="mt-1 max-w-3xl text-sm text-slate-700">This check uses your church profile and the current rules for England and Wales to suggest your registration position. It explains its reasoning and links to the law and official guidance it relied on.</p></div>
      {err && <Alert kind="error">{err}</Alert>}

      <section className="card space-y-4" aria-labelledby="q"><h2 id="q" className="h2">A few more questions</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          {sel("charitable_purposes_exclusive", [["yes", "Yes"], ["no", "No"], ["unsure", "Not sure"]], "Are all of the church's purposes charitable?", "For example worship, teaching and pastoral care. Running a business for profit would not be.")}
          {sel("governing_document_status", [["complete", "Yes, a complete signed document"], ["incomplete", "Yes, but incomplete or out of date"], ["none", "No"]], "Does the church have a governing document?", "A constitution, trust deed or similar.")}
          {sel("income_basis", [["estimate", "An estimate"], ["last_financial_year", "From last year's accounts"]], "Is the income figure in your profile an estimate?")}
          {sel("multiple_property", [["no", "No"], ["yes", "Yes"]], "Is any church property held by more than one set of trustees?", "For example a denominational property trust holds the building.")}
          <Field id="to" label="How many trustees live outside the UK?"><input id="to" className="input max-w-[8rem]" inputMode="numeric" value={q.trustees_overseas} onChange={(e) => setQ({ ...q, trustees_overseas: e.target.value })} /></Field>
        </div>
        <button className="btn-accent" onClick={run} disabled={busy}>{busy ? "Checking…" : cur ? "Run the check again" : "Check eligibility"}</button>
      </section>

      {cur && (
        <section className={`rounded-xl border-2 p-5 ${TONE[cur.effective_outcome]}`} aria-labelledby="res" aria-live="polite">
          <p className="text-xs font-semibold uppercase">Result · {new Date(cur.assessed_at).toLocaleString("en-GB")} · rules v{Object.values(cur.rule_set_versions)[0]}</p>
          <h2 id="res" className="mt-1 text-xl font-bold">{cur.override ? cur.override.label : cur.result.label}</h2>
          <p className="mt-1 text-sm">{cur.override ? OUTCOME_HELP[cur.effective_outcome] : cur.result.summary}</p>
          {cur.override && <Alert kind="info">A professional reviewed this result and changed it from &ldquo;{cur.result.label}&rdquo;. Reason: {cur.override.reason}</Alert>}
          <h3 className="mt-4 font-semibold">Why</h3>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">{cur.result.reasons.map((r, i) => <li key={i}>{r.text}</li>)}</ul>
          {cur.result.after_exception_ends && <><h3 className="mt-4 font-semibold">When the exception ends</h3><p className="text-sm">{cur.result.after_exception_ends}</p></>}
          {cur.result.flags.length > 0 && <><h3 className="mt-4 font-semibold">Things to check</h3><ul className="mt-1 list-disc space-y-1 pl-5 text-sm">{cur.result.flags.map((f, i) => <li key={i}>{f}</li>)}</ul></>}
          <h3 className="mt-4 font-semibold">Sources</h3>
          <ul className="mt-1 space-y-1 text-sm">{cur.result.citations.map((c) => <li key={c.rule_key}><a className="text-accent-700 underline" href={c.url} target="_blank" rel="noopener noreferrer">{c.title}</a> <span className="text-xs text-slate-600">({CLASS[c.classification] ?? c.classification})</span></li>)}</ul>
          <p className="mt-4 text-xs text-slate-700">{cur.result.disclaimer}</p>
          {perms.includes("assessment.override") && (
            <div className="mt-4 space-y-2 rounded-md border border-slate-300 bg-white p-3">
              <h3 className="font-semibold">Professional review</h3>
              <p className="text-xs">As an authorised professional you may record a different outcome. The original result is kept for audit.</p>
              <select aria-label="Outcome" className="input" value={ov.outcome} onChange={(e) => setOv({ ...ov, outcome: e.target.value })}><option value="">Choose outcome…</option>{OUTCOMES.map((o) => <option key={o} value={o}>{o.replaceAll("_", " ")}</option>)}</select>
              <textarea aria-label="Reason" className="input" rows={3} placeholder="Documented reason (at least 20 characters)" value={ov.reason} onChange={(e) => setOv({ ...ov, reason: e.target.value })} />
              <button className="btn-primary" disabled={!ov.outcome || ov.reason.length < 20} onClick={() => override(cur.id)}>Record professional outcome</button>
            </div>
          )}
        </section>
      )}

      {hist.length > 1 && (
        <section className="card"><h2 className="h2">Earlier checks</h2>
          <ul className="mt-2 divide-y text-sm">{hist.filter((h) => !h.is_current).map((h) => <li key={h.id} className="py-2">{new Date(h.assessed_at).toLocaleString("en-GB")}: {h.result.label}</li>)}</ul>
        </section>
      )}
      <p className="text-xs text-slate-600">{meta.product_name} does not submit anything to the Charity Commission. Registration applications are made through the Commission&apos;s own online service.</p>
    </div>
  );
}
