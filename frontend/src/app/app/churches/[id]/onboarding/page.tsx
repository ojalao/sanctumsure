"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Alert, Field, Loading } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useChurchId } from "@/lib/useChurchId";

type Profile = Record<string, string | number | boolean | null>;
type State = { steps: { step: number; title: string }[]; current_step: number; completed_at: string | null; profile: Profile; missing: string[] };

const STRUCTURES = [
  ["unincorporated_association", "Unincorporated association", "Most common for churches: members, a constitution, no company or CIO registration."],
  ["trust", "Trust", "Governed by a trust deed, often with property held by trustees."],
  ["cio", "Charitable incorporated organisation (CIO)", "A CIO always has to be registered with the Charity Commission."],
  ["charitable_company", "Charitable company", "Registered at Companies House and limited by guarantee."],
  ["unknown", "I am not sure", "That is fine. The eligibility check will tell you what to find out."],
];

export default function Onboarding() {
  const id = useChurchId();
  const { meta } = useSession();
  const [s, setS] = useState<State | null>(null);
  const [step, setStep] = useState(2);
  const [p, setP] = useState<Profile>({});
  const [msg, setMsg] = useState<{ kind: "error" | "success"; text: string } | null>(null);
  const [invite, setInvite] = useState({ email: "", role: "church_trustee" });

  useEffect(() => {
    api<State>(`/api/churches/${id}/onboarding`).then((st) => { setS(st); setP(st.profile); setStep(st.completed_at ? 11 : Math.min(Math.max(st.current_step, 2), 12)); });
  }, [id]);
  if (!s) return <Loading />;

  const v = (k: string) => (p[k] ?? "") as string;
  const set = (k: string, val: unknown) => setP({ ...p, [k]: val as never });
  const changed = () => Object.fromEntries(Object.entries(p).filter(([k, val]) => val !== s.profile[k]));

  async function save(next?: number) {
    setMsg(null);
    try {
      const body: Record<string, unknown> = { ...changed(), step: Math.max(step, next ?? step) };
      for (const k of Object.keys(body)) if (body[k] === "") body[k] = null;
      const r = await api<{ current_step: number; profile: Profile; missing: string[] }>(`/api/churches/${id}/onboarding`, { method: "PATCH", body });
      setS({ ...s!, current_step: r.current_step, profile: r.profile, missing: r.missing });
      setP(r.profile);
      if (next) setStep(next);
      setMsg({ kind: "success", text: "Saved. You can leave and come back at any time." });
    } catch (e) { setMsg({ kind: "error", text: errorText(e) }); }
  }
  async function complete() {
    try { await save(); await api(`/api/churches/${id}/onboarding/complete`, { method: "POST" }); setS({ ...s!, completed_at: new Date().toISOString() }); setStep(12); }
    catch (e) { setMsg({ kind: "error", text: errorText(e) }); }
  }
  async function sendInvite() {
    try { await api(`/api/orgs/${id}/invitations`, { body: invite }); setMsg({ kind: "success", text: `Invitation sent to ${invite.email}.` }); setInvite({ ...invite, email: "" }); }
    catch (e) { setMsg({ kind: "error", text: errorText(e) }); }
  }
  const radio = (k: string, opts: [string, string, string?][]) => (
    <fieldset className="space-y-2"><legend className="sr-only">{k}</legend>
      {opts.map(([val, label, hint]) => (
        <label key={val} className={`flex cursor-pointer gap-3 rounded-md border p-3 text-sm ${String(p[k]) === val ? "border-accent-700 bg-accent-50" : "border-slate-200 bg-white"}`}>
          <input type="radio" name={k} className="mt-1" checked={String(p[k]) === val} onChange={() => set(k, val === "true" ? true : val === "false" ? false : val)} />
          <span><span className="font-medium">{label}</span>{hint && <span className="block text-slate-600">{hint}</span>}</span>
        </label>
      ))}
    </fieldset>
  );

  const bodies = meta.denomination_bodies;
  const conds = meta.affiliation_conditions.filter((c) => !c.applies_to_bodies || c.applies_to_bodies.includes(v("denomination_body_key")));

  const panels: Record<number, React.ReactNode> = {
    2: (<div className="grid gap-4 sm:grid-cols-2">
      <div className="sm:col-span-2"><Field id="ln" label="Legal name of the church" hint="As it appears in your governing document."><input id="ln" className="input" value={v("legal_name")} onChange={(e) => set("legal_name", e.target.value)} /></Field></div>
      <div className="sm:col-span-2"><Field id="wn" label="Other names the church is known by (optional)"><input id="wn" className="input" value={v("working_names")} onChange={(e) => set("working_names", e.target.value)} /></Field></div>
      <Field id="a1" label="Address line 1"><input id="a1" className="input" autoComplete="address-line1" value={v("address_line1")} onChange={(e) => set("address_line1", e.target.value)} /></Field>
      <Field id="a2" label="Address line 2 (optional)"><input id="a2" className="input" autoComplete="address-line2" value={v("address_line2")} onChange={(e) => set("address_line2", e.target.value)} /></Field>
      <Field id="tw" label="Town or city"><input id="tw" className="input" value={v("town")} onChange={(e) => set("town", e.target.value)} /></Field>
      <Field id="pc" label="Postcode"><input id="pc" className="input" autoComplete="postal-code" value={v("postcode")} onChange={(e) => set("postcode", e.target.value)} /></Field>
      <Field id="co" label="Country where the church is based"><select id="co" className="input" value={v("country")} onChange={(e) => set("country", e.target.value)}>
        <option value="">Select…</option><option value="england">England</option><option value="wales">Wales</option><option value="scotland">Scotland</option><option value="northern_ireland">Northern Ireland</option><option value="other">Outside the UK</option></select></Field>
    </div>),
    3: (<div className="space-y-4">
      {radio("is_independent", [["true", "Independent church", "Not part of a denomination or network."], ["false", "Part of a denomination, union or network"]])}
      {p.is_independent === false && (<>
        <Field id="dn" label="Which body is the church connected with?" hint="Only some bodies are covered by the church exception. Choose 'Other' if yours is not listed.">
          <select id="dn" className="input" value={v("denomination_body_key")} onChange={(e) => { const b = bodies.find((x) => x.key === e.target.value); setP({ ...p, denomination_body_key: e.target.value, denomination_name: b?.name ?? (p.denomination_name as string) ?? "" }); }}>
            <option value="">Select…</option>{bodies.map((b) => <option key={b.key} value={b.key}>{b.name}</option>)}<option value="other">Other denomination or network</option>
          </select></Field>
        {v("denomination_body_key") === "other" && <Field id="dnn" label="Name of the denomination or network"><input id="dnn" className="input" value={v("denomination_name")} onChange={(e) => set("denomination_name", e.target.value)} /></Field>}
        {v("denomination_body_key") && v("denomination_body_key") !== "other" && (<div><p className="label">Which of these applies to the church?</p>{radio("affiliation_condition", [...conds.map((c) => [c.key, c.label] as [string, string]), ["none", "None of these"], ["unsure", "I am not sure"]])}</div>)}
      </>)}
    </div>),
    4: (<div className="grid gap-4 sm:grid-cols-2">
      <Field id="em" label="Church contact email"><input id="em" type="email" className="input" value={v("email")} onChange={(e) => set("email", e.target.value)} /></Field>
      <Field id="ph" label="Phone (optional)"><input id="ph" className="input" value={v("phone")} onChange={(e) => set("phone", e.target.value)} /></Field>
      <Field id="ws" label="Website (optional)"><input id="ws" className="input" value={v("website")} onChange={(e) => set("website", e.target.value)} /></Field>
      <Field id="de" label="Date established (optional)"><input id="de" type="date" className="input" value={v("date_established")} onChange={(e) => set("date_established", e.target.value)} /></Field>
      <div className="sm:col-span-2"><p className="label">Is the church wholly or mainly concerned with the advancement of religion?</p>{radio("wholly_or_mainly_religion", [["true", "Yes"], ["false", "No, it mainly does other charitable work"]])}</div>
    </div>),
    5: radio("legal_structure", STRUCTURES as [string, string, string][]),
    6: (<div className="space-y-4">
      {radio("separate_charity", [["yes", "It is a separate charity", "It has its own trustees, governing document and funds."], ["no", "It is part of another charity", "For example a branch of a larger registered charity."], ["unsure", "I am not sure"]])}
      {p.separate_charity === "no" && <div className="grid gap-4 sm:grid-cols-2"><Field id="pn" label="Name of the other charity"><input id="pn" className="input" value={v("parent_charity_name")} onChange={(e) => set("parent_charity_name", e.target.value)} /></Field><Field id="pnum" label="Its charity number, if known"><input id="pnum" className="input" value={v("parent_charity_number")} onChange={(e) => set("parent_charity_number", e.target.value)} /></Field></div>}
      <div><p className="label">Is the church already registered with the Charity Commission?</p>{radio("already_registered", [["true", "Yes"], ["false", "No"]])}</div>
      {p.already_registered === true && <Field id="cn" label="Registered charity number" hint="6 to 8 digits."><input id="cn" className="input" inputMode="numeric" value={v("charity_number")} onChange={(e) => set("charity_number", e.target.value)} /></Field>}
    </div>),
    7: (<div className="grid gap-4 sm:grid-cols-2">
      <div className="sm:col-span-2"><Field id="inc" label="Gross annual income (£)" hint="Total income for the last financial year before any spending: collections, donations, Gift Aid, lettings, grants. An estimate is fine for now."><input id="inc" className="input" inputMode="decimal" value={v("estimated_annual_income")} onChange={(e) => set("estimated_annual_income", e.target.value.replace(/[^0-9.]/g, ""))} /></Field></div>
      <Field id="fyd" label="Financial year end: day"><input id="fyd" className="input" inputMode="numeric" value={v("financial_year_end_day")} onChange={(e) => set("financial_year_end_day", e.target.value ? Number(e.target.value) : "")} /></Field>
      <Field id="fym" label="Financial year end: month"><select id="fym" className="input" value={v("financial_year_end_month")} onChange={(e) => set("financial_year_end_month", e.target.value ? Number(e.target.value) : "")}><option value="">Select…</option>{["January","February","March","April","May","June","July","August","September","October","November","December"].map((m, i) => <option key={m} value={i + 1}>{m}</option>)}</select></Field>
    </div>),
    8: <Field id="nt" label="How many trustees does the church have?" hint="Trustees are the people responsible for running the charity, sometimes called deacons, elders or the church council."><input id="nt" className="input max-w-[8rem]" inputMode="numeric" value={v("number_of_trustees")} onChange={(e) => set("number_of_trustees", e.target.value ? Number(e.target.value) : "")} /></Field>,
    9: <Alert kind="info">Document upload arrives in Phase 2 of the build. For now, gather your constitution or trust deed, the last three years of accounts, and your safeguarding policy. You can continue without uploading.</Alert>,
    10: (<div className="space-y-3">
      <p className="text-sm">Invite other church representatives, such as trustees, the treasurer or secretary. Each person gets their own login.</p>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="sm:col-span-2"><Field id="ie" label="Email address"><input id="ie" type="email" className="input" value={invite.email} onChange={(e) => setInvite({ ...invite, email: e.target.value })} /></Field></div>
        <Field id="ir" label="Role"><select id="ir" className="input" value={invite.role} onChange={(e) => setInvite({ ...invite, role: e.target.value })}>{["church_trustee", "church_secretary", "treasurer", "compliance_officer", "church_admin", "read_only"].map((r) => <option key={r} value={r}>{meta.roles[r]}</option>)}</select></Field>
      </div>
      <button type="button" className="btn-ghost" disabled={!invite.email} onClick={sendInvite}>Send invitation</button>
    </div>),
    11: (<div className="space-y-3">
      {s.missing.length ? <Alert kind="warning">Still needed before you can finish: {s.missing.join(", ")}.</Alert> : <Alert kind="success">Everything required has been entered.</Alert>}
      <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">{Object.entries(p).filter(([, val]) => val !== null && val !== "").map(([k, val]) => <div key={k}><dt className="text-slate-600">{k.replaceAll("_", " ")}</dt><dd className="font-medium">{String(val)}</dd></div>)}</dl>
    </div>),
    12: s.completed_at ? (<div className="space-y-3"><Alert kind="success">Onboarding is complete.</Alert><Link href={`/app/churches/${id}/eligibility`} className="btn-accent">Next: check registration eligibility</Link></div>)
      : (<div className="space-y-3"><p className="text-sm">Confirm that the information is correct to the best of your knowledge.</p><button className="btn-accent" onClick={complete}>Complete onboarding</button></div>),
  };

  return (
    <div className="grid gap-6 lg:grid-cols-[220px_1fr]">
      <nav aria-label="Onboarding steps"><ol className="space-y-1 text-sm">
        {s.steps.map((st) => (
          <li key={st.step}><button disabled={st.step === 1} onClick={() => setStep(st.step)} aria-current={st.step === step ? "step" : undefined}
            className={`w-full rounded px-2 py-1.5 text-left ${st.step === step ? "bg-navy-900 text-white" : st.step <= s.current_step ? "text-navy-900 hover:bg-navy-100" : "text-slate-500 hover:bg-navy-100"}`}>
            {st.step <= s.current_step || st.step === 1 ? "✓ " : ""}{st.step}. {st.title}</button></li>
        ))}
      </ol></nav>
      <section className="card space-y-5">
        <div><p className="text-xs font-semibold uppercase text-accent-700">Step {step} of 12</p><h1 className="h1">{s.steps[step - 1].title}</h1></div>
        {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
        {panels[step]}
        {step < 12 && (
          <div className="flex flex-wrap gap-3 border-t border-navy-100 pt-4">
            {step > 2 && <button className="btn-ghost" onClick={() => setStep(step - 1)}>Back</button>}
            <button className="btn-primary" onClick={() => save(step + 1)}>Save and continue</button>
            <button className="btn-ghost" onClick={() => save()}>Save and finish later</button>
          </div>
        )}
      </section>
    </div>
  );
}
