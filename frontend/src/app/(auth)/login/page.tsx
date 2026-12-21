"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Alert, Field } from "@/components/ui";
import { api, errorText, setTokens } from "@/lib/api";

type T = { access_token?: string; refresh_token?: string; mfa_required?: boolean; challenge_token?: string };

export default function Login() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [challenge, setChallenge] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault(); setErr(null); setBusy(true);
    try {
      const r = challenge
        ? await api<T>("/api/auth/mfa/verify", { body: { challenge_token: challenge, code } }, false)
        : await api<T>("/api/auth/login", { body: { email, password } }, false);
      if (r.mfa_required) { setChallenge(r.challenge_token!); return; }
      setTokens(r.access_token!, r.refresh_token!);
      router.push("/app");
    } catch (e) { setErr(errorText(e)); } finally { setBusy(false); }
  }

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      <h1 className="h1">{challenge ? "Enter your verification code" : "Sign in"}</h1>
      {err && <Alert kind="error">{err}</Alert>}
      {!challenge ? (<>
        <Field id="email" label="Email address"><input id="email" className="input" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
        <Field id="password" label="Password"><input id="password" className="input" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
      </>) : (
        <Field id="code" label="6-digit code from your authenticator app"><input id="code" className="input tracking-widest" inputMode="numeric" autoComplete="one-time-code" maxLength={8} value={code} onChange={(e) => setCode(e.target.value)} /></Field>
      )}
      <button className="btn-primary w-full" disabled={busy}>{busy ? "Signing in…" : "Continue"}</button>
      <p className="text-center text-sm">New to the platform? <Link className="font-semibold text-accent-700 underline" href="/signup">Create an account</Link></p>
    </form>
  );
}
