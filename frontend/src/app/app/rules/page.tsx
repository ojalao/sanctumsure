"use client";
import { useEffect, useState } from "react";
import { Loading } from "@/components/ui";
import { api } from "@/lib/api";

type Rule = { key: string; value: unknown; description: string; classification: string; citation_title: string; citation_url: string; verification_note: string | null };
type RS = { id: string; key: string; version: number; title: string; effective_from: string; effective_to: string | null; status: string; change_summary: string; rules: Rule[] };
const CLASS: Record<string, string> = { legal_requirement: "Legal requirement", commission_guidance: "Commission guidance", denominational_requirement: "Denominational", good_practice: "Good practice", platform_option: "Platform option" };
const show = (v: unknown) => Array.isArray(v) ? `${v.length} items` : typeof v === "number" ? v.toLocaleString("en-GB") : String(v);

export default function Rules() {
  const [sets, setSets] = useState<RS[] | null>(null);
  useEffect(() => { api<RS[]>("/api/rules").then(setSets); }, []);
  if (!sets) return <Loading />;
  return (
    <div className="space-y-4">
      <h1 className="h1">Regulatory rules</h1>
      <p className="max-w-3xl text-sm text-slate-700">Every threshold and list the platform uses is held here with its effective dates, source and classification. Rules only change when one regulatory administrator proposes a new version and a different one approves it. AI never changes these rules.</p>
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
