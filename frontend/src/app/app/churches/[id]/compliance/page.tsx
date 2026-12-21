"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { fmtDate } from "@/components/compliance";
import { Alert, Field, Loading, Progress, StatusBadge } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import type { Light } from "@/lib/types";
import { useChurchId } from "@/lib/useChurchId";

type YearRow = { id: string; year_end: string; status: string; progress: number; deadline: string | null; days_to_deadline: number | null; light: string; detail: string };
type List = { years: YearRow[]; registered: boolean; suggested_year_end: string | null; can_manage: boolean };
type Settings = { recipient_user_ids: string[]; email_reminders: boolean; policy_review_months: number | null; people: { user_id: string; name: string; role: string }[]; default_roles: string[] };
const LIGHT: Record<string, Light> = { done: "green", waiting: "amber", outstanding: "red", not_started: "grey" };
const STATUS: Record<string, string> = { open: "In progress", awaiting_approval: "Waiting for trustee approval", approved: "Approved by trustees", submitted: "Filed", archived: "Complete" };

export default function Compliance() {
  const id = useChurchId();
  const [l, setL] = useState<List | null>(null);
  const [s, setS] = useState<Settings | null>(null);
  const [ye, setYe] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const load = async () => {
    try {
      const r = await api<List>(`/api/churches/${id}/compliance/years`);
      setL(r); setYe((v) => v || r.suggested_year_end || "");
      setS(await api<Settings>(`/api/churches/${id}/compliance/settings`));
    } catch (e) { setErr(errorText(e)); }
  };
  useEffect(() => { load(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  async function open(e: React.FormEvent) {
    e.preventDefault(); setErr(null);
    try {
      const r = await api<{ id: string }>(`/api/churches/${id}/compliance/years`, { body: { year_end: ye } });
      window.location.href = `/app/churches/${id}/compliance/${r.id}`;
    } catch (e) { setErr(errorText(e)); }
  }
  async function saveSettings(next: Settings) {
    setErr(null); setMsg(null);
    try {
      setS(await api<Settings>(`/api/churches/${id}/compliance/settings`, { method: "PUT", body: { recipient_user_ids: next.recipient_user_ids, email_reminders: next.email_reminders, policy_review_months: next.policy_review_months } }));
      setMsg("Reminder settings saved");
    } catch (e) { setErr(errorText(e)); }
  }
  if (!l) return err ? <Alert kind="error">{err}</Alert> : <Loading />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="h1">Annual compliance</h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-700">
          Each financial year has a 16-step checklist: confirm your records, add the accounts, prepare the trustees&apos; report and annual return information, review safeguarding, conflicts and serious incidents, get the trustees&apos; approval, then record the filing.
          {l.registered ? " Deadlines are worked out from your financial year end using the rules in force for that year." : " While the church is not registered there is nothing to file with the Charity Commission, but keeping these records is good practice and prepares you for registration."}
        </p>
      </div>
      {err && <Alert kind="error">{err}</Alert>}
      {msg && <Alert kind="success">{msg}</Alert>}

      <section aria-labelledby="years-h" className="space-y-3">
        <h2 id="years-h" className="h2">Compliance years</h2>
        {l.years.length === 0 && <p className="text-sm text-slate-700">No year opened yet.</p>}
        <ul className="grid gap-3 md:grid-cols-2">
          {l.years.map((y) => (
            <li key={y.id} className="card">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-semibold"><Link className="underline" href={`/app/churches/${id}/compliance/${y.id}`}>Year ended {fmtDate(y.year_end)}</Link></h3>
                <StatusBadge light={LIGHT[y.light] ?? "grey"} text={STATUS[y.status] ?? y.status} />
              </div>
              <p className="mt-1 text-sm text-slate-700">{y.detail}</p>
              <div className="mt-3"><Progress value={y.progress} /></div>
              <p className="mt-1 text-xs text-slate-600">{y.progress}% of steps complete{y.deadline ? ` · Commission deadline ${fmtDate(y.deadline)}` : ""}</p>
            </li>
          ))}
        </ul>
        {l.can_manage && (
          <form onSubmit={open} className="card flex flex-wrap items-end gap-3">
            <Field id="ye" label="Open a year for the financial year ending" hint="Usually your most recent year end."><input id="ye" type="date" className="input" required value={ye} onChange={(e) => setYe(e.target.value)} /></Field>
            <button className="btn-accent">Open year</button>
          </form>
        )}
      </section>

      {s && (
        <section aria-labelledby="rem-h" className="card space-y-3">
          <h2 id="rem-h" className="h2">Reminders</h2>
          <p className="text-sm text-slate-700">SanctumSure sends reminders 90, 60, 30 and 14 days before a filing deadline, on the day, and if it is overdue. Policy reviews and insurance renewals are reminded 60 and 30 days before, on the day and 14 days after. If nobody is chosen below, reminders go to the church administrator, secretary and compliance officer (and the treasurer for accounts and insurance).</p>
          <fieldset disabled={!l.can_manage}>
            <legend className="label">Send reminders to</legend>
            <ul className="grid gap-1 sm:grid-cols-2">
              {s.people.map((p) => (
                <li key={p.user_id}><label className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={s.recipient_user_ids.includes(p.user_id)}
                    onChange={(e) => setS({ ...s, recipient_user_ids: e.target.checked ? [...s.recipient_user_ids, p.user_id] : s.recipient_user_ids.filter((x) => x !== p.user_id) })} />
                  {p.name} <span className="text-xs text-slate-600">({p.role.replace(/_/g, " ")})</span></label></li>
              ))}
            </ul>
            <label className="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={s.email_reminders} onChange={(e) => setS({ ...s, email_reminders: e.target.checked })} /> Also send reminders by email</label>
            {l.can_manage && <button type="button" className="btn-primary mt-3" onClick={() => saveSettings(s)}>Save reminder settings</button>}
          </fieldset>
        </section>
      )}
    </div>
  );
}
