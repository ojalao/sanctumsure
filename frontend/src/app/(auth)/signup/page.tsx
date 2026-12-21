"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Alert, Field } from "@/components/ui";
import { api, errorText, setTokens } from "@/lib/api";

export default function Signup() {
  const router = useRouter();
  const [f, setF] = useState({ full_name: "", email: "", password: "", church_name: "", accept_terms: false });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  async function submit(e: React.FormEvent) {
    e.preventDefault(); setErr(null); setBusy(true);
    try {
      const r = await api<{ access_token: string; refresh_token: string }>("/api/auth/signup", { body: { ...f, church_name: f.church_name || null } }, false);
      setTokens(r.access_token, r.refresh_token);
      router.push("/app");
    } catch (e) { setErr(errorText(e)); } finally { setBusy(false); }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <h1 className="h1">Create your church account</h1>
      <p className="text-sm text-slate-700">Step 1 of 12. You can save your progress and come back at any time.</p>
      {err && <Alert kind="error">{err}</Alert>}
      <Field id="name" label="Your full name"><input id="name" className="input" autoComplete="name" required value={f.full_name} onChange={set("full_name")} /></Field>
      <Field id="email" label="Your email address" hint="Use your own email. Each person should have their own account; please do not share logins."><input id="email" className="input" type="email" autoComplete="email" required value={f.email} onChange={set("email")} aria-describedby="email-hint" /></Field>
      <Field id="pw" label="Choose a password" hint="At least 12 characters. A short phrase of several words works well."><input id="pw" className="input" type="password" autoComplete="new-password" required value={f.password} onChange={set("password")} aria-describedby="pw-hint" /></Field>
      <Field id="church" label="Church name" hint="Leave blank if you are joining an existing church or denomination by invitation."><input id="church" className="input" value={f.church_name} onChange={set("church_name")} aria-describedby="church-hint" /></Field>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={f.accept_terms} onChange={set("accept_terms")} /> <span>I agree to the terms of use and have read the privacy notice, which explains how church, trustee and religious affiliation information is handled.</span></label>
      <button className="btn-primary w-full" disabled={busy}>{busy ? "Creating…" : "Create account"}</button>
      <p className="text-center text-sm">Already registered? <Link className="font-semibold text-accent-700 underline" href="/login">Sign in</Link></p>
    </form>
  );
}
