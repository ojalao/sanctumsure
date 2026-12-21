"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Alert, Field, Loading } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { TICKET_STATUS, statusLabel, type Ticket } from "@/lib/support";


export default function Support() {
  const { me } = useSession();
  const orgs = me.memberships.filter((m) => m.organisation_type !== "platform" && m.status === "active");
  const [d, setD] = useState<{ is_support: boolean; tickets: Ticket[] } | null>(null);
  const [cats, setCats] = useState<Record<string, string>>({});
  const [form, setForm] = useState({ organisation_id: orgs[0]?.organisation_id ?? "", subject: "", category: "how_to", priority: "normal", message: "" });
  const [show, setShow] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const load = async () => { try { setD(await api("/api/support/tickets", { params: { status } })); } catch (e) { setErr(errorText(e)); } };
  useEffect(() => { load(); }, [status]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    api<{ categories: Record<string, string> }>("/api/support/categories").then((c) => setCats(c.categories)).catch(() => undefined);
    const q = new URLSearchParams(window.location.search);
    if (q.get("new")) {
      setShow(true);
      const plan = q.get("plan");
      setForm((f) => ({ ...f, category: q.get("new") ?? f.category, subject: plan ? `Changing to the ${plan} plan` : f.subject }));
    }
  }, []);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    try { const t = await api<Ticket>("/api/support/tickets", { body: form }); window.location.assign(`/app/support/${t.id}`); } catch (e2) { setErr(errorText(e2)); }
  };
  if (!d) return err ? <Alert kind="error">{err}</Alert> : <Loading />;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div><h1 className="h1">{d.is_support ? "Support queue" : "Help and support"}</h1>
          <p className="mt-1 text-sm text-slate-700">{d.is_support ? "Requests from customers. You see the request and its messages only, not the church's records." : "Ask the SanctumSure team for help with the platform. We can't give legal advice, but we can help you find the right guidance."}</p></div>
        {!d.is_support && orgs.length > 0 && <button className="btn-primary" onClick={() => setShow(!show)} aria-expanded={show}>New request</button>}
      </div>
      {err && <Alert kind="error">{err}</Alert>}
      {!d.is_support && <Alert>For questions about the rules themselves, try <Link className="underline" href="/app/assistant">Ask about charity rules</Link> first. Please don&apos;t include trustees&apos; personal details or safeguarding case information in a support request.</Alert>}
      {show && (
        <form onSubmit={submit} className="card grid gap-3 md:grid-cols-2">
          {orgs.length > 1 && <Field id="t-org" label="For"><select id="t-org" className="input" value={form.organisation_id} onChange={(e) => setForm({ ...form, organisation_id: e.target.value })}>
            {orgs.map((m) => <option key={m.id} value={m.organisation_id}>{m.organisation_name}</option>)}</select></Field>}
          <Field id="t-cat" label="What is it about?"><select id="t-cat" className="input" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>
            {Object.entries(cats).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
          <Field id="t-pri" label="How urgent is it?"><select id="t-pri" className="input" value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}>
            <option value="low">Not urgent</option><option value="normal">Normal</option><option value="high">Stopping us working</option></select></Field>
          <div className="md:col-span-2"><Field id="t-sub" label="Subject"><input id="t-sub" className="input" required minLength={3} maxLength={200} value={form.subject} onChange={(e) => setForm({ ...form, subject: e.target.value })} /></Field></div>
          <div className="md:col-span-2"><Field id="t-msg" label="Tell us what you need"><textarea id="t-msg" className="input min-h-32" required minLength={5} value={form.message} onChange={(e) => setForm({ ...form, message: e.target.value })} /></Field></div>
          <div><button className="btn-primary" type="submit">Send request</button></div>
        </form>
      )}
      <div className="flex items-center gap-2"><label htmlFor="flt" className="text-sm">Show</label>
        <select id="flt" className="input w-auto" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All requests</option>
          {Object.entries(TICKET_STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
      {d.tickets.length === 0 ? <p className="text-sm text-slate-700">No requests yet.</p> : (
        <ul className="space-y-2">{d.tickets.map((t) => (
          <li key={t.id} className="card">
            <p className="text-xs text-slate-600">#{t.reference} · {t.category_label}{d.is_support && t.organisation ? ` · ${t.organisation}` : ""} · {statusLabel(t.status, d.is_support)}{t.priority !== "normal" ? ` · ${t.priority} priority` : ""}{d.is_support ? ` · ${t.assigned_to ?? "unassigned"}` : ""}</p>
            <Link className="font-semibold underline" href={`/app/support/${t.id}`}>{t.subject}</Link>
            <p className="text-xs text-slate-600">Last update {new Date(t.last_activity_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}</p>
          </li>))}</ul>
      )}
    </div>
  );
}
