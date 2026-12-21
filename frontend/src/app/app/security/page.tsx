"use client";
import { useEffect, useState } from "react";
import { Alert, Field } from "@/components/ui";
import { api, errorText, setTokens } from "@/lib/api";
import { useSession } from "@/lib/session";

export default function Security() {
  const { me, reload } = useSession();
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [msg, setMsg] = useState<{ k: "error" | "success"; t: string } | null>(null);
  const [required, setRequired] = useState(false);
  useEffect(() => { setRequired(new URLSearchParams(window.location.search).get("mfa") === "required"); }, []);
  return (
    <div className="card max-w-xl space-y-4">
      <h1 className="h1">Account security</h1>
      {required && !me.mfa_enabled && <Alert kind="warning">Your role can see many churches&apos; information, so two-step verification must be on before you carry on.</Alert>}
      {msg && <Alert kind={msg.k}>{msg.t}</Alert>}
      {me.mfa_enabled ? <Alert kind="success">Two-step verification is on.</Alert> : !setup ? (
        <><p className="text-sm">Two-step verification protects church and trustee information even if your password is stolen. You will need an authenticator app, such as Microsoft Authenticator or Google Authenticator.</p>
          <button className="btn-primary" onClick={async () => setSetup(await api("/api/auth/mfa/setup", { method: "POST" }))}>Turn on two-step verification</button></>
      ) : (
        <><p className="text-sm">In your authenticator app, add an account using this key:</p>
          <p className="break-all rounded bg-navy-50 p-3 font-mono text-sm">{setup.secret}</p>
          <Field id="c" label="Then enter the 6-digit code it shows"><input id="c" className="input max-w-[10rem]" inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} /></Field>
          <button className="btn-primary" onClick={async () => { try { const r = await api<{ access_token: string }>("/api/auth/mfa/enable", { body: { code } }); setTokens(r.access_token); await reload(); setMsg({ k: "success", t: "Two-step verification is now on." }); } catch (e) { setMsg({ k: "error", t: errorText(e) }); } }}>Confirm</button></>
      )}
    </div>
  );
}
