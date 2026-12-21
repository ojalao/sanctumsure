"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Alert, Loading } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { LIMIT_LABEL, STATUS_LABEL, day, gbp } from "@/lib/money";

type Overview = {
  generated_at: string;
  customers: Record<string, number>;
  subscriptions: { total: number; by_status: Record<string, number>; paying_by_plan: Record<string, number>; monthly_recurring_revenue_pence: number; paid_last_30_days_pence: number; trials_ending_7_days: number };
  activity: Record<string, number | Record<string, number>>;
  support: Record<string, number>;
  system: { database_mb: number };
};
type Customer = { organisation_id: string; name: string; type: string; is_demo: boolean; plan: string | null; plan_code: string | null; status: string;
  billing_method: string | null; interval: string | null; trial_ends_at: string | null; current_period_end: string | null;
  usage: Record<string, number>; limits: Record<string, number | null>; over_limit: string[] };
type Plan = { code: string; name: string; description: string; features: string[]; limits: Record<string, number | null>; price_month_pence: number;
  price_year_pence: number; stripe_price_month: string | null; stripe_price_year: string | null; trial_days: number; active: boolean };

const Tile = ({ label, value }: { label: string; value: React.ReactNode }) => (
  <div className="card"><p className="text-xs text-slate-600">{label}</p><p className="text-2xl font-bold">{value}</p></div>
);

function csv(rows: Customer[]) {
  const head = ["Name", "Type", "Demo", "Plan", "Status", "Billing", "Period ends", "People", "Churches", "Storage MB", "Over limit"];
  const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const lines = rows.map((c) => [c.name, c.type, c.is_demo ? "yes" : "no", c.plan, STATUS_LABEL[c.status] ?? c.status, c.billing_method, c.current_period_end ?? c.trial_ends_at,
    c.usage.users, c.usage.churches, c.usage.storage_mb, c.over_limit.join(" ")].map(esc).join(","));
  const url = URL.createObjectURL(new Blob([[head.join(","), ...lines].join("\n")], { type: "text/csv" }));
  const a = document.createElement("a"); a.href = url; a.download = "sanctumsure-customers.csv"; a.click(); URL.revokeObjectURL(url);
}

