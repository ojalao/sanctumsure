"use client";
import type { Light } from "@/lib/types";

const LIGHT: Record<Light, { dot: string; text: string; label: string }> = {
  green: { dot: "bg-emerald-600", text: "text-emerald-800 bg-emerald-50 border-emerald-200", label: "Completed" },
  amber: { dot: "bg-amber-500", text: "text-amber-900 bg-amber-50 border-amber-200", label: "Awaiting information or review" },
  red: { dot: "bg-red-600", text: "text-red-800 bg-red-50 border-red-200", label: "Outstanding or overdue" },
  grey: { dot: "bg-slate-400", text: "text-slate-700 bg-slate-50 border-slate-200", label: "Not yet started" },
};

/** Traffic light badge. Colour is never the only signal: the status is also written out. */
export function StatusBadge({ light, text }: { light: Light; text?: string }) {
  const l = LIGHT[light];
  return (
    <span className={`inline-flex items-center gap-2 rounded-full border px-2.5 py-0.5 text-xs font-medium ${l.text}`}>
      <span aria-hidden className={`h-2.5 w-2.5 rounded-full ${l.dot}`} />
      {text ?? l.label}
    </span>
  );
}

export function Alert({ kind = "info", children }: { kind?: "info" | "error" | "success" | "warning"; children: React.ReactNode }) {
  const c = { info: "border-navy-100 bg-navy-50 text-navy-900", error: "border-red-200 bg-red-50 text-red-900", success: "border-emerald-200 bg-emerald-50 text-emerald-900", warning: "border-amber-200 bg-amber-50 text-amber-900" }[kind];
  return <div role={kind === "error" ? "alert" : "status"} className={`rounded-md border p-3 text-sm ${c}`}>{children}</div>;
}

export function Field({ label, hint, children, id }: { label: string; hint?: string; children: React.ReactNode; id: string }) {
  return (
    <div>
      <label htmlFor={id} className="label">{label}</label>
      {children}
      {hint && <p id={`${id}-hint`} className="hint">{hint}</p>}
    </div>
  );
}

export function Progress({ value }: { value: number }) {
  return (
    <div className="w-full" role="progressbar" aria-valuenow={value} aria-valuemin={0} aria-valuemax={100} aria-label="Registration progress">
      <div className="h-2.5 w-full rounded-full bg-navy-100"><div className="h-2.5 rounded-full bg-accent-700" style={{ width: `${value}%` }} /></div>
    </div>
  );
}

export function Loading() {
  return <p className="text-sm text-slate-600" role="status">Loading…</p>;
}

export const OUTCOME_HELP: Record<string, string> = {
  registration_required: "The church must apply to register with the Charity Commission.",
  eligible_for_voluntary_registration: "The church is not required to register at the moment.",
  currently_excepted_prepare_for_2031: "The church is excepted for now, but the exception ends on 31 March 2031.",
  already_registered: "The church is already on the Register of Charities.",
  potentially_part_of_another_charity: "Another charity may be responsible for the church's registration.",
  further_assessment_required: "We need more information, or professional advice, to reach a view.",
  outside_jurisdiction: "Another charity regulator is likely to be responsible.",
};
