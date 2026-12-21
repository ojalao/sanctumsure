"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Alert, Field, Loading, Progress } from "@/components/ui";
import { api, errorText } from "@/lib/api";

type Row = { id: string; name: string; unit: string; progress_percent: number; eligibility: string | null; onboarded: boolean; needs_professional_review: boolean; registered: boolean; overdue: boolean };
type D = { organisation: { name: string; type: string }; totals: Record<string, number>; breakdown: Record<string, Record<string, number>>; churches: Row[] };
type Org = { id: string; name: string; type: string; parent_id: string };

const TILES: [string, string][] = [["total", "Affiliated churches"], ["onboarded", "Onboarded"], ["not_onboarded", "Not yet onboarded"], ["eligibility_confirmed", "Eligibility confirmed"], ["registered", "Registered"], ["needs_professional_review", "Need professional review"], ["overdue", "With overdue actions"]];

export default function Denomination() {
  const { id } = useParams<{ id: string }>();
  const [d, setD] = useState<D | null>(null);
  const [units, setUnits] = useState<Org[]>([]);
  const [f, setF] = useState({ parent: "", type: "church", name: "" });
  const [msg, setMsg] = useState<{ k: "error" | "success"; t: string } | null>(null);
  const load = () => { api<D>(`/api/denominations/${id}/dashboard`).then(setD).catch((e) => setMsg({ k: "error", t: errorText(e) })); api<Org[]>(`/api/orgs/${id}/children`).then(setUnits); };
  useEffect(load, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  async function create(e: React.FormEvent) {
    e.preventDefault();
    try { await api(`/api/orgs/${f.parent || id}/children`, { body: { type: f.type, name: f.name } }); setMsg({ k: "success", t: `${f.name} created` }); setF({ ...f, name: "" }); load(); }
    catch (e) { setMsg({ k: "error", t: errorText(e) }); }
  }
  if (!d) return msg ? <Alert kind="error">{msg.t}</Alert> : <Loading />;
  const t = d.totals;
  return (
    <div className="space-y-6">
      <div><h1 className="h1">{d.organisation.name}</h1><p className="text-sm capitalize text-slate-700">{d.organisation.type} overview</p></div>
      {msg && <Alert kind={msg.k}>{msg.t}</Alert>}
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">{TILES.map(([k, l]) => <li key={k} className="card p-4"><p className="text-2xl font-bold text-navy-900">{t[k] ?? 0}</p><p className="text-xs text-slate-700">{l}</p></li>)}</ul>
      <section className="card"><h2 className="h2">Breakdown by region or district</h2>
        <div className="mt-2 overflow-x-auto"><table className="w-full text-left text-sm"><thead><tr><th className="py-2">Unit</th><th>Churches</th><th>Onboarded</th><th>Eligibility confirmed</th><th>Registered</th><th>Need review</th></tr></thead>
          <tbody>{Object.entries(d.breakdown).map(([u, c]) => <tr key={u} className="border-t border-navy-100"><td className="py-2 font-medium">{u}</td><td>{c.total}</td><td>{c.onboarded ?? 0}</td><td>{c.eligibility_confirmed ?? 0}</td><td>{c.registered ?? 0}</td><td>{c.needs_professional_review ?? 0}</td></tr>)}</tbody></table></div>
      </section>
      <section className="card"><h2 className="h2">Churches needing the most help</h2>
        <ul className="mt-2 divide-y divide-navy-100">{d.churches.map((c) => (
          <li key={c.id} className="grid gap-2 py-3 sm:grid-cols-[1fr_200px]"><div><Link href={`/app/churches/${c.id}`} className="font-medium underline-offset-2 hover:underline">{c.name}</Link><p className="text-xs text-slate-600">{c.unit} · {c.eligibility ?? "Not yet assessed"}{c.needs_professional_review ? " · needs professional review" : ""}</p></div>
            <div className="flex items-center gap-2"><Progress value={c.progress_percent} /><span className="w-10 text-right text-sm">{c.progress_percent}%</span></div></li>
        ))}</ul>
      </section>
      <form onSubmit={create} className="card grid gap-4 sm:grid-cols-4">
        <h2 className="h2 sm:col-span-4">Add a region, district or church</h2>
        <Field id="ct" label="Type"><select id="ct" className="input" value={f.type} onChange={(e) => setF({ ...f, type: e.target.value })}><option value="region">Region</option><option value="district">District</option><option value="church">Church</option></select></Field>
        <Field id="cp" label="Within"><select id="cp" className="input" value={f.parent} onChange={(e) => setF({ ...f, parent: e.target.value })}><option value="">{d.organisation.name}</option>{units.filter((u) => u.type !== "church").map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}</select></Field>
        <Field id="cn" label="Name"><input id="cn" required className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <div className="flex items-end"><button className="btn-primary w-full">Create</button></div>
        <p className="hint sm:col-span-4">Bulk import from CSV or Excel, with AI-assisted column matching and duplicate checks, arrives in Phase 4.</p>
      </form>
    </div>
  );
}