function CustomerEditor({ c, plans, onDone }: { c: Customer; plans: Plan[]; onDone: () => void }) {
  const [f, setF] = useState({ plan_code: c.plan_code ?? plans[0]?.code ?? "", interval: c.interval ?? "year", status: c.status === "expired" || c.status === "none" ? "active" : c.status,
    trial_ends_at: c.trial_ends_at?.slice(0, 10) ?? "", current_period_end: c.current_period_end?.slice(0, 10) ?? "", note: "" });
  const [inv, setInv] = useState({ description: "", amount: "", number: "" });
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [invoices, setInvoices] = useState<{ id: string; number: string | null; description: string | null; amount_pence: number; status: string; source: string; issued_at: string }[]>([]);
  const loadInv = useCallback(() => api<typeof invoices>(`/api/admin/customers/${c.organisation_id}/invoices`).then(setInvoices).catch(() => undefined), [c.organisation_id]);
  useEffect(() => { loadInv(); }, [loadInv]);
  const card = c.billing_method === "stripe";
  const save = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    try {
      await api(`/api/admin/customers/${c.organisation_id}/subscription`, { method: "PUT", body: { ...f, trial_ends_at: f.trial_ends_at || null, current_period_end: f.current_period_end || null } });
      setOk("Subscription saved."); onDone();
    } catch (e2) { setErr(errorText(e2)); }
  };
  const invoice = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    try {
      await api(`/api/admin/customers/${c.organisation_id}/invoices`, { body: { description: inv.description, amount_pence: Math.round(parseFloat(inv.amount) * 100), number: inv.number || null } });
      setOk("Invoice recorded. Mark it paid when the money arrives."); setInv({ description: "", amount: "", number: "" }); loadInv();
    } catch (e2) { setErr(errorText(e2)); }
  };
  return (
    <div className="mt-3 space-y-3 border-t pt-3">
      {err && <Alert kind="error">{err}</Alert>}{ok && <Alert kind="success">{ok}</Alert>}
      {card ? <Alert>This customer pays by card, so plan changes happen in Stripe and arrive here automatically.</Alert> : (
        <form onSubmit={save} className="grid gap-2 md:grid-cols-3">
          <label className="text-sm">Plan<select className="input" value={f.plan_code} onChange={(e) => setF({ ...f, plan_code: e.target.value })}>{plans.map((p) => <option key={p.code} value={p.code}>{p.name}</option>)}</select></label>
          <label className="text-sm">Billed<select className="input" value={f.interval} onChange={(e) => setF({ ...f, interval: e.target.value })}><option value="month">Monthly</option><option value="year">Yearly</option></select></label>
          <label className="text-sm">Status<select className="input" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>{["trialing", "active", "past_due", "cancelled"].map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}</select></label>
          {f.status === "trialing" ? <label className="text-sm">Trial ends<input type="date" className="input" value={f.trial_ends_at} onChange={(e) => setF({ ...f, trial_ends_at: e.target.value })} /></label>
            : <label className="text-sm">Paid until<input type="date" className="input" value={f.current_period_end} onChange={(e) => setF({ ...f, current_period_end: e.target.value })} /></label>}
          <label className="text-sm md:col-span-2">Reason (kept in the audit log)<input className="input" required minLength={5} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></label>
          <div className="md:col-span-3"><button className="btn-primary" type="submit">Save subscription</button></div>
        </form>
      )}
      {!card && (
        <form onSubmit={invoice} className="grid gap-2 md:grid-cols-4">
          <label className="text-sm md:col-span-2">Invoice description<input className="input" required minLength={3} value={inv.description} onChange={(e) => setInv({ ...inv, description: e.target.value })} /></label>
          <label className="text-sm">Amount (£)<input className="input" required inputMode="decimal" pattern="[0-9]+(\.[0-9]{1,2})?" value={inv.amount} onChange={(e) => setInv({ ...inv, amount: e.target.value })} /></label>
          <label className="text-sm">Invoice number<input className="input" value={inv.number} onChange={(e) => setInv({ ...inv, number: e.target.value })} /></label>
          <div className="md:col-span-4"><button className="btn-ghost" type="submit">Record invoice</button></div>
        </form>
      )}
      {invoices.length > 0 && <ul className="space-y-1 text-sm">{invoices.map((i) => (
        <li key={i.id} className="flex flex-wrap items-center gap-2">{day(i.issued_at)} · {i.number ?? "no number"} · {i.description} · {gbp(i.amount_pence)} · <span className="capitalize">{i.status}</span>{i.source === "stripe" ? " (card)" : ""}
          {i.source === "manual" && i.status === "open" && <button className="underline" onClick={async () => { try { await api(`/api/admin/invoices/${i.id}/paid`, { method: "POST" }); loadInv(); setOk("Marked as paid."); } catch (e) { setErr(errorText(e)); } }}>Mark paid</button>}</li>))}</ul>}
    </div>
  );
}

