"use client";
import { useEffect, useState } from "react";
import { Alert, Field, Loading } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useChurchId } from "@/lib/useChurchId";

type M = { membership_id: string; user_id: string; full_name: string; email: string; role: string; status: string; expires_at: string | null };

export default function Team() {
  const id = useChurchId();
  const { meta, me } = useSession();
  const [rows, setRows] = useState<M[] | null>(null);
  const [inv, setInv] = useState({ email: "", role: "church_trustee", expires_at: "" });
  const [msg, setMsg] = useState<{ k: "error" | "success"; t: string } | null>(null);
  const load = () => api<M[]>(`/api/orgs/${id}/members`).then(setRows).catch((e) => setMsg({ k: "error", t: errorText(e) }));
  useEffect(() => { load(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  async function invite(e: React.FormEvent) {
    e.preventDefault();
    try { await api(`/api/orgs/${id}/invitations`, { body: { ...inv, expires_at: inv.expires_at ? new Date(inv.expires_at).toISOString() : null } }); setMsg({ k: "success", t: `Invitation sent to ${inv.email}` }); setInv({ ...inv, email: "" }); }
    catch (e) { setMsg({ k: "error", t: errorText(e) }); }
  }
  async function change(m: M, body: object) {
    try { await api(`/api/orgs/${id}/members/${m.membership_id}`, { method: "PATCH", body }); load(); } catch (e) { setMsg({ k: "error", t: errorText(e) }); }
  }
  if (!rows) return msg ? <Alert kind="error">{msg.t}</Alert> : <Loading />;
  const roles = ["church_admin", "church_trustee", "church_secretary", "treasurer", "compliance_officer", "external_adviser", "read_only"];
  return (
    <div className="space-y-6">
      <h1 className="h1">People and access</h1>
      {msg && <Alert kind={msg.k}>{msg.t}</Alert>}
      <div className="overflow-x-auto rounded-xl border border-navy-100 bg-white">
        <table className="w-full text-left text-sm"><caption className="sr-only">People with access</caption>
          <thead className="bg-navy-50"><tr><th className="p-3">Name</th><th className="p-3">Role</th><th className="p-3">Status</th><th className="p-3">Access ends</th><th className="p-3"><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>{rows.map((m) => (
            <tr key={m.membership_id} className="border-t border-navy-100">
              <td className="p-3 font-medium">{m.full_name}<br /><span className="text-xs text-slate-600">{m.email}</span></td>
              <td className="p-3"><select aria-label={`Role for ${m.full_name}`} className="input" value={m.role} disabled={m.user_id === me.id} onChange={(e) => change(m, { role: e.target.value })}>{roles.map((r) => <option key={r} value={r}>{meta.roles[r]}</option>)}{!roles.includes(m.role) && <option value={m.role}>{meta.roles[m.role] ?? m.role}</option>}</select></td>
              <td className="p-3 capitalize">{m.status}</td><td className="p-3">{m.expires_at ? new Date(m.expires_at).toLocaleDateString("en-GB") : "No end date"}</td>
              <td className="p-3">{m.user_id !== me.id && (m.status === "active" ? <button className="btn-ghost" onClick={() => change(m, { status: "suspended" })}>Suspend</button> : <button className="btn-ghost" onClick={() => change(m, { status: "active" })}>Restore</button>)}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      <form onSubmit={invite} className="card grid gap-4 sm:grid-cols-4">
        <h2 className="h2 sm:col-span-4">Invite someone</h2>
        <div className="sm:col-span-2"><Field id="ie" label="Email"><input id="ie" type="email" required className="input" value={inv.email} onChange={(e) => setInv({ ...inv, email: e.target.value })} /></Field></div>
        <Field id="ir" label="Role"><select id="ir" className="input" value={inv.role} onChange={(e) => setInv({ ...inv, role: e.target.value })}>{roles.map((r) => <option key={r} value={r}>{meta.roles[r]}</option>)}</select></Field>
        <Field id="ix" label="Access ends (optional)" hint="Useful for external advisers."><input id="ix" type="date" className="input" value={inv.expires_at} onChange={(e) => setInv({ ...inv, expires_at: e.target.value })} /></Field>
        <div><button className="btn-primary">Send invitation</button></div>
      </form>
    </div>
  );
}
