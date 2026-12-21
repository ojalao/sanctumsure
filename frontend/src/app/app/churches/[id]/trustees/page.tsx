"use client";
import { Fragment, useEffect, useState } from "react";
import { Alert, Field, Loading, StatusBadge } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useChurchId } from "@/lib/useChurchId";

type Trustee = { id: string; full_name: string; email: string | null; trustee_role: string | null; appointment_date: string | null; resignation_date: string | null; status: string; country_of_residence: string | null; details_confirmed_at: string | null; has_account?: boolean; date_of_birth?: string | null; home_address?: string | null };

function TrusteeEditor({ t, churchId, canPrivate, onDone }: { t: Trustee; churchId: string; canPrivate: boolean; onDone: (msg: string | null) => void }) {
  const [e, setE] = useState({ full_name: t.full_name, email: t.email ?? "", trustee_role: t.trustee_role ?? "", appointment_date: t.appointment_date ?? "",
    country_of_residence: t.country_of_residence ?? "", resignation_date: t.resignation_date ?? "", ...(canPrivate ? { date_of_birth: t.date_of_birth ?? "", home_address: t.home_address ?? "" } : {}) });
  const [err, setErr] = useState<string | null>(null);
  const save = async (ev: React.FormEvent) => {
    ev.preventDefault(); setErr(null);
    try {
      await api(`/api/churches/${churchId}/trustees/${t.id}`, { method: "PATCH", body: Object.fromEntries(Object.entries(e).map(([k, v]) => [k, v || null])) });
      onDone(e.resignation_date ? `${t.full_name}'s resignation is recorded.` : "Trustee details saved. If you changed details the Commission needs, the trustee will be asked to confirm them again.");
    } catch (x) { setErr(errorText(x)); }
  };
  const field = (k: keyof typeof e, label: string, type = "text") => (
    <Field id={`e-${t.id}-${k}`} label={label}><input id={`e-${t.id}-${k}`} type={type} className="input" value={e[k] ?? ""} onChange={(x) => setE({ ...e, [k]: x.target.value })} /></Field>);
  return (
    <form onSubmit={save} className="grid gap-3 bg-navy-50 p-3 md:grid-cols-3">
      {err && <div className="md:col-span-3"><Alert kind="error">{err}</Alert></div>}
      {field("full_name", "Full legal name")}{field("email", "Email", "email")}{field("trustee_role", "Role")}
      {field("appointment_date", "Appointed", "date")}{field("country_of_residence", "Country of residence")}
      {field("resignation_date", "Resigned on (leave empty if still serving)", "date")}
      {canPrivate && field("date_of_birth" as keyof typeof e, "Date of birth (private)", "date")}
      {canPrivate && <div className="md:col-span-2">{field("home_address" as keyof typeof e, "Home address (private)")}</div>}
      <div className="flex gap-2 md:col-span-3"><button className="btn-primary" type="submit">Save</button><button type="button" className="btn-ghost" onClick={() => onDone(null)}>Cancel</button></div>
    </form>
  );
}
const EMPTY = { full_name: "", email: "", trustee_role: "Trustee", appointment_date: "", date_of_birth: "", home_address: "", country_of_residence: "United Kingdom" };