function PlanEditor({ p, onDone }: { p: Plan; onDone: () => void }) {
  const [f, setF] = useState({ ...p, month: (p.price_month_pence / 100).toFixed(2), year: (p.price_year_pence / 100).toFixed(2), featuresText: p.features.join("\n") });
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState(false);
  const save = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setOk(false);
    try {
      await api(`/api/admin/plans/${p.code}`, { method: "PUT", body: { name: f.name, description: f.description, features: f.featuresText.split("\n").map((s) => s.trim()).filter(Boolean),
        limits: f.limits, price_month_pence: Math.round(parseFloat(f.month) * 100), price_year_pence: Math.round(parseFloat(f.year) * 100),
        stripe_price_month: f.stripe_price_month || null, stripe_price_year: f.stripe_price_year || null, trial_days: f.trial_days, active: f.active } });
      setOk(true); onDone();
    } catch (e2) { setErr(errorText(e2)); }
  };
  return (
    <form onSubmit={save} className="card space-y-2">
      <h3 className="font-semibold">{p.name} <span className="text-xs font-normal text-slate-600">({p.code})</span></h3>
      {err && <Alert kind="error">{err}</Alert>}{ok && <Alert kind="success">Saved. Changes apply to customers on this plan straight away.</Alert>}
      <div className="grid gap-2 md:grid-cols-4">
        <label className="text-sm">Name<input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        <label className="text-sm">Monthly price (£)<input className="input" value={f.month} onChange={(e) => setF({ ...f, month: e.target.value })} /></label>
        <label className="text-sm">Yearly price (£)<input className="input" value={f.year} onChange={(e) => setF({ ...f, year: e.target.value })} /></label>
        <label className="text-sm">Trial days<input type="number" min={0} max={365} className="input" value={f.trial_days} onChange={(e) => setF({ ...f, trial_days: Number(e.target.value) })} /></label>
        {Object.keys(LIMIT_LABEL).map((k) => <label key={k} className="text-sm">{LIMIT_LABEL[k]}<input className="input" placeholder="unlimited" value={f.limits[k] ?? ""}
          onChange={(e) => setF({ ...f, limits: { ...f.limits, [k]: e.target.value === "" ? null : Number(e.target.value) } })} /></label>)}
        <label className="text-sm">Stripe monthly price id<input className="input" placeholder="price_…" value={f.stripe_price_month ?? ""} onChange={(e) => setF({ ...f, stripe_price_month: e.target.value })} /></label>
        <label className="text-sm">Stripe yearly price id<input className="input" placeholder="price_…" value={f.stripe_price_year ?? ""} onChange={(e) => setF({ ...f, stripe_price_year: e.target.value })} /></label>
      </div>
      <label className="block text-sm">Description<input className="input" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></label>
      <label className="block text-sm">Features (one per line)<textarea className="input min-h-24" value={f.featuresText} onChange={(e) => setF({ ...f, featuresText: e.target.value })} /></label>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.active} onChange={(e) => setF({ ...f, active: e.target.checked })} />Offered to customers</label>
      <p className="hint">The Stripe price must match what you charge. Changing a price here doesn&apos;t change existing Stripe subscriptions.</p>
      <button className="btn-primary" type="submit">Save plan</button>
    </form>
  );
}

