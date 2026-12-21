"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Alert, Field, Loading, StatusBadge } from "@/components/ui";
import { api, errorText } from "@/lib/api";

type Self = { id: string; full_name: string; previous_names: string | null; email: string | null; phone: string | null; date_of_birth: string | null; home_address: string | null; country_of_residence: string | null; trustee_role: string | null; appointment_date: string | null; details_confirmed_at: string | null };
type Task = {
  church: { id: string; name: string }; trustee: Self;
  tasks: { confirm_details: boolean; eligibility_declaration: boolean; conflicts_declaration: boolean; approve_application: boolean };
  declarations: Record<string, { outcome: string; declared_at: string }>;
  application: { id: string; status: string; my_decision: string | null } | null;
};
type Templates = {
  eligibility: { version: string; statement: string; questions: { key: string; text: string }[]; source: string };
  conflicts_of_interest: { version: string; statement: string };
};

export default function TrusteeTasks() {
  const [rows, setRows] = useState<Task[] | null>(null);
  const [tpl, setTpl] = useState<Templates | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = () => Promise.all([api<Task[]>("/api/me/trustee-tasks"), api<Templates>("/api/declarations/templates")])
    .then(([r, t]) => { setRows(r); setTpl(t); }).catch((e) => setErr(errorText(e)));
  useEffect(() => { load(); }, []);
  if (err && !rows) return <Alert kind="error">{err}</Alert>;
  if (!rows || !tpl) return <Loading />;
  if (rows.length === 0) return <div className="card max-w-xl"><h1 className="h1">My trustee tasks</h1><p className="mt-2 text-sm">Your account is not linked to a trustee record. If you are a trustee, ask your church administrator to invite you from the Trustees page.</p></div>;
  return (
    <div className="space-y-8">
      <div><h1 className="h1">My trustee tasks</h1><p className="mt-1 max-w-3xl text-sm text-slate-700">As a trustee you confirm your own details, make your own declarations and approve the registration application. Nobody else can do these for you.</p></div>
      {rows.map((r) => <ChurchTasks key={r.trustee.id} t={r} tpl={tpl} reload={load} />)}
    </div>
  );
}

function ChurchTasks({ t, tpl, reload }: { t: Task; tpl: Templates; reload: () => void }) {
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const done = (k: string) => setMsg(k);
  const items = [
    { k: "Confirm your details", open: t.tasks.confirm_details },
    { k: "Eligibility declaration", open: t.tasks.eligibility_declaration },
    { k: "Conflicts of interest declaration", open: t.tasks.conflicts_declaration },
    { k: "Approve the registration application", open: t.tasks.approve_application, na: !t.application || t.application.status !== "awaiting_approval" },
  ];
  return (
    <section className="space-y-4" aria-labelledby={`c-${t.trustee.id}`}>
      <h2 id={`c-${t.trustee.id}`} className="h2">{t.church.name}</h2>
      <ul className="grid gap-2 sm:grid-cols-2">
        {items.map((i) => <li key={i.k} className="card flex items-center justify-between gap-2 py-3"><span className="text-sm font-medium">{i.k}</span><StatusBadge light={i.na ? "grey" : i.open ? "amber" : "green"} text={i.na ? "Nothing to do yet" : i.open ? "To do" : "Done"} /></li>)}
      </ul>
      {msg && <Alert kind="success">{msg}</Alert>}
      {err && <Alert kind="error">{err}</Alert>}
      <ConfirmDetails t={t} onDone={() => { done("Thank you. Your details are confirmed."); reload(); }} setErr={setErr} />
      {t.tasks.eligibility_declaration ? <Eligibility t={t} tpl={tpl} onDone={(o) => { done(o === "clear" ? "Your eligibility declaration is recorded." : "Your declaration is recorded. The church administrator will be told that it needs review, without seeing your answers unless they have permission."); reload(); }} setErr={setErr} />
        : <p className="text-sm">Eligibility declaration made on {new Date(t.declarations.eligibility.declared_at).toLocaleDateString("en-GB")}.</p>}
      {t.tasks.conflicts_declaration ? <Conflicts t={t} tpl={tpl} onDone={() => { done("Your conflicts of interest declaration is recorded."); reload(); }} setErr={setErr} />
        : <p className="text-sm">Conflicts of interest declaration made on {new Date(t.declarations.conflicts_of_interest.declared_at).toLocaleDateString("en-GB")}.</p>}
      {t.application && t.application.status === "awaiting_approval" && (
        <Alert kind={t.tasks.approve_application ? "warning" : "info"}>
          {t.tasks.approve_application ? <>The registration application is ready for your approval. <Link className="underline font-medium" href={`/app/churches/${t.church.id}/application`}>Read and approve the application</Link>.</> : `You have ${t.application.my_decision === "approved" ? "approved" : "asked for changes to"} the current version of the application.`}
        </Alert>
      )}
    </section>
  );
}

