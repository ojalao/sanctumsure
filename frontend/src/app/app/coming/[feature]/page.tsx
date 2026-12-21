import Link from "next/link";

const FEATURES: Record<string, { title: string; phase: string; text: string }> = {
  documents: { title: "Documents", phase: "Phase 2", text: "Secure upload of constitutions, accounts and policies in common formats, malware scanning, OCR, AI classification and extraction with mandatory human verification." },
  governance: { title: "Governance and safeguarding", phase: "Phase 3 and 5", text: "Policies, policy reviews, safeguarding lead and training dates, conflicts of interest, risk register and insurance records." },
  reports: { title: "Reports", phase: "Phase 4", text: "Registration readiness, missing documents, trustee register and denominational reports with PDF, Excel and CSV export." },
  notifications: { title: "Notifications", phase: "Phase 5", text: "Email and in-app reminders for deadlines, reviews and outstanding tasks, with configurable templates and recipients." },
  help: { title: "Help and support", phase: "Phase 6 and 7", text: "A regulatory assistant that answers with citations to official sources, plus a support ticket service." },
};

export default async function Coming({ params }: { params: Promise<{ feature: string }> }) {
  const { feature } = await params;
  const f = FEATURES[feature] ?? { title: "Coming soon", phase: "a later phase", text: "" };
  return (
    <div className="card max-w-2xl space-y-3">
      <h1 className="h1">{f.title}</h1>
      <p className="text-sm"><strong>Not available yet.</strong> This module is planned for {f.phase} of the build.</p>
      <p className="text-sm text-slate-700">{f.text}</p>
      <Link href="/app" className="btn-ghost">Back to dashboard</Link>
    </div>
  );
}
