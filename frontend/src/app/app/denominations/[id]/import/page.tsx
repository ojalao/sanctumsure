"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Alert, Field, Loading, StatusBadge } from "@/components/ui";
import { api, apiUpload, errorText } from "@/lib/api";

type FieldDef = { key: string; label: string; help: string };
type RowRes = { index: number; name: string; status: "ok" | "warning" | "error" | "duplicate"; messages: string[]; duplicate_of: { type: string; row?: number; id?: string; name?: string; reason: string } | null; create_units: string[] };
type Batch = {
  id: string; filename: string; status: string; headers: string[]; row_count: number; fields: FieldDef[];
  suggested_mapping: Record<string, { field: string; confidence: string; method: string }>; mapping: Record<string, string>;
  options: { create_missing_units: boolean; invite_admins: boolean }; sample?: string[][];
  summary?: { total: number; ok: number; warning: number; error: number; duplicate: number }; rows?: RowRes[];
  result: { created: number; skipped: number; invited: number; new_units: string[]; skipped_rows: { row: number; name: string; reason: string }[] } | null;
  created_at: string | null;
};
const LIGHT = { ok: "green", warning: "amber", error: "red", duplicate: "amber" } as const;
const WORD = { ok: "Ready", warning: "Ready, with warnings", error: "Will not be imported", duplicate: "Possible duplicate" };

