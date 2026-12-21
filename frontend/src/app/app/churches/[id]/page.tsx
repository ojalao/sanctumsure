"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Alert, Loading, OUTCOME_HELP, Progress, StatusBadge } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import type { DashItem, Light } from "@/lib/types";
import { useChurchId } from "@/lib/useChurchId";

type Dash = {
  church: { name: string; legal_name: string; denomination: string | null; parent: string | null; charity_number: string | null; is_demo: boolean };
  registration_status: string;
  eligibility: { outcome: string | null; label: string | null; assessed_at: string | null; overridden: boolean };
  progress_percent: number; items: DashItem[]; outstanding_information: string[];
  upcoming_deadlines: { title: string; due: string; days: number; status: Light }[];
  recent_activity: { at: string; action: string; actor: string }[];
  regulatory_flags_open: number;
};

const LINKS: Record<string, string> = { onboarding: "onboarding", eligibility: "eligibility", trustees: "trustees", documents: "documents", annual_compliance: "compliance", application: "application" };
const ACTION: Record<string, string> = {
  "activity.added": "Church activity added", "activity.updated": "Church activity changed", "activity.removed": "Church activity removed",
  "trustee.invited": "Trustee invited to their account", "trustee.details_confirmed": "Trustee confirmed their details",
  "trustee.declaration.eligibility": "Trustee eligibility declaration made", "trustee.declaration.conflicts_of_interest": "Trustee conflicts of interest declaration made",
  "application.started": "Registration application started", "application.answers_saved": "Application answers changed", "application.refreshed": "Application refreshed from records",
  "application.draft_created": "Application wording drafted", "application.draft_edited": "Application wording edited", "application.draft_approved": "Application wording approved",
  "application.approval_rule": "Approval rule changed", "application.approval_requested": "Trustees asked to approve the application", "application.returned_to_draft": "Application returned to draft after a change",
  "application.approved": "A trustee approved the application", "application.changes_requested": "A trustee asked for changes", "application.approved_by_trustees": "Application approved by the trustees", "application.pack_downloaded": "Application pack downloaded",
  "application.submission_recorded": "Submission to the Charity Commission recorded", "application.outcome.registered": "Registration confirmed by the Charity Commission",
  "application.outcome.refused": "Refusal recorded", "application.outcome.withdrawn": "Application withdrawn",
  "church.created": "Church workspace created", "church.profile_updated": "Church details updated", "church.onboarding_completed": "Onboarding completed",
  "assessment.run": "Eligibility assessment run", "assessment.overridden": "Assessment reviewed by a professional", "trustee.added": "Trustee added",
  "invitation.created": "Person invited", "invitation.accepted": "Invitation accepted", "membership.updated": "Access changed", "financial_year.saved": "Financial year saved",
  "document.uploaded": "Document uploaded", "document.downloaded": "Document opened or downloaded", "document.link_issued": "Secure document link issued", "document.updated": "Document details changed", "document.archived": "Document archived", "document.reprocess": "Document read again", "document.rejected": "Upload not accepted", "church.ai_extraction_setting": "AI reading setting changed", "document.version_added": "New version of a document uploaded", "document.verified": "Document checked and verified",
  "document.blocked_by_scan": "Upload blocked by the security scan", "extraction.field.confirmed": "Extracted value confirmed", "extraction.field.corrected": "Extracted value corrected",
  "regulatory_flag.reviewed": "Guidance update checked", "extraction.field.rejected": "Extracted value rejected", "finance.updated_from_document": "Finances updated from verified accounts", "church.profile.updated_from_document": "Church details updated from a verified document",
};
const fmt = (d: string) => new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });

