"use client";
import { useCallback, useEffect, useState } from "react";
import { Alert, Loading } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { LIMIT_LABEL, STATUS_LABEL, day, gbp } from "@/lib/money";
import { useSession } from "@/lib/session";

type Plan = { code: string; name: string; description: string; features: string[]; limits: Record<string, number | null>;
  price_month_pence: number; price_year_pence: number; card_payments: boolean; trial_days: number };
type Invoice = { id: string; number: string | null; description: string | null; amount_pence: number; status: string;
  issued_at: string; paid_at: string | null; hosted_url: string | null; pdf_url: string | null; source: string };
type Billing = {
  covered_by_this_organisation: boolean; account: { name: string | null; type: string }; status: string; in_good_standing: boolean;
  plan: Plan | null; subscription: { status: string; interval: string; billing_method: string; trial_ends_at: string | null;
    current_period_end: string | null; cancel_at_period_end: boolean; has_stripe_customer: boolean } | null;
  limits: Record<string, number | null>; usage: Record<string, number>; can_manage: boolean; card_payments_available: boolean; invoices: Invoice[];
};

function Usage({ label, used, limit }: { label: string; used: number; limit: number | null | undefined }) {
  const pct = limit ? Math.min(100, Math.round((used / limit) * 100)) : 0;
  const over = limit != null && used > limit;
  const full = limit != null && used >= limit;
  return (
    <div>
      <div className="flex justify-between text-sm"><span>{label}</span><span className={over ? "font-semibold text-red-800" : ""}>{Math.round(used * 10) / 10} of {limit ?? "unlimited"}{over ? " (over the limit)" : full ? " (all in use)" : ""}</span></div>
      {limit != null && <div className="mt-1 h-2 rounded-full bg-navy-100" role="progressbar" aria-label={label} aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <div className={`h-2 rounded-full ${over ? "bg-red-600" : pct > 80 && !full ? "bg-amber-500" : "bg-accent-700"}`} style={{ width: `${pct}%` }} /></div>}
    </div>
  );
}