export default function ImportChurches() {
  const { id } = useParams<{ id: string }>();
  const [b, setB] = useState<Batch | null>(null);
  const [past, setPast] = useState<Batch[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [opts, setOpts] = useState({ create_missing_units: false, invite_admins: false });
  const [decisions, setDecisions] = useState<Record<number, "create" | "skip">>({});
  const [show, setShow] = useState<"problems" | "all">("problems");
  const [confirm, setConfirm] = useState(false);

  useEffect(() => { api<Batch[]>(`/api/denominations/${id}/imports`).then(setPast).catch((e) => setErr(errorText(e))); }, [id]);
  const take = (x: Batch) => { setB(x); setMapping(x.mapping); setOpts(x.options); };

  async function upload(file: File) {
    setErr(null); setBusy(true);
    const fd = new FormData(); fd.append("file", file);
    try { take(await apiUpload<Batch>(`/api/denominations/${id}/imports`, fd)); setDecisions({}); }
    catch (e) { setErr(errorText(e)); } finally { setBusy(false); }
  }
  async function check() {
    setErr(null); setBusy(true);
    try { take(await api<Batch>(`/api/imports/${b!.id}/mapping`, { method: "PUT", body: { mapping, ...opts } })); }
    catch (e) { setErr(errorText(e)); } finally { setBusy(false); }
  }
  async function commit() {
    setErr(null); setBusy(true);
    try { take(await api<Batch>(`/api/imports/${b!.id}/commit`, { body: { confirm, duplicate_decisions: decisions } })); }
    catch (e) { setErr(errorText(e)); } finally { setBusy(false); }
  }
  async function cancel() {
    try { await api(`/api/imports/${b!.id}/cancel`, { method: "POST" }); setB(null); } catch (e) { setErr(errorText(e)); }
  }

  const step = !b ? 1 : b.status === "mapping" ? 2 : b.status === "validated" ? 3 : 4;
  const used = new Set(Object.values(mapping).filter(Boolean));
  const dupes = b?.rows?.filter((r) => r.status === "duplicate") ?? [];
  const undecided = dupes.filter((r) => !decisions[r.index]).length;
  const willCreate = b?.rows ? b.rows.filter((r) => r.status === "ok" || r.status === "warning" || (r.status === "duplicate" && decisions[r.index] === "create")).length : 0;

  return (
    <div className="space-y-6">
      <div>
        <p className="text-sm"><Link className="underline" href={`/app/denominations/${id}`}>Back to the overview</Link></p>
        <h1 className="h1">Import churches</h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-700">Upload your existing church register as a CSV or Excel (.xlsx) file, with one church per row and column headings in the first row. You check how the columns are matched and every row before anything is created. Possible duplicates are never merged automatically: you decide each one.</p>
      </div>
      <ol className="flex flex-wrap gap-2 text-sm" aria-label="Import steps">
        {["Upload", "Match columns", "Check rows", "Done"].map((s, i) => <li key={s} aria-current={step === i + 1 ? "step" : undefined} className={`rounded-full border px-3 py-1 ${step === i + 1 ? "border-navy-900 bg-navy-900 text-white" : step > i + 1 ? "border-emerald-200 bg-emerald-50" : "border-navy-100 bg-white"}`}>{i + 1}. {s}</li>)}
      </ol>
      {err && <Alert kind="error">{err}</Alert>}
      {busy && <p role="status" className="text-sm">Working…</p>}

      {step === 1 && (
        <section className="card space-y-3">
          <Field id="file" label="Church register (.csv or .xlsx, up to 5,000 churches)" hint="Useful columns: church name (required), address, town, postcode, region, district, charity number, annual income, financial year end, and the name and email of the person who will manage the church's account.">
            <input id="file" type="file" accept=".csv,.xlsx" className="input" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
          </Field>
          {past && past.length > 0 && (
            <div><h2 className="h2 mt-4">Earlier imports</h2>
              <ul className="mt-2 divide-y divide-navy-100 text-sm">{past.map((p) => (
                <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <span>{p.filename} · {p.row_count} rows · {p.created_at && new Date(p.created_at).toLocaleDateString("en-GB")}</span>
                  <span className="flex items-center gap-2">{p.status === "imported" ? <StatusBadge light="green" text={`${p.result?.created ?? 0} churches created`} /> : p.status === "cancelled" ? <StatusBadge light="grey" text="Cancelled" /> : <button className="underline" onClick={() => api<Batch>(`/api/imports/${p.id}`).then(take)}>Continue</button>}</span>
                </li>))}</ul>
            </div>
          )}
        </section>
      )}

      {step === 2 && b && (
        <section className="card space-y-4" aria-labelledby="map-h">
          <h2 id="map-h" className="h2">Match the columns in {b.filename}</h2>
          <p className="text-sm text-slate-700">{b.row_count} churches found. We suggested a match for each column we recognised. Check each one: anything left as &quot;Do not import&quot; is ignored.{Object.values(b.suggested_mapping).some((m) => m.method === "ai") && " Some suggestions came from AI, which saw only the column headings, never your data."}</p>
          <div className="overflow-x-auto"><table className="w-full text-left text-sm">
            <caption className="sr-only">Column matching</caption>
            <thead><tr className="bg-navy-50"><th className="p-2">Your column</th><th className="p-2">Example values</th><th className="p-2">Import as</th></tr></thead>
            <tbody>{b.headers.map((h, i) => {
              const s = b.suggested_mapping[h];
              return (
                <tr key={h} className="border-t border-navy-100">
                  <td className="p-2 font-medium">{h}{s && <span className="block text-xs font-normal text-slate-600">Suggested by {s.method === "ai" ? "AI" : "name"} ({s.confidence} confidence)</span>}</td>
                  <td className="p-2 text-slate-700">{(b.sample ?? []).map((r) => r[i]).filter(Boolean).slice(0, 3).join(" · ") || "(empty)"}</td>
                  <td className="p-2"><select aria-label={`Import ${h} as`} className="input" value={mapping[h] ?? ""} onChange={(e) => setMapping({ ...mapping, [h]: e.target.value })}>
                    <option value="">Do not import</option>
                    {b.fields.map((f) => <option key={f.key} value={f.key} disabled={used.has(f.key) && mapping[h] !== f.key}>{f.label}</option>)}
                  </select></td>
                </tr>
              );
            })}</tbody>
          </table></div>
          <fieldset className="space-y-2">
            <legend className="sr-only">Options</legend>
            <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={opts.create_missing_units} onChange={(e) => setOpts({ ...opts, create_missing_units: e.target.checked })} /> Create any regions and districts in the file that do not exist yet</label>
            <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={opts.invite_admins} onChange={(e) => setOpts({ ...opts, invite_admins: e.target.checked })} /> Invite each church&apos;s contact (from the contact email column) to manage the church&apos;s account</label>
          </fieldset>
          <div className="flex gap-2"><button className="btn-primary" disabled={busy || !Object.values(mapping).includes("name")} onClick={check}>Check the rows</button><button className="btn-ghost" onClick={cancel}>Cancel this import</button></div>
          {!Object.values(mapping).includes("name") && <p className="text-sm text-red-800">Choose which column holds the church name.</p>}
        </section>
      )}

      {step === 3 && b?.summary && b.rows && (
        <section className="card space-y-4" aria-labelledby="chk-h">
          <h2 id="chk-h" className="h2">Check the rows</h2>
          <ul className="grid grid-cols-2 gap-2 sm:grid-cols-4 text-sm">
            <li className="rounded-md border border-emerald-200 bg-emerald-50 p-2"><strong className="text-lg">{b.summary.ok + b.summary.warning}</strong> ready{b.summary.warning ? ` (${b.summary.warning} with warnings)` : ""}</li>
            <li className="rounded-md border border-amber-200 bg-amber-50 p-2"><strong className="text-lg">{b.summary.duplicate}</strong> possible duplicates</li>
            <li className="rounded-md border border-red-200 bg-red-50 p-2"><strong className="text-lg">{b.summary.error}</strong> will not be imported</li>
            <li className="rounded-md border border-navy-100 bg-navy-50 p-2"><strong className="text-lg">{willCreate}</strong> churches will be created</li>
          </ul>
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <label className="flex items-center gap-1"><input type="radio" name="show" checked={show === "problems"} onChange={() => setShow("problems")} /> Only rows that need attention</label>
            <label className="flex items-center gap-1"><input type="radio" name="show" checked={show === "all"} onChange={() => setShow("all")} /> All rows</label>
            <button className="underline" onClick={() => setB({ ...b, status: "mapping" })}>Change the column matching</button>
          </div>
          <div className="max-h-[32rem] overflow-auto rounded-md border border-navy-100"><table className="w-full text-left text-sm">
            <caption className="sr-only">Row check results</caption>
            <thead className="sticky top-0 bg-navy-50"><tr><th className="p-2">Row</th><th className="p-2">Church</th><th className="p-2">Result</th><th className="p-2">Details</th></tr></thead>
            <tbody>{b.rows.filter((r) => show === "all" || r.status !== "ok").map((r) => (
              <tr key={r.index} className="border-t border-navy-100 align-top">
                <td className="p-2">{r.index + 2}</td>
                <td className="p-2 font-medium">{r.name || <em>no name</em>}{r.create_units.length > 0 && <span className="block text-xs font-normal text-slate-600">Will create: {r.create_units.map((u) => u.split(":")[1]).join(" / ")}</span>}</td>
                <td className="p-2"><StatusBadge light={LIGHT[r.status]} text={WORD[r.status]} /></td>
                <td className="p-2">
                  <ul className="list-disc pl-4">{r.messages.map((m, i) => <li key={i}>{m}</li>)}</ul>
                  {r.duplicate_of?.type === "existing" && <p className="text-xs">Existing church: <Link className="underline" href={`/app/churches/${r.duplicate_of.id}`}>{r.duplicate_of.name}</Link></p>}
                  {r.status === "duplicate" && (
                    <fieldset className="mt-1 flex flex-wrap gap-3">
                      <legend className="sr-only">What to do with row {r.index + 2}</legend>
                      <label className="flex items-center gap-1"><input type="radio" name={`d-${r.index}`} checked={decisions[r.index] === "skip"} onChange={() => setDecisions({ ...decisions, [r.index]: "skip" })} /> Skip this row</label>
                      <label className="flex items-center gap-1"><input type="radio" name={`d-${r.index}`} checked={decisions[r.index] === "create"} onChange={() => setDecisions({ ...decisions, [r.index]: "create" })} /> It is a different church: create it</label>
                    </fieldset>
                  )}
                </td>
              </tr>
            ))}</tbody>
          </table></div>
          {dupes.length > 0 && <p className="text-sm">{undecided ? `Decide the ${undecided} possible duplicate${undecided === 1 ? "" : "s"} above before importing.` : "Every possible duplicate has a decision."} Records are never merged automatically.</p>}
          <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} /> Create {willCreate} churches{opts.invite_admins ? " and send invitations to their contacts" : ""}. I have checked the rows above.</label>
          <div className="flex gap-2"><button className="btn-primary" disabled={busy || undecided > 0 || !confirm || willCreate === 0} onClick={commit}>Import {willCreate} churches</button><button className="btn-ghost" onClick={cancel}>Cancel this import</button></div>
        </section>
      )}

      {step === 4 && b?.result && (
        <section className="card space-y-3">
          <Alert kind="success">{b.result.created} churches created{b.result.invited ? `, ${b.result.invited} invitations sent` : ""}{b.result.new_units.length ? `, new regions and districts: ${b.result.new_units.join(", ")}` : ""}. {b.result.skipped} rows skipped.</Alert>
          {b.result.skipped_rows.length > 0 && <details className="text-sm"><summary className="cursor-pointer underline">Rows that were skipped</summary><ul className="mt-2 list-disc pl-5">{b.result.skipped_rows.map((s) => <li key={s.row}>Row {s.row}: {s.name || "(no name)"} ({s.reason})</li>)}</ul></details>}
          <p className="text-sm text-slate-700">The uploaded file&apos;s contents have been deleted; only this summary is kept.</p>
          <div className="flex gap-2"><Link className="btn-primary" href={`/app/denominations/${id}`}>Go to the overview</Link><button className="btn-ghost" onClick={() => { setB(null); setConfirm(false); }}>Import another file</button></div>
        </section>
      )}
      {!b && past === null && !err && <Loading />}
    </div>
  );
}
