"use client";
import { useState } from "react";
import { Alert, Field, StatusBadge } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useChurchId } from "@/lib/useChurchId";

type Duty = { key: string; label: string; required: boolean; explanation: string; deadline: string | null; citations: { title: string; url: string }[]; reminders?: { offset_days: number; date: string }[] };
type Res = { rule_set_key: string; rule_set_version: number; financial_year_end: string; duties: Duty[]; notes: string[] };
const fmt = (d: string) => new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });

export default function Compliance() {
  const id = useChurchId();
  const [f, setF] = useState({ year_end: "2026-12-31", gross_income: "", gross_assets: "" });
  const [r, setR] = useState<Res | null>(null);
  const [err, setErr] = useState<string | null>(null);
  async function run(e: React.FormEvent) {
    e.preventDefault(); setErr(null);
    try { setR(await api<Res>(`/api/churches/${id}/compliance/duties`, { params: f })); } catch (e) { setErr(errorText(e)); }
  }
  return (
    <div className="space-y-6">
      <div><h1 className="h1">Annual compliance</h1><p className="mt-1 max-w-3xl text-sm text-slate-700">See which annual reporting duties apply for a financial year. The rules used depend on the year end: different thresholds apply to years ending on or after 30 September 2026. The full annual compliance workflow arrives in Phase 5.</p></div>
      <form onSubmit={run} className="card grid gap-4 sm:grid-cols-4">
        <Field id="ye" label="Financial year end"><input id="ye" type="date" className="input" value={f.year_end} onChange={(e) => setF({ ...f, year_end: e.target.value })} /></Field>
        <Field id="gi" label="Gross income (£)" hint="Blank uses saved figures."><input id="gi" className="input" inputMode="decimal" value={f.gross_income} onChange={(e) => setF({ ...f, gross_income: e.target.value })} /></Field>
        <Field id="ga" label="Gross assets (£)"><input id="ga" className="input" inputMode="decimal" value={f.gross_assets} onChange={(e) => setF({ ...f, gross_assets: e.target.value })} /></Field>
        <div className="flex items-end"><button className="btn-accent w-full">Show duties</button></div>
      </form>
      {err && <Alert kind="error">{err}</Alert>}
      {r && (
        <section className="space-y-3" aria-live="polite">
          <p className="text-sm text-slate-700">Year ended {fmt(r.financial_year_end)} · rule set {r.rule_set_key} version {r.rule_set_version}</p>
          <ul className="space-y-3">{r.duties.map((d) => (
            <li key={d.key} className="card">
              <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="font-semibold">{d.label}</h2><StatusBadge light={d.required ? (d.deadline ? "amber" : "green") : "grey"} text={d.required ? (d.deadline ? `Due ${fmt(d.deadline)}` : "Applies") : "Not required"} /></div>
              <p className="mt-1 text-sm">{d.explanation}</p>
              {d.reminders && <p className="mt-1 text-xs text-slate-600">Reminders: {d.reminders.map((x) => x.offset_days > 0 ? `${x.offset_days} days before` : x.offset_days === 0 ? "on the day" : `${-x.offset_days} days after`).join(", ")}</p>}
              <p className="mt-1 text-xs">{d.citations.map((c) => <a key={c.url + c.title} className="mr-3 text-accent-700 underline" href={c.url} target="_blank" rel="noopener noreferrer">{c.title}</a>)}</p>
            </li>
          ))}</ul>
          {r.notes.map((n) => <Alert key={n} kind="warning">{n}</Alert>)}
        </section>
      )}
    </div>
  );
}