export default function BillingPage() {
  const { me } = useSession();
  const orgs = me.memberships.filter((m) => m.organisation_type !== "platform" && m.status === "active");
  const [orgId, setOrgId] = useState<string | undefined>(orgs[0]?.organisation_id);
  const [b, setB] = useState<Billing | null>(null);
  const [plans, setPlans] = useState<Plan[]>([]);
  const [interval, setInterval] = useState<"month" | "year">("year");
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!orgId) return;
    try { setErr(null); setB(await api(`/api/orgs/${orgId}/billing`)); } catch (e) { setErr(errorText(e)); }
  }, [orgId]);
  useEffect(() => { load(); api<Plan[]>("/api/plans").then(setPlans).catch(() => undefined); }, [load]);
  useEffect(() => {
    const q = new URLSearchParams(window.location.search).get("checkout");
    if (q === "success") setMsg("Thank you. Your payment is being confirmed by Stripe; this page updates once it arrives.");
    if (q === "cancelled") setMsg("Checkout was cancelled. Nothing has been charged.");
  }, []);

  const act = async (fn: () => Promise<void>) => { setBusy(true); setErr(null); try { await fn(); } catch (e) { setErr(errorText(e)); } finally { setBusy(false); } };
  const checkout = (code: string) => act(async () => {
    const r = await api<{ url: string }>(`/api/orgs/${orgId}/billing/checkout`, { body: { plan_code: code, interval } });
    window.location.assign(r.url);
  });
  const portal = () => act(async () => { const r = await api<{ url: string }>(`/api/orgs/${orgId}/billing/portal`, { method: "POST" }); window.location.assign(r.url); });
  const cancel = (c: boolean) => act(async () => { await api(`/api/orgs/${orgId}/billing/cancel`, { body: { cancel: c } }); await load(); setMsg(c ? "Your plan will end at the end of the current period." : "Your plan will carry on renewing."); });

  if (!orgId) return <Alert>You don&apos;t belong to a church or denomination yet.</Alert>;
  if (!b) return err ? <Alert kind="error">{err}</Alert> : <Loading />;
  const s = b.subscription;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div><h1 className="h1">Plan and billing</h1><p className="mt-1 text-sm text-slate-700">Your plan sets how many people, churches, documents and AI readings you can use. Your records always stay available to read, whatever happens to the plan.</p></div>
        {orgs.length > 1 && <div><label htmlFor="org" className="label">Organisation</label>
          <select id="org" className="input" value={orgId} onChange={(e) => { setB(null); setOrgId(e.target.value); }}>
            {orgs.map((m) => <option key={m.id} value={m.organisation_id}>{m.organisation_name}</option>)}</select></div>}
      </div>
      {msg && <Alert kind="success">{msg}</Alert>}
      {err && <Alert kind="error">{err}</Alert>}

      <section className="card space-y-3" aria-labelledby="current">
        <h2 id="current" className="h2">Current plan</h2>
        {!b.covered_by_this_organisation ? (
          <p className="text-sm">This church is covered by its {b.account.type === "adviser_practice" ? "adviser's" : "denomination's"} <strong>{b.plan?.name ?? "plan"}</strong> ({STATUS_LABEL[b.status] ?? b.status}). Billing is managed there, so there is nothing to pay here.</p>
        ) : b.status === "none" ? (
          <p className="text-sm">No plan has been set up yet. Choose one below or contact support.</p>
        ) : (
          <>
            <p className="text-lg font-semibold">{b.plan?.name} <span className="ml-2 rounded bg-navy-50 px-2 py-0.5 text-sm font-medium">{STATUS_LABEL[b.status] ?? b.status}</span></p>
            {s?.status === "trialing" && <p className="text-sm">Your free trial {b.status === "expired" ? "ended" : "ends"} on <strong>{day(s.trial_ends_at)}</strong>.</p>}
            {s && s.status !== "trialing" && s.current_period_end && <p className="text-sm">{s.cancel_at_period_end ? "Ends" : "Renews"} on <strong>{day(s.current_period_end)}</strong>, billed {s.interval === "year" ? "yearly" : "monthly"} {s.billing_method === "manual" ? "by invoice" : "by card"}.</p>}
            {!b.in_good_standing && <Alert kind="warning">Your plan has ended. You can still read and download everything, but adding people, uploading documents and AI help are paused until a plan is active again.</Alert>}
            {b.status === "past_due" && <Alert kind="warning">The last payment didn&apos;t go through. Please update your card to keep your plan.</Alert>}
            {b.can_manage && s?.billing_method === "stripe" && <div className="flex flex-wrap gap-2">
              {s.has_stripe_customer && <button className="btn-ghost" disabled={busy} onClick={portal}>Update card or download receipts</button>}
              {["active", "past_due"].includes(s.status) && <button className="btn-ghost" disabled={busy} onClick={() => cancel(!s.cancel_at_period_end)}>{s.cancel_at_period_end ? "Keep my plan" : "Cancel at end of period"}</button>}
            </div>}
          </>
        )}
      </section>

      {b.covered_by_this_organisation && Object.keys(b.usage).length > 0 && (
        <section className="card space-y-3" aria-labelledby="usage"><h2 id="usage" className="h2">Usage</h2>
          {Object.keys(LIMIT_LABEL).map((k) => <Usage key={k} label={LIMIT_LABEL[k]} used={b.usage[k] ?? 0} limit={b.limits[k]} />)}
        </section>
      )}

      {b.can_manage && (
        <section aria-labelledby="choose" className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id="choose" className="h2">Choose a plan</h2>
            <fieldset className="flex gap-3 text-sm"><legend className="sr-only">Billing period</legend>
              {(["month", "year"] as const).map((i) => <label key={i} className="flex items-center gap-1"><input type="radio" name="interval" checked={interval === i} onChange={() => setInterval(i)} />{i === "month" ? "Monthly" : "Yearly"}</label>)}
            </fieldset>
          </div>
          {!b.card_payments_available && <Alert>Card payments aren&apos;t switched on yet. To change plan, raise a request with support and we&apos;ll arrange payment by invoice.</Alert>}
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            {plans.map((p) => (
              <div key={p.code} className={`card flex flex-col ${b.plan?.code === p.code ? "border-accent-700 ring-1 ring-accent-700" : ""}`}>
                <h3 className="font-semibold">{p.name}</h3>
                <p className="text-2xl font-bold">{gbp(interval === "month" ? p.price_month_pence : p.price_year_pence)}<span className="text-sm font-normal"> / {interval}</span></p>
                <p className="text-sm text-slate-700">{p.description}</p>
                <ul className="mt-2 flex-1 list-disc space-y-0.5 pl-5 text-sm">{p.features.map((f) => <li key={f}>{f}</li>)}</ul>
                {b.plan?.code === p.code && b.status === "active" ? <p className="mt-3 text-sm font-semibold">Your current plan</p> :
                  b.card_payments_available && p.card_payments ? <button className="btn-primary mt-3" disabled={busy} onClick={() => checkout(p.code)}>Choose {p.name}</button> :
                  <a className="btn-ghost mt-3 text-center" href={`/app/support?new=billing&plan=${encodeURIComponent(p.name)}`}>Ask about {p.name}</a>}
              </div>
            ))}
          </div>
          <p className="hint">Prices shown are set by SanctumSure and can change; the price you pay is confirmed at checkout or on your invoice.</p>
        </section>
      )}

      {b.can_manage && b.invoices.length > 0 && (
        <section className="card" aria-labelledby="inv"><h2 id="inv" className="h2">Invoices</h2>
          <table className="mt-2 w-full text-sm"><thead><tr className="text-left"><th>Date</th><th>Number</th><th>Description</th><th>Amount</th><th>Status</th><th><span className="sr-only">Links</span></th></tr></thead>
            <tbody>{b.invoices.map((i) => <tr key={i.id} className="border-t">
              <td>{day(i.issued_at)}</td><td>{i.number ?? "—"}</td><td>{i.description ?? "—"}</td><td>{gbp(i.amount_pence)}</td><td className="capitalize">{i.status}</td>
              <td>{i.hosted_url && <a className="underline" href={i.hosted_url} target="_blank" rel="noreferrer">View</a>}{i.pdf_url && <> · <a className="underline" href={i.pdf_url} target="_blank" rel="noreferrer">PDF</a></>}</td></tr>)}</tbody></table>
        </section>
      )}
    </div>
  );
}