export default function Admin() {
  const [tab, setTab] = useState<"overview" | "customers" | "plans">("overview");
  const [ov, setOv] = useState<Overview | null>(null);
  const [cs, setCs] = useState<Customer[]>([]);
  const [plans, setPlans] = useState<Plan[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(async () => {
    try { const [o, c, p] = await Promise.all([api<Overview>("/api/admin/overview"), api<Customer[]>("/api/admin/customers"), api<Plan[]>("/api/admin/plans")]); setOv(o); setCs(c); setPlans(p); }
    catch (e) { setErr(errorText(e)); }
  }, []);
  useEffect(() => { load(); }, [load]);
  if (!ov) return err ? <Alert kind="error">{err}</Alert> : <Loading />;
  const s = ov.subscriptions, a = ov.activity;
  const shown = cs.filter((c) => c.name.toLowerCase().includes(q.toLowerCase()));
  return (
    <div className="space-y-5">
      <div><h1 className="h1">Platform administration</h1><p className="mt-1 text-sm text-slate-700">Totals across all customers. Church records themselves stay private to each church; nothing here opens them.</p></div>
      <div className="flex flex-wrap items-center gap-2 border-b">
        <div role="tablist" aria-label="Administration sections" className="flex gap-2">
          {(["overview", "customers", "plans"] as const).map((t) => <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
            className={`px-3 py-2 text-sm capitalize ${tab === t ? "border-b-2 border-accent-700 font-semibold" : ""}`}>{t}</button>)}
        </div>
        <Link href="/app/support" className="ml-auto px-3 py-2 text-sm underline">Support queue ({ov.support.open} open)</Link>
      </div>
      {err && <Alert kind="error">{err}</Alert>}
      {tab === "overview" && (
        <div className="space-y-4">
          <h2 className="h2">Customers</h2>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Tile label="Churches" value={`${ov.customers.churches}${ov.customers.demo_churches ? ` (${ov.customers.demo_churches} demo)` : ""}`} />
            <Tile label="Denominations" value={ov.customers.denominations} /><Tile label="Adviser practices" value={ov.customers.adviser_practices} />
            <Tile label="People (signed in last 30 days)" value={`${ov.customers.users} (${ov.customers.active_users_30_days})`} />
          </div>
          <h2 className="h2">Subscriptions and revenue</h2>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Tile label="Monthly recurring revenue" value={gbp(s.monthly_recurring_revenue_pence)} /><Tile label="Paid in the last 30 days" value={gbp(s.paid_last_30_days_pence)} />
            <Tile label="Active subscriptions" value={(s.by_status.active ?? 0) + (s.by_status.past_due ?? 0)} /><Tile label="Trials ending in 7 days" value={s.trials_ending_7_days} />
          </div>
          <div className="card text-sm"><p><strong>By status:</strong> {Object.entries(s.by_status).map(([k, v]) => `${STATUS_LABEL[k] ?? k} ${v}`).join(" · ") || "none"}</p>
            <p><strong>Paying, by plan:</strong> {Object.entries(s.paying_by_plan).map(([k, v]) => `${k} ${v}`).join(" · ") || "none yet"}</p></div>
          <h2 className="h2">Activity and system</h2>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Tile label="Documents stored" value={`${a.documents_stored} (${a.storage_mb} MB)`} /><Tile label="Documents waiting / failed (30 days)" value={`${a.documents_waiting} / ${a.documents_failed_30_days}`} />
            <Tile label="AI readings / answers this month" value={`${a.ai_document_readings_this_month} / ${a.assistant_questions_this_month}`} /><Tile label="Database size" value={`${ov.system.database_mb} MB`} />
            <Tile label="Open support requests" value={`${ov.support.open} (${ov.support.urgent_open} high)`} /><Tile label="Resolved (30 days)" value={ov.support.resolved_30_days} />
          </div>
          <div className="card text-sm"><strong>Registration applications:</strong> {Object.entries(a.applications_by_status as Record<string, number>).map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`).join(" · ") || "none yet"}</div>
          <p className="hint">Generated {new Date(ov.generated_at).toLocaleString("en-GB")}. Server response times and error rates come from the monitoring service described in the deployment guide, not from this page.</p>
        </div>
      )}
      {tab === "customers" && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-end gap-2"><label className="text-sm">Search<input className="input" value={q} onChange={(e) => setQ(e.target.value)} /></label>
            <button className="btn-ghost" onClick={() => csv(shown)}>Export CSV</button></div>
          <ul className="space-y-2">{shown.map((c) => (
            <li key={c.organisation_id} className="card">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div><p className="font-semibold">{c.name}{c.is_demo && <span className="ml-2 rounded bg-amber-100 px-1.5 text-xs">demo</span>}</p>
                  <p className="text-xs text-slate-600">{c.type.replace(/_/g, " ")} · {c.plan ?? "No plan"} · {STATUS_LABEL[c.status] ?? c.status}{c.billing_method ? ` · ${c.billing_method === "stripe" ? "card" : "invoice"}` : ""}
                    {c.trial_ends_at && c.status === "trialing" ? ` · trial ends ${day(c.trial_ends_at)}` : c.current_period_end ? ` · until ${day(c.current_period_end)}` : ""}</p>
                  <p className="text-xs">{c.usage.users ?? 0} people · {c.usage.churches ?? 0} churches · {c.usage.storage_mb ?? 0} MB{c.over_limit.length ? <span className="ml-1 font-semibold text-red-800">· over limit: {c.over_limit.map((k) => LIMIT_LABEL[k]).join(", ")}</span> : null}</p></div>
                <button className="btn-ghost" aria-expanded={open === c.organisation_id} onClick={() => setOpen(open === c.organisation_id ? null : c.organisation_id)}>{open === c.organisation_id ? "Close" : "Manage"}</button>
              </div>
              {open === c.organisation_id && <CustomerEditor c={c} plans={plans} onDone={load} />}
            </li>))}</ul>
        </div>
      )}
      {tab === "plans" && <div className="space-y-4">{plans.map((p) => <PlanEditor key={p.code} p={p} onDone={load} />)}</div>}
    </div>
  );
}