function ConfirmDetails({ t, onDone, setErr }: { t: Task; onDone: () => void; setErr: (s: string | null) => void }) {
  const s = t.trustee;
  const [open, setOpen] = useState(t.tasks.confirm_details);
  const [f, setF] = useState({ full_name: s.full_name, previous_names: s.previous_names ?? "", phone: s.phone ?? "", date_of_birth: s.date_of_birth ?? "", home_address: s.home_address ?? "", country_of_residence: s.country_of_residence ?? "United Kingdom" });
  if (!open) return <p className="text-sm">Your details were confirmed on {s.details_confirmed_at && new Date(s.details_confirmed_at).toLocaleDateString("en-GB")}. <button className="underline" onClick={() => setOpen(true)}>Update them</button></p>;
  const p = `cd-${s.id}`;
  return (
    <form className="card grid gap-3 sm:grid-cols-2" onSubmit={async (e) => {
      e.preventDefault(); setErr(null);
      try { await api(`/api/trustees/${s.id}/confirm`, { body: { ...f, previous_names: f.previous_names || null, phone: f.phone || null } }); setOpen(false); onDone(); } catch (x) { setErr(errorText(x)); }
    }}>
      <h3 className="font-medium sm:col-span-2">Confirm your details</h3>
      <p className="text-sm text-slate-700 sm:col-span-2">The Charity Commission asks for these when the church registers. Your date of birth and home address are private: they are never shown in reports or on the public register.</p>
      <Field id={`${p}-n`} label="Full legal name"><input id={`${p}-n`} className="input" required value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
      <Field id={`${p}-pn`} label="Previous names (if any)"><input id={`${p}-pn`} className="input" value={f.previous_names} onChange={(e) => setF({ ...f, previous_names: e.target.value })} /></Field>
      <Field id={`${p}-d`} label="Date of birth (private)"><input id={`${p}-d`} type="date" className="input" required value={f.date_of_birth} onChange={(e) => setF({ ...f, date_of_birth: e.target.value })} /></Field>
      <Field id={`${p}-ph`} label="Phone"><input id={`${p}-ph`} className="input" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></Field>
      <Field id={`${p}-c`} label="Country you live in"><input id={`${p}-c`} className="input" required value={f.country_of_residence} onChange={(e) => setF({ ...f, country_of_residence: e.target.value })} /></Field>
      <div className="sm:col-span-2"><Field id={`${p}-a`} label="Home address, including postcode (private)"><textarea id={`${p}-a`} className="input" rows={3} required value={f.home_address} onChange={(e) => setF({ ...f, home_address: e.target.value })} /></Field></div>
      <div><button className="btn-primary">These details are correct</button></div>
    </form>
  );
}