export default function ChurchDashboard() {
  const id = useChurchId();
  const [d, setD] = useState<Dash | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api<Dash>(`/api/churches/${id}/dashboard`).then(setD).catch((e) => setErr(errorText(e))); }, [id]);
  if (err) return <Alert kind="error">{err}</Alert>;
  if (!d) return <Loading />;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="h1">{d.church.name}</h1>
          <p className="text-sm text-slate-700">{d.church.denomination ?? "Denomination not set"}{d.church.parent ? ` · ${d.church.parent}` : ""}{d.church.charity_number ? ` · Charity no. ${d.church.charity_number}` : ""}</p>
        </div>
        {d.church.is_demo && <span className="rounded bg-amber-100 px-2 py-1 text-xs font-semibold text-amber-900">Demonstration data</span>}
      </div>

      {d.regulatory_flags_open > 0 && (
        <Alert kind="warning">Official guidance has changed in a way that may affect your records. <Link className="font-semibold underline" href={`/app/churches/${id}/regulatory`}>{d.regulatory_flags_open === 1 ? "1 update to check" : `${d.regulatory_flags_open} updates to check`}</Link></Alert>
      )}

      <section className="card space-y-3" aria-labelledby="prog">
        <div className="flex items-center justify-between"><h2 id="prog" className="h2">Registration progress</h2><span className="text-2xl font-bold text-navy-900">{d.progress_percent}%</span></div>
        <Progress value={d.progress_percent} />
        {d.eligibility.outcome ? (
          <p className="text-sm"><strong>Eligibility:</strong> {d.eligibility.label}{d.eligibility.overridden ? " (professionally reviewed)" : ""}. {OUTCOME_HELP[d.eligibility.outcome]}</p>
        ) : (
          <p className="text-sm">Start by checking whether your church needs to register. <Link className="font-semibold text-accent-700 underline" href={`/app/churches/${id}/eligibility`}>Check eligibility</Link></p>
        )}
      </section>

      <section aria-labelledby="status"><h2 id="status" className="h2 mb-3">Status</h2>
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {d.items.map((i) => (
            <li key={i.key} className="card flex flex-col gap-2">
              <div className="flex items-center justify-between gap-2"><h3 className="font-semibold">{i.label}</h3><StatusBadge light={i.light} /></div>
              <p className="text-sm text-slate-700">{i.detail}</p>
              {i.missing && i.missing.length > 0 && <p className="text-sm text-slate-700"><span className="font-medium">Still needed:</span> {i.missing.join("; ")}</p>}
              {LINKS[i.key] && <Link href={`/app/churches/${id}/${LINKS[i.key]}`} className="mt-auto text-sm font-semibold text-accent-700 underline">Open {i.label.toLowerCase()}</Link>}
            </li>
          ))}
        </ul>
      </section>

      <div className="grid items-start gap-6 lg:grid-cols-3">
        <section className="card" aria-labelledby="out"><h2 id="out" className="h2">Outstanding information</h2>
          {d.outstanding_information.length ? <ul className="mt-2 list-disc pl-5 text-sm">{d.outstanding_information.map((m) => <li key={m}>{m}</li>)}</ul> : <p className="mt-2 text-sm">Nothing outstanding in the church profile.</p>}
          {d.outstanding_information.length > 0 && <Link href={`/app/churches/${id}/onboarding`} className="btn-primary mt-3">Continue onboarding</Link>}
        </section>
        <section className="card" aria-labelledby="dl"><h2 id="dl" className="h2">Upcoming deadlines</h2>
          {d.upcoming_deadlines.length ? <ul className="mt-2 space-y-2 text-sm">{d.upcoming_deadlines.map((x) => <li key={x.title} className="flex flex-col"><span className="font-medium">{x.title}</span><span>{fmt(x.due)} ({x.days >= 0 ? `${x.days} days` : `${-x.days} days overdue`})</span></li>)}</ul> : <p className="mt-2 text-sm">No deadlines yet.</p>}
        </section>
        <section className="card" aria-labelledby="act"><h2 id="act" className="h2">Recent activity</h2>
          <ul className="mt-2 space-y-2 text-sm">{d.recent_activity.map((a, n) => <li key={n}><span className="font-medium">{ACTION[a.action] ?? a.action}</span><br /><span className="text-xs text-slate-600">{a.actor} · {new Date(a.at).toLocaleString("en-GB")}</span></li>)}</ul>
          <Link href={`/app/churches/${id}/activity`} className="mt-2 inline-block text-sm text-accent-700 underline">Full audit trail</Link>
        </section>
      </div>
    </div>
  );
}
