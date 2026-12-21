"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Alert, Loading } from "@/components/ui";
import { api, errorText } from "@/lib/api";

type Item = { id: string; kind: string; title: string; body: string; link: string | null; organisation: string | null; created_at: string; read: boolean };

export default function Notifications() {
  const [d, setD] = useState<{ unread: number; items: Item[] } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = async () => { try { setD(await api(`/api/me/notifications`)); } catch (e) { setErr(errorText(e)); } };
  useEffect(() => { load(); }, []);
  const read = async (i: Item) => { if (!i.read) await api(`/api/me/notifications/${i.id}/read`, { method: "POST" }).catch(() => undefined); };
  if (!d) return err ? <Alert kind="error">{err}</Alert> : <Loading />;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div><h1 className="h1">Notifications</h1><p className="mt-1 text-sm text-slate-700">{d.unread ? `${d.unread} unread` : "You're up to date"}. Reminders about deadlines, reviews and approvals appear here and, if your church has chosen, by email.</p></div>
        {d.unread > 0 && <button className="btn-ghost" onClick={async () => { await api(`/api/me/notifications/read-all`, { method: "POST" }); load(); }}>Mark all as read</button>}
      </div>
      {d.items.length === 0 && <p className="text-sm text-slate-700">No notifications yet.</p>}
      <ul className="space-y-2">
        {d.items.map((i) => (
          <li key={i.id} className={`card ${i.read ? "" : "border-l-4 border-l-accent-700"}`}>
            <p className="text-xs text-slate-600">{new Date(i.created_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}{i.organisation ? ` · ${i.organisation}` : ""}{i.read ? "" : " · Unread"}</p>
            <h2 className="font-semibold">{i.link ? <Link className="underline" href={i.link} onClick={() => read(i)}>{i.title}</Link> : i.title}</h2>
            <p className="text-sm text-slate-700">{i.body}</p>
            {!i.read && <button className="mt-1 text-xs underline" onClick={async () => { await read(i); load(); }}>Mark as read</button>}
          </li>
        ))}
      </ul>
    </div>
  );
}