function Eligibility({ t, tpl, onDone, setErr }: { t: Task; tpl: Templates; onDone: (outcome: string) => void; setErr: (s: string | null) => void }) {
  const e = tpl.eligibility;
  const [ans, setAns] = useState<Record<string, boolean>>({});
  const [willing, setWilling] = useState(false);
  const [details, setDetails] = useState("");
  const [name, setName] = useState("");
  const [agree, setAgree] = useState(false);
  const p = `el-${t.trustee.id}`;
  return (
    <form className="card space-y-3" onSubmit={async (ev) => {
      ev.preventDefault(); setErr(null);
      try { const r = await api<{ outcome: string }>(`/api/trustees/${t.trustee.id}/declarations`, { body: { kind: "eligibility", answers: { ...ans, willing_to_act: willing, details }, signed_name: name, agree } }); onDone(r.outcome); } catch (x) { setErr(errorText(x)); }
    }}>
      <h3 className="font-medium">Trustee eligibility declaration</h3>
      <p className="text-sm text-slate-700">Tick any statement that applies to you. Some people are automatically disqualified from being a trustee by law. If one applies, tick it anyway: it may be possible to get a waiver, and the church needs to know. <a className="underline" href={e.source} target="_blank" rel="noreferrer">Read the official guidance</a>.</p>
      <fieldset className="space-y-2">
        <legend className="sr-only">Disqualification statements</legend>
        {e.questions.map((q) => <label key={q.key} className="flex items-start gap-2 text-sm"><input type="checkbox" checked={!!ans[q.key]} onChange={(x) => setAns({ ...ans, [q.key]: x.target.checked })} /> {q.text}</label>)}
      </fieldset>
      <Field id={`${p}-d`} label="Anything you want to explain (optional)"><textarea id={`${p}-d`} className="input" rows={2} value={details} onChange={(x) => setDetails(x.target.value)} /></Field>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={willing} onChange={(x) => setWilling(x.target.checked)} /> I am willing to act as a trustee of this charity.</label>
      <div className="rounded-md bg-navy-50 p-3 text-sm whitespace-pre-line">{e.statement}</div>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={agree} onChange={(x) => setAgree(x.target.checked)} /> I confirm this statement is true.</label>
      <Field id={`${p}-s`} label="Type your full name to sign" hint={`Exactly as on your trustee record: ${t.trustee.full_name}`}><input id={`${p}-s`} className="input" required value={name} onChange={(x) => setName(x.target.value)} /></Field>
      <button className="btn-primary">Make my declaration</button>
    </form>
  );
}

function Conflicts({ t, tpl, onDone, setErr }: { t: Task; tpl: Templates; onDone: () => void; setErr: (s: string | null) => void }) {
  const [interests, setInterests] = useState("");
  const [paid, setPaid] = useState(false);
  const [payment, setPayment] = useState("");
  const [name, setName] = useState("");
  const [agree, setAgree] = useState(false);
  const p = `co-${t.trustee.id}`;
  return (
    <form className="card space-y-3" onSubmit={async (ev) => {
      ev.preventDefault(); setErr(null);
      try { await api(`/api/trustees/${t.trustee.id}/declarations`, { body: { kind: "conflicts_of_interest", answers: { interests, receives_payment_or_benefit: paid, payment_details: payment }, signed_name: name, agree } }); onDone(); } catch (x) { setErr(errorText(x)); }
    }}>
      <h3 className="font-medium">Conflicts of interest declaration</h3>
      <Field id={`${p}-i`} label="Interests that could conflict with your role (leave blank if none)" hint="For example, a business that supplies the church, or a close family member employed by it."><textarea id={`${p}-i`} className="input" rows={3} value={interests} onChange={(x) => setInterests(x.target.value)} /></Field>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={paid} onChange={(x) => setPaid(x.target.checked)} /> I, or someone connected to me, receive payment or another benefit from the church.</label>
      {paid && <Field id={`${p}-p`} label="Give details"><textarea id={`${p}-p`} className="input" rows={2} value={payment} onChange={(x) => setPayment(x.target.value)} /></Field>}
      <div className="rounded-md bg-navy-50 p-3 text-sm whitespace-pre-line">{tpl.conflicts_of_interest.statement}</div>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={agree} onChange={(x) => setAgree(x.target.checked)} /> I confirm this statement is true.</label>
      <Field id={`${p}-s`} label="Type your full name to sign"><input id={`${p}-s`} className="input" required value={name} onChange={(x) => setName(x.target.value)} /></Field>
      <button className="btn-primary">Make my declaration</button>
    </form>
  );
}
