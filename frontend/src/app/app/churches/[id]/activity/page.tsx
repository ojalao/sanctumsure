"use client";
import { useEffect, useState } from "react";
import { Alert, Loading } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useChurchId } from "@/lib/useChurchId";

type A = { id: string; at: string; action: string; actor: string; entity_type: string; before: object | null; after: object | null };

export default function Activity() {
  const id = useChurchId();
  const [rows, setRows] = useState<A[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api<A[]>(`/api/orgs/${id}/audit`).then(setRows).catch((e) => setErr(errorText(e))); }, [id]);
  if (err) return <Alert kind="error">{err}</Alert>;
  if (!rows) return <Loading />;
  return (
    <div className="space-y-4">
      <h1 className="h1">Audit trail</h1>
      <p className="text-sm text-slate-700">Every change is recorded with who made it and when. Entries cannot be edited or deleted.</p>
      <ol className="space-y-2">{rows.map((r) => (
        <li key={r.id} className="card py-3 text-sm"><p><strong>{r.action}</strong> by {r.actor} · {new Date(r.at).toLocaleString("en-GB")}</p>
          {(r.before || r.after) && <details className="mt-1"><summary className="cursor-pointer text-accent-700">Details</summary><pre className="mt-1 overflow-x-auto rounded bg-navy-50 p-2 text-xs">{JSON.stringify({ before: r.before, after: r.after }, null, 2)}</pre></details>}
        </li>
      ))}</ol>
    </div>
  );
}
