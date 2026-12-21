"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Loading } from "@/components/ui";
import { api } from "@/lib/api";

type Org = { id: string; name: string; type: string; is_demo: boolean };

export default function MyChurches() {
  const [orgs, setOrgs] = useState<Org[] | null>(null);
  useEffect(() => { api<Org[]>("/api/orgs", { params: { type: "church" } }).then(setOrgs); }, []);
  if (!orgs) return <Loading />;
  return (
    <div className="space-y-4">
      <h1 className="h1">My churches</h1>
      <p className="text-sm text-slate-700">Churches you are authorised to work with.</p>
      <ul className="divide-y divide-navy-100 rounded-xl border border-navy-100 bg-white">
        {orgs.map((o) => (
          <li key={o.id} className="flex items-center justify-between px-4 py-3">
            <Link href={`/app/churches/${o.id}`} className="font-medium text-navy-900 underline-offset-2 hover:underline">{o.name}</Link>
            {o.is_demo && <span className="rounded bg-amber-100 px-2 text-xs font-semibold text-amber-900">Demo data</span>}
          </li>
        ))}
        {orgs.length === 0 && <li className="px-4 py-3 text-sm">No churches yet.</li>}
      </ul>
    </div>
  );
}
