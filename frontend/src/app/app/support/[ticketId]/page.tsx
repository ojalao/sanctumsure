"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Alert, Loading } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { TICKET_STATUS, statusLabel, type Ticket } from "@/lib/support";

type Msg = { id: string; author: string; from_support: boolean; internal: boolean; body: string; created_at: string };
type Detail = Ticket & { is_support: boolean; messages: Msg[]; team?: { id: string; name: string }[] };

export default function TicketPage() {
  const { ticketId } = useParams<{ ticketId: string }>();
  const [t, setT] = useState<Detail | null>(null);
  const [body, setBody] = useState("");
  const [internal, setInternal] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(async () => { try { setT(await api(`/api/support/tickets/${ticketId}`)); } catch (e) { setErr(errorText(e)); } }, [ticketId]);
  useEffect(() => { load(); }, [load]);
  const run = async (fn: () => Promise<Detail>) => { setErr(null); try { setT(await fn()); } catch (e) { setErr(errorText(e)); } };
  const send = (e: React.FormEvent) => { e.preventDefault(); run(async () => { const r = await api<Detail>(`/api/support/tickets/${ticketId}/messages`, { body: { body, internal } }); setBody(""); setInternal(false); return r; }); };
  const patch = (p: Record<string, string>) => run(() => api<Detail>(`/api/support/tickets/${ticketId}`, { method: "PATCH", body: p }));
  if (!t) return err ? <Alert kind="error">{err}</Alert> : <Loading />;
  const closed = t.status === "closed";
  return (
    <div className="space-y-5">
      <p className="text-sm"><Link className="underline" href="/app/support">Back to {t.is_support ? "the support queue" : "your requests"}</Link></p>
      <div>
        <p className="text-xs text-slate-600">#{t.reference} · {t.category_label}{t.organisation ? ` · ${t.organisation}` : ""}</p>
        <h1 className="h1">{t.subject}</h1>
        <p className="mt-1 text-sm">Status: <strong>{statusLabel(t.status, t.is_support)}</strong> · Priority: {t.priority}{t.assigned_to ? ` · Handled by ${t.assigned_to}` : ""}</p>
      </div>
      {err && <Alert kind="error">{err}</Alert>}
      {t.is_support && (
        <div className="card flex flex-wrap items-end gap-3">
          <div><label htmlFor="st" className="label">Status</label><select id="st" className="input" value={t.status} onChange={(e) => patch({ status: e.target.value })}>
            {Object.entries(TICKET_STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
          <div><label htmlFor="pr" className="label">Priority</label><select id="pr" className="input" value={t.priority} onChange={(e) => patch({ priority: e.target.value })}>
            {["low", "normal", "high", "urgent"].map((p) => <option key={p} value={p}>{p}</option>)}</select></div>
          <div><label htmlFor="as" className="label">Assigned to</label><select id="as" className="input" value={t.assigned_to_id ?? ""} onChange={(e) => e.target.value && patch({ assigned_to: e.target.value })}>
            <option value="">Unassigned</option>{t.team?.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></div>
        </div>
      )}
      <ol className="space-y-3" aria-label="Messages">
        {t.messages.map((m) => (
          <li key={m.id} className={`card ${m.internal ? "border-amber-300 bg-amber-50" : m.from_support ? "border-l-4 border-l-accent-700" : ""}`}>
            <p className="text-xs text-slate-600">{m.author}{m.from_support ? " (SanctumSure support)" : ""} · {new Date(m.created_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}{m.internal ? " · Internal note, not shown to the customer" : ""}</p>
            <p className="mt-1 whitespace-pre-wrap text-sm">{m.body}</p>
          </li>
        ))}
      </ol>
      {closed ? <Alert>This request is closed. Please raise a new one if you need more help.</Alert> : (
        <form onSubmit={send} className="card space-y-2">
          <label htmlFor="reply" className="label">{t.is_support ? "Reply or add a note" : "Add a reply"}</label>
          <textarea id="reply" className="input min-h-28" required minLength={2} value={body} onChange={(e) => setBody(e.target.value)} />
          {t.is_support && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={internal} onChange={(e) => setInternal(e.target.checked)} />Internal note (only the support team sees it)</label>}
          <div className="flex flex-wrap gap-2">
            <button className="btn-primary" type="submit">{internal ? "Add note" : "Send"}</button>
            {!t.is_support && !["resolved", "closed"].includes(t.status) && <button type="button" className="btn-ghost" onClick={() => patch({ status: "resolved" })}>This is sorted, mark as resolved</button>}
          </div>
        </form>
      )}
    </div>
  );
}
