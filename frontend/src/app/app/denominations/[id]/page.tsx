"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { Alert, Field, Loading, Progress, StatusBadge } from "@/components/ui";
import { api, downloadBlob, errorText } from "@/lib/api";

type Support = { user_id: string; name: string; note: string | null } | null;
type Row = {
  id: string; name: string; unit: string; progress_percent: number; eligibility: string | null; onboarded: boolean; needs_professional_review: boolean;
  application_in_preparation: boolean; application_submitted: boolean; registered: boolean; registration_note: string | null;
  documents_outstanding: number; missing_documents: string[]; overdue: boolean; support: Support; has_users: boolean; invitation_pending: boolean;
};
type D = {
  organisation: { id: string; name: string; type: string }; totals: Record<string, number>; breakdown: Record<string, Record<string, number>>; churches: Row[];
  forecast: { exception_ends: string; months_left: number; not_yet_registered: number; needed_per_month: number; note: string };
  can: { import: boolean; message: boolean; create_units: boolean; assign_support: boolean };
};
type Org = { id: string; name: string; type: string; parent_id: string };
type Helper = { user_id: string; name: string; email: string; role: string };

const TILES: [string, string][] = [
  ["total", "Affiliated churches"], ["onboarded", "Onboarded"], ["not_onboarded", "Not yet onboarded"], ["eligibility_confirmed", "Eligibility confirmed"],
  ["application_in_preparation", "Applications in preparation"], ["application_submitted", "Applications submitted"], ["registered", "Registered"],
  ["documents_outstanding", "With documents outstanding"], ["overdue", "With overdue actions"], ["needs_professional_review", "Need professional review"],
];
const FILTERS: [string, string, (r: Row) => boolean][] = [
  ["all", "All churches", () => true],
  ["help", "Need help", (r) => r.overdue || r.needs_professional_review || r.progress_percent < 50],
  ["not_onboarded", "Not onboarded", (r) => !r.onboarded],
  ["docs", "Documents outstanding", (r) => r.documents_outstanding > 0],
  ["review", "Need professional review", (r) => r.needs_professional_review],
  ["no_users", "No one has signed in yet", (r) => !r.has_users],
];

