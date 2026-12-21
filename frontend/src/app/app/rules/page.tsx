"use client";
import { useEffect, useState } from "react";
import { Alert, Loading } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useSession } from "@/lib/session";

type Rule = { key: string; value: unknown; description: string; classification: string; citation_title: string; citation_url: string; verification_note: string | null };
type RS = { id: string; key: string; version: number; title: string; effective_from: string; effective_to: string | null; status: string; change_summary: string; source_update_id: string | null; rules: Rule[] };
const CLASS: Record<string, string> = { legal_requirement: "Legal requirement", commission_guidance: "Commission guidance", denominational_requirement: "Denominational", good_practice: "Good practice", platform_option: "Platform option" };
const show = (v: unknown) => Array.isArray(v) ? `${v.length} items` : typeof v === "number" ? v.toLocaleString("en-GB") : String(v);

export default function Rules() {
  const { me } = useSession();
  const regAdmin = me.memberships.some((m) => m.organisation_type === "platform" && m.role === "regulatory_admin");
  const [sets, setSets] = useState<RS[] | null>(null);
  const [msg, setMsg] = useState<{ kind: "error" | "success"; text: string } | null>(null);
  const load = () => api<RS[]>("/api/rules").then(setSets);
  useEffect(() => { load(); }, []);
  if (!sets) return <Loading />;
  const pending = sets.filter((s) => s.status === "pending_approval");
  const approve = async (s: RS) => {
    setMsg(null);
    try { await api(`/api/rules/${s.id}/approve`, { method: "POST" }); setMsg({ kind: "success", text: `${s.title} v${s.version} is now active.` }); load(); }
    catch (e) { setMsg({ kind: "error", text: errorText(e) }); }
  };
  return (
    <div className="space-y-4">
      <h1 className="h1">Regulatory rules</h1>
      <p className="max-w-3xl text-sm text-slate-700">Every threshold and list the platform uses is held here with its effective dates, source and classification. Rules only change when one regulatory administrator proposes a new version and a different one approves it. AI never changes these rules.</p>
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      {pending.length > 0 && (
        <section className="card space-y-2 border-amber-200" aria-labelledby="pend">
          <h2 id="pend" className="h2">Waiting for approval ({pending.length})</h2>
          <ul className="space-y-2 text-sm">{pending.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-navy-100 pt-2">
              <span><span className="font-medium">{s.title} v{s.version}</span> from {s.effective_from}: {s.change_summary}{s.source_update_id ? " (prompted by a regulatory update)" : ""}</span>
              {regAdmin && <button className="btn-primary" onClick={() => approve(s)}>Approve</button>}
            </li>))}
          </ul>
          <p className="text-xs text-slate-600">A different regulatory administrator from the one who proposed the change must approve it.</p>
        </section>
      )}
      {sets.map((s) => (
        <details key={s.id} className="card">
          <summary className="cursor-pointer"><span className="font-semibold">{s.title}</span> <span className="text-sm text-slate-600">v{s.version} · from {s.effective_from}{s.effective_to ? ` to ${s.effective_to}` : ""} · {s.status}</span></summary>
          <p className="mt-2 text-sm">{s.change_summary}</p>
          <table className="mt-3 w-full text-left text-sm"><thead><tr><th className="py-1">Rule</th><th>Value</th><th>Type</th><th>Source</th></tr></thead>
            <tbody>{s.rules.map((r) => <tr key={r.key} className="border-t border-navy-100 align-top"><td className="py-2 pr-2">{r.description}{r.verification_note && <p className="text-xs text-amber-800">Note: {r.verification_note}</p>}</td><td className="pr-2">{show(r.value)}</td><td className="pr-2 text-xs">{CLASS[r.classification]}</td><td><a className="text-xs text-accent-700 underline" href={r.citation_url} target="_blank" rel="noopener noreferrer">{r.citation_title}</a></td></tr>)}</tbody></table>
        </details>
      ))}
    </div>
  );
}
