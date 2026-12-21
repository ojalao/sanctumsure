"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Alert, Field } from "@/components/ui";
import { api, errorText, setTokens } from "@/lib/api";

function Accept() {
  const router = useRouter();
  const token = useSearchParams().get("token") ?? "";
  const [full_name, setName] = useState("");
  const [password, setPw] = useState("");
  const [err, setErr] = useState<string | null>(null);
  async function submit(e: React.FormEvent) {
    e.preventDefault(); setErr(null);
    try {
      const r = await api<{ access_token: string; refresh_token: string }>("/api/auth/invitations/accept", { body: { token, full_name: full_name || null, password } }, false);
      setTokens(r.access_token, r.refresh_token); router.push("/app");
    } catch (e) { setErr(errorText(e)); }
  }
  return (
    <form onSubmit={submit} className="space-y-4">
      <h1 className="h1">Accept your invitation</h1>
      <p className="text-sm text-slate-700">If you already have an account, enter your existing password. Otherwise enter your name and choose a password.</p>
      {err && <Alert kind="error">{err}</Alert>}
      <Field id="n" label="Your full name (new accounts)"><input id="n" className="input" value={full_name} onChange={(e) => setName(e.target.value)} /></Field>
      <Field id="p" label="Password"><input id="p" type="password" className="input" value={password} onChange={(e) => setPw(e.target.value)} /></Field>
      <button className="btn-primary w-full">Accept invitation</button>
    </form>
  );
}
export default function Page() { return <Suspense><Accept /></Suspense>; }
