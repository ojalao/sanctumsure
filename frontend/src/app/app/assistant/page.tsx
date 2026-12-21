"use client";
import { useState } from "react";
import { Alert } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useSession } from "@/lib/session";

type Source = { id: string; kind: string; heading: string; excerpt: string; classification_label: string; source_title: string; url: string; verified_on?: string; cited: boolean };
type Answer = { question: string; mode: "ai" | "excerpts"; coverage: "supported" | "partial" | "not_covered"; paragraphs: { text: string; source_ids: string[] }[]; sources: Source[]; warnings: string[]; notes: string[]; disclaimer: string };

const EXAMPLES = [
  "Does our church need to register before 2031?",
  "When is the annual return due?",
  "Do we need an independent examination of our accounts?",
  "How often should we review our safeguarding policy?",
  "What are the main duties of charity trustees?",
];
const COVERAGE: Record<Answer["coverage"], { text: string; cls: string }> = {
  supported: { text: "Answered from our sources", cls: "bg-emerald-50 text-emerald-900 border-emerald-200" },
  partial: { text: "Partly answered: check the sources", cls: "bg-amber-50 text-amber-900 border-amber-200" },
  not_covered: { text: "Not covered by our sources", cls: "bg-slate-50 text-slate-800 border-slate-200" },
};

export default function Assistant() {
  const { me } = useSession();
  const church = me.memberships.find((m) => m.organisation_type === "church")?.organisation_id;
  const [q, setQ] = useState("");
  const [a, setA] = useState<Answer | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const ask = async (question: string) => {
    setQ(question); setBusy(true); setErr(null);
    try { setA(await api<Answer>("/api/assistant/ask", { body: { question, organisation_id: church } })); }
    catch (e) { setErr(errorText(e)); }
    finally { setBusy(false); }
  };
  const num = (id: string) => (a ? a.sources.findIndex((s) => s.id === id) + 1 : 0);

  return (
    <div className="max-w-4xl space-y-5">
      <div>
        <h1 className="h1">Ask about charity rules</h1>
        <p className="mt-1 text-sm text-slate-700">Answers come only from official sources we hold and have reviewed (Charity Commission, GOV.UK, legislation.gov.uk and the ICO), with a link to each one. They are general guidance, not legal advice. Please don&apos;t include personal details in your question.</p>
      </div>
      <form className="card space-y-3" onSubmit={(e) => { e.preventDefault(); if (q.trim().length >= 3) ask(q.trim()); }}>
        <label htmlFor="q" className="label">Your question</label>
        <textarea id="q" className="input min-h-20" maxLength={1000} value={q} onChange={(e) => setQ(e.target.value)} aria-describedby="q-hint" />
        <p id="q-hint" className="hint">For example: &ldquo;Do we need to file an annual return if our income is £8,000?&rdquo;</p>
        <div className="flex flex-wrap items-center gap-3">
          <button className="btn-primary" disabled={busy || q.trim().length < 3}>{busy ? "Looking it up…" : "Ask"}</button>
        </div>
        <div className="flex flex-wrap gap-2" aria-label="Example questions">
          {EXAMPLES.map((x) => <button type="button" key={x} className="rounded-full border border-navy-100 px-3 py-1 text-xs hover:bg-navy-50" onClick={() => ask(x)}>{x}</button>)}
        </div>
      </form>
      {err && <Alert kind="error">{err}</Alert>}
      {a && (
        <section className="space-y-4" aria-live="polite" aria-labelledby="ans">
          <div className="card space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="ans" className="h2">Answer</h2>
              <span className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${COVERAGE[a.coverage].cls}`}>{COVERAGE[a.coverage].text}</span>
            </div>
            <p className="text-sm italic text-slate-700">&ldquo;{a.question}&rdquo;</p>
            {a.warnings.map((w) => <Alert key={w} kind="warning">{w}</Alert>)}
            {a.notes.map((n) => <p key={n} className="text-xs text-slate-600">{n}</p>)}
            {a.paragraphs.map((p, i) => (
              <p key={i} className="text-sm leading-relaxed">{p.text} {p.source_ids.map((id) => <a key={id} href={`#src-${id}`} className="ml-0.5 align-super text-xs font-semibold text-accent-700 underline" aria-label={`Source ${num(id)}`}>[{num(id)}]</a>)}</p>
            ))}
            <p className="border-t border-navy-100 pt-2 text-xs text-slate-600">{a.disclaimer}</p>
          </div>
          {a.sources.length > 0 && (
            <div className="card">
              <h2 className="h2">Sources</h2>
              <ol className="mt-2 space-y-3 text-sm">
                {a.sources.map((s, i) => (
                  <li key={s.id} id={`src-${s.id}`} className={s.cited ? "" : "opacity-70"}>
                    <p><span className="font-semibold">[{i + 1}] {s.heading}</span> <span className="ml-1 rounded bg-navy-50 px-1.5 py-0.5 text-xs">{s.classification_label}</span>{!s.cited && <span className="ml-1 text-xs text-slate-600">(found, not used)</span>}</p>
                    <p className="text-slate-700">{s.excerpt}</p>
                    <a className="text-xs text-accent-700 underline" href={s.url} target="_blank" rel="noopener noreferrer">{s.source_title}</a>
                    {s.verified_on && <span className="text-xs text-slate-600"> · summary checked {new Date(s.verified_on).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" })}</span>}
                  </li>
                ))}
              </ol>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