export default function Trustees() {
  const id = useChurchId();
  const [rows, setRows] = useState<Trustee[] | null>(null);
  const [f, setF] = useState(EMPTY);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const load = () => api<Trustee[]>(`/api/churches/${id}/trustees`).then(setRows).catch((e) => setErr(errorText(e)));
  useEffect(() => { load(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  async function add(e: React.FormEvent) {
    e.preventDefault(); setErr(null);
    try { await api(`/api/churches/${id}/trustees`, { body: Object.fromEntries(Object.entries(f).map(([k, v]) => [k, v || null])) }); setF(EMPTY); load(); }
    catch (e) { setErr(errorText(e)); }
  }
  async function invite(t: Trustee) {
    setErr(null); setMsg(null);
    try {
      const r = await api<{ email: string; dev_token?: string }>(`/api/churches/${id}/trustees/${t.id}/invite`, { method: "POST" });
      setMsg(`Invitation sent to ${r.email}. ${t.full_name} can then confirm their details, make their declarations and approve the application.` + (r.dev_token ? ` (Demo environment: no email is sent. Invitation link: /accept-invite?token=${r.dev_token})` : ""));
    } catch (e) { setErr(errorText(e)); }
  }
  if (!rows) return <Loading />;
  const canPrivate = rows.some((r) => "home_address" in r);
  return (
    <div className="space-y-6">
      <div><h1 className="h1">Trustees</h1><p className="mt-1 max-w-3xl text-sm text-slate-700">The Charity Commission asks for each trustee&apos;s name, date of birth and address when you register. Dates of birth and home addresses are private: only people with permission can see them, and they never appear in reports. Invite each trustee to their own account so they can confirm their details, make their declarations and approve the registration application themselves.</p></div>
      {err && <Alert kind="error">{err}</Alert>}
      {msg && <Alert kind="success">{msg}</Alert>}
      <div className="overflow-x-auto rounded-xl border border-navy-100 bg-white">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">Trustee register</caption>
          <thead className="bg-navy-50 text-navy-900"><tr><th className="p-3">Name</th><th className="p-3">Role</th><th className="p-3">Appointed</th><th className="p-3">Lives in</th>{canPrivate && <th className="p-3">Date of birth (private)</th>}<th className="p-3">Status</th><th className="p-3">Account</th><th className="p-3"><span className="sr-only">Edit</span></th></tr></thead>
          <tbody>{rows.map((t) => (
            <Fragment key={t.id}><tr className={`border-t border-navy-100 ${t.status === "resigned" ? "text-slate-500" : ""}`}><td className="p-3 font-medium">{t.full_name}<br /><span className="text-xs text-slate-600">{t.email}</span></td><td className="p-3">{t.trustee_role}</td><td className="p-3">{t.appointment_date ?? "Not recorded"}</td><td className="p-3">{t.country_of_residence ?? "Not recorded"}</td>{canPrivate && <td className="p-3">{t.date_of_birth ?? "Not recorded"}</td>}<td className="p-3">{t.status === "resigned" ? <StatusBadge light="grey" text={`Resigned ${t.resignation_date ?? ""}`} /> : <StatusBadge light={t.details_confirmed_at ? "green" : "amber"} text={t.details_confirmed_at ? "Confirmed by trustee" : "Awaiting trustee confirmation"} />}</td><td className="p-3">{t.has_account ? "Has an account" : t.status === "resigned" ? <span className="text-xs">—</span> : t.email ? <button className="text-sm underline" onClick={() => invite(t)} aria-label={`Invite ${t.full_name}`}>Invite</button> : <span className="text-xs text-slate-600">Add an email to invite</span>}</td>
              <td className="p-3"><button className="text-sm underline" aria-expanded={editing === t.id} aria-label={`Edit ${t.full_name}`} onClick={() => setEditing(editing === t.id ? null : t.id)}>Edit</button></td></tr>
              {editing === t.id && <tr><td colSpan={8}><TrusteeEditor t={t} churchId={id} canPrivate={canPrivate} onDone={(m) => { setEditing(null); if (m) { setMsg(m); load(); } }} /></td></tr>}</Fragment>
          ))}{rows.length === 0 && <tr><td className="p-3" colSpan={8}>No trustees recorded yet.</td></tr>}</tbody>
        </table>
      </div>
      <form onSubmit={add} className="card grid gap-4 sm:grid-cols-2">
        <h2 className="h2 sm:col-span-2">Add a trustee</h2>
        <Field id="fn" label="Full legal name"><input id="fn" className="input" required value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
        <Field id="te" label="Email"><input id="te" type="email" className="input" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
        <Field id="tr" label="Role"><input id="tr" className="input" value={f.trustee_role} onChange={(e) => setF({ ...f, trustee_role: e.target.value })} /></Field>
        <Field id="ta" label="Appointment date"><input id="ta" type="date" className="input" value={f.appointment_date} onChange={(e) => setF({ ...f, appointment_date: e.target.value })} /></Field>
        <Field id="td" label="Date of birth (private)"><input id="td" type="date" className="input" value={f.date_of_birth} onChange={(e) => setF({ ...f, date_of_birth: e.target.value })} /></Field>
        <Field id="tc" label="Country of residence"><input id="tc" className="input" value={f.country_of_residence} onChange={(e) => setF({ ...f, country_of_residence: e.target.value })} /></Field>
        <div className="sm:col-span-2"><Field id="th" label="Home address (private)"><textarea id="th" className="input" rows={2} value={f.home_address} onChange={(e) => setF({ ...f, home_address: e.target.value })} /></Field></div>
        <div><button className="btn-primary">Add trustee</button></div>
      </form>
    </div>
  );
}