export default function Denomination() {
  const { id } = useParams<{ id: string }>();
  const [d, setD] = useState<D | null>(null);
  const [units, setUnits] = useState<Org[]>([]);
  const [helpers, setHelpers] = useState<Helper[]>([]);
  const [msg, setMsg] = useState<{ k: "error" | "success"; t: string } | null>(null);
  const [filter, setFilter] = useState("help");
  const [q, setQ] = useState("");
  const [unit, setUnit] = useState("");

  const load = async () => {
    try {
      const dd = await api<D>(`/api/denominations/${id}/dashboard`);
      setD(dd);
      // The children endpoint returns every organisation below this one, so regions and districts are all here.
      setUnits((await api<Org[]>(`/api/orgs/${id}/children`)).filter((u) => u.type !== "church"));
      if (dd.can.assign_support) setHelpers(await api<Helper[]>(`/api/denominations/${id}/support-people`).catch(() => []));
    } catch (e) { setMsg({ k: "error", t: errorText(e) }); }
  };
  useEffect(() => { load(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  const rows = useMemo(() => {
    if (!d) return [];
    const f = FILTERS.find((x) => x[0] === filter)![2];
    return d.churches.filter((r) => f(r) && (!unit || r.unit === unit || r.unit.startsWith(unit + " / ")) && (!q || r.name.toLowerCase().includes(q.toLowerCase())));
  }, [d, filter, q, unit]);

  if (!d) return msg ? <Alert kind="error">{msg.t}</Alert> : <Loading />;
  const t = d.totals;
  const say = (k: "error" | "success", t: string) => { setMsg({ k, t }); window.scrollTo({ top: 0, behavior: "smooth" }); };

  async function exportAs(fmt: "csv" | "xlsx" | "pdf") {
    try { await downloadBlob(`/api/denominations/${id}/report.${fmt}`, `${d!.organisation.name} registration report.${fmt}`); }
    catch (e) { say("error", errorText(e)); }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div><h1 className="h1">{d.organisation.name}</h1><p className="text-sm capitalize text-slate-700">{d.organisation.type} overview</p></div>
        <div className="flex flex-wrap gap-2">
          {d.can.import && <Link href={`/app/denominations/${id}/import`} className="btn-primary">Import churches</Link>}
          <button className="btn-ghost" onClick={() => exportAs("xlsx")}>Export Excel</button>
          <button className="btn-ghost" onClick={() => exportAs("csv")}>Export CSV</button>
          <button className="btn-ghost" onClick={() => exportAs("pdf")}>Export PDF</button>
        </div>
      </div>
      {msg && <Alert kind={msg.k}>{msg.t}</Alert>}

      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-5">{TILES.map(([k, l]) => <li key={k} className="card p-4"><p className="text-2xl font-bold text-navy-900">{t[k] ?? 0}</p><p className="text-xs text-slate-700">{l}</p></li>)}</ul>

      <section className="card" aria-labelledby="fc-h">
        <h2 id="fc-h" className="h2">Getting ready for 31 March 2031</h2>
        <p className="mt-1 text-sm"><strong>{d.forecast.not_yet_registered}</strong> churches are not yet recorded as registered, with <strong>{d.forecast.months_left}</strong> months until the temporary church exception ends. To finish in time, about <strong>{d.forecast.needed_per_month}</strong> churches a month need to complete registration.</p>
        <p className="mt-1 text-xs text-slate-600">{d.forecast.note}</p>
      </section>

      <section className="card"><h2 className="h2">Breakdown by region and district</h2>
        <div className="mt-2 overflow-x-auto"><table className="w-full text-left text-sm"><caption className="sr-only">Progress by region and district</caption>
          <thead><tr className="bg-navy-50 align-bottom">{["Region / district", "Churches", "Onboarded", "Eligibility confirmed", "Applications in preparation", "Submitted", "Registered", "Documents outstanding", "Need review"].map((h, i) => <th key={h} className={`p-2 font-semibold ${i ? "text-right" : ""}`}>{h}</th>)}</tr></thead>
          <tbody>{Object.entries(d.breakdown).map(([u, c]) => <tr key={u} className="border-t border-navy-100"><td className="p-2 font-medium">{u}</td>{[c.total, c.onboarded, c.eligibility_confirmed, c.application_in_preparation, c.application_submitted, c.registered, c.documents_outstanding, c.needs_professional_review].map((v, i) => <td key={i} className="p-2 text-right tabular-nums">{v ?? 0}</td>)}</tr>)}</tbody></table></div>
      </section>

      <section className="card space-y-3" aria-labelledby="ch-h">
        <h2 id="ch-h" className="h2">Churches</h2>
        <div className="flex flex-wrap items-end gap-3">
          <Field id="fq" label="Search"><input id="fq" className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Church name" /></Field>
          <Field id="fu" label="Region or district"><select id="fu" className="input" value={unit} onChange={(e) => setUnit(e.target.value)}><option value="">All</option>{Object.keys(d.breakdown).map((u) => <option key={u} value={u}>{u}</option>)}</select></Field>
          <Field id="ff" label="Show"><select id="ff" className="input" value={filter} onChange={(e) => setFilter(e.target.value)}>{FILTERS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
          <p className="pb-2 text-sm text-slate-600" role="status">{rows.length} of {d.churches.length} churches</p>
        </div>
        <ul className="divide-y divide-navy-100">{rows.slice(0, 200).map((c) => <ChurchRow key={c.id} c={c} helpers={helpers} can={d.can} onDone={(m) => { say("success", m); load(); }} onError={(m) => say("error", m)} />)}</ul>
        {rows.length > 200 && <p className="text-sm text-slate-600">Showing the first 200. Narrow the search, or export the full list.</p>}
        {rows.length === 0 && <p className="text-sm">No churches match.</p>}
      </section>

      {d.can.message && <MessageComposer id={id} units={Object.keys(d.breakdown)} onDone={(m) => say("success", m)} onError={(m) => say("error", m)} />}
      {d.can.create_units && <CreateUnit id={id} name={d.organisation.name} units={units} onDone={(m) => { say("success", m); load(); }} onError={(m) => say("error", m)} />}
    </div>
  );
}

function ChurchRow({ c, helpers, can, onDone, onError }: { c: Row; helpers: Helper[]; can: D["can"]; onDone: (m: string) => void; onError: (m: string) => void }) {
  const [inviting, setInviting] = useState(false);
  const [email, setEmail] = useState("");
  async function assign(user_id: string) {
    try { await api(`/api/denominations/churches/${c.id}/support`, { method: "PUT", body: { user_id: user_id || null } }); onDone(user_id ? `Support person assigned to ${c.name}.` : `Support person removed from ${c.name}.`); }
    catch (e) { onError(errorText(e)); }
  }
  async function invite(e: React.FormEvent) {
    e.preventDefault();
    try {
      const r = await api<{ email: string; dev_token?: string }>(`/api/denominations/churches/${c.id}/invite-admin`, { body: { email } });
      setInviting(false); setEmail("");
      onDone(`Invitation sent to ${r.email} to manage ${c.name}.` + (r.dev_token ? ` (Demo environment: no email is sent. Invitation link: /accept-invite?token=${r.dev_token})` : ""));
    } catch (e) { onError(errorText(e)); }
  }
  return (
    <li className="grid gap-3 py-3 lg:grid-cols-[1fr_180px_220px]">
      <div>
        <Link href={`/app/churches/${c.id}`} className="font-medium underline-offset-2 hover:underline">{c.name}</Link>
        <p className="text-xs text-slate-600">{c.unit} · {c.eligibility ?? "Not yet assessed"}</p>
        <div className="mt-1 flex flex-wrap gap-1">
          {c.registered ? <StatusBadge light={c.registration_note?.startsWith("Declared") ? "amber" : "green"} text={c.registration_note?.startsWith("Declared") ? "Registered (declared)" : "Registered"} />
            : c.application_submitted ? <StatusBadge light="amber" text="Application submitted" />
            : c.application_in_preparation ? <StatusBadge light="amber" text="Application in preparation" />
            : <StatusBadge light={c.onboarded ? "amber" : "grey"} text={c.onboarded ? "Onboarded" : "Not onboarded"} />}
          {c.documents_outstanding > 0 && <span title={c.missing_documents.join(", ")}><StatusBadge light="red" text={`${c.documents_outstanding} key document${c.documents_outstanding === 1 ? "" : "s"} outstanding`} /></span>}
          {c.needs_professional_review && <StatusBadge light="red" text="Needs professional review" />}
          {c.overdue && <StatusBadge light="red" text="Overdue actions" />}
        </div>
        {c.invitation_pending && !inviting && <p className="mt-1 text-sm text-slate-700">Invitation sent, not yet accepted. <button className="underline" onClick={() => setInviting(true)}>Invite someone else</button></p>}
        {!c.has_users && !c.invitation_pending && can.assign_support && (inviting ? (
          <form onSubmit={invite} className="mt-2 flex flex-wrap items-end gap-2">
            <Field id={`ie-${c.id}`} label="Email of the person who will manage this church"><input id={`ie-${c.id}`} type="email" required className="input" value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
            <button className="btn-primary">Send invitation</button><button type="button" className="btn-ghost" onClick={() => setInviting(false)}>Cancel</button>
          </form>
        ) : <button className="mt-1 text-sm underline" onClick={() => setInviting(true)}>Nobody has an account yet. Invite someone to manage {c.name}</button>)}
      </div>
      <div className="flex items-center gap-2"><Progress value={c.progress_percent} /><span className="w-10 text-right text-sm">{c.progress_percent}%</span></div>
      {can.assign_support ? (
        <Field id={`sp-${c.id}`} label="Support person">
          <select id={`sp-${c.id}`} className="input" value={c.support?.user_id ?? ""} onChange={(e) => assign(e.target.value)}>
            <option value="">Nobody assigned</option>{helpers.map((h) => <option key={h.user_id} value={h.user_id}>{h.name}</option>)}
          </select>
        </Field>
      ) : <p className="text-sm">{c.support ? `Support: ${c.support.name}` : ""}</p>}
    </li>
  );
}

function MessageComposer({ id, units, onDone, onError }: { id: string; units: string[]; onDone: (m: string) => void; onError: (m: string) => void }) {
  const [f, setF] = useState({ audience: "not_onboarded", unit: units[0] ?? "", subject: "", body: "", send_email: true });
  async function send(e: React.FormEvent) {
    e.preventDefault();
    try {
      const r = await api<{ churches: number; recipients: number; churches_without_users: number }>(`/api/denominations/${id}/messages`, { body: f });
      setF({ ...f, subject: "", body: "" });
      onDone(`Message sent to ${r.recipients} people at ${r.churches} churches.` + (r.churches_without_users ? ` ${r.churches_without_users} of those churches have nobody signed up yet, so nobody there received it.` : ""));
    } catch (e) { onError(errorText(e)); }
  }
  return (
    <form onSubmit={send} className="card grid gap-4 sm:grid-cols-2" aria-labelledby="mc-h">
      <h2 id="mc-h" className="h2 sm:col-span-2">Send a message to churches</h2>
      <p className="text-sm text-slate-700 sm:col-span-2">It goes to each church&apos;s administrators, secretaries and compliance officers, as a notification in the app and, if you choose, by email.</p>
      <Field id="ma" label="Send to"><select id="ma" className="input" value={f.audience} onChange={(e) => setF({ ...f, audience: e.target.value })}>
        <option value="not_onboarded">Churches that have not finished onboarding</option><option value="needs_help">Churches that need help</option>
        <option value="documents_outstanding">Churches with documents outstanding</option><option value="unit">One region or district</option><option value="all">All churches</option></select></Field>
      {f.audience === "unit" && <Field id="mu" label="Region or district"><select id="mu" className="input" value={f.unit} onChange={(e) => setF({ ...f, unit: e.target.value })}>{units.map((u) => <option key={u} value={u}>{u}</option>)}</select></Field>}
      <div className="sm:col-span-2"><Field id="ms" label="Subject"><input id="ms" required minLength={3} className="input" value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} /></Field></div>
      <div className="sm:col-span-2"><Field id="mb" label="Message"><textarea id="mb" required minLength={3} rows={4} className="input" value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} /></Field></div>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.send_email} onChange={(e) => setF({ ...f, send_email: e.target.checked })} /> Also send by email</label>
      <div className="sm:col-span-2"><button className="btn-primary">Send message</button></div>
    </form>
  );
}

function CreateUnit({ id, name, units, onDone, onError }: { id: string; name: string; units: Org[]; onDone: (m: string) => void; onError: (m: string) => void }) {
  const [f, setF] = useState({ parent: "", type: "church", name: "" });
  async function create(e: React.FormEvent) {
    e.preventDefault();
    try { await api(`/api/orgs/${f.parent || id}/children`, { body: { type: f.type, name: f.name } }); setF({ ...f, name: "" }); onDone(`${f.name} created.`); }
    catch (e) { onError(errorText(e)); }
  }
  return (
    <form onSubmit={create} className="card grid gap-4 sm:grid-cols-4">
      <h2 className="h2 sm:col-span-4">Add a region, district or church</h2>
      <Field id="ct" label="Type"><select id="ct" className="input" value={f.type} onChange={(e) => setF({ ...f, type: e.target.value })}><option value="region">Region</option><option value="district">District</option><option value="church">Church</option></select></Field>
      <Field id="cp" label="Within"><select id="cp" className="input" value={f.parent} onChange={(e) => setF({ ...f, parent: e.target.value })}><option value="">{name}</option>{units.map((u) => <option key={u.id} value={u.id}>{u.name} ({u.type})</option>)}</select></Field>
      <Field id="cn" label="Name"><input id="cn" required className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
      <div className="flex items-end"><button className="btn-primary w-full">Create</button></div>
      <p className="hint sm:col-span-4">To add many churches at once, use <Link className="underline" href={`/app/denominations/${id}/import`}>Import churches</Link>.</p>
    </form>
  );
}
