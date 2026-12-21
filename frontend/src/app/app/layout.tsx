"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { SessionProvider, useSession } from "@/lib/session";

function Shell({ children }: { children: React.ReactNode }) {
  const { me, meta, signOut } = useSession();
  const path = usePathname();
  const [open, setOpen] = useState(false);
  const churchFromPath = path.match(/\/app\/churches\/([^/]+)/)?.[1];
  const churches = me.memberships.filter((m) => m.organisation_type === "church");
  const denoms = me.memberships.filter((m) => ["denomination", "region", "district"].includes(m.organisation_type));
  const platform = me.memberships.filter((m) => m.organisation_type === "platform");
  const church = churchFromPath ?? churches[0]?.organisation_id;
  const c = church ? `/app/churches/${church}` : null;

  const nav: { href: string; label: string; show: boolean }[] = [
    { href: "/app", label: "Dashboard", show: true },
    { href: "/app/churches", label: "My Churches", show: churches.length > 1 || denoms.length > 0 || platform.length > 0 },
    { href: "/app/trustee", label: "My trustee tasks", show: me.memberships.some((m) => m.role === "church_trustee") },
    { href: c ? `${c}/application` : "/app", label: "Registration", show: !!c },
    { href: c ? `${c}/documents` : "/app", label: "Documents", show: !!c },
    { href: c ? `${c}/trustees` : "/app", label: "Trustees", show: !!c },
    { href: c ? `${c}/governance` : "/app", label: "Governance", show: !!c },
    { href: c ? `${c}/compliance` : "/app", label: "Annual Compliance", show: !!c },
    { href: denoms[0] ? `/app/denominations/${denoms[0].organisation_id}` : "/app/coming/reports", label: "Reports", show: true },
    { href: "/app/notifications", label: "Notifications", show: true },
    { href: c ? `${c}/team` : "/app/rules", label: "Administration", show: true },
    { href: "/app/assistant", label: "Ask about charity rules", show: true },
    { href: "/app/regulatory", label: "Regulatory updates", show: platform.some((m) => ["regulatory_admin", "platform_super_admin", "platform_support_admin"].includes(m.role)) },
    { href: "/app/rules", label: "Regulatory rules", show: true },
    { href: "/app/billing", label: "Plan and billing", show: me.memberships.some((m) => ["church_admin", "denomination_admin"].includes(m.role)) },
    { href: "/app/admin", label: "Platform administration", show: platform.some((m) => ["platform_super_admin", "platform_support_admin"].includes(m.role)) },
    { href: "/app/support", label: "Help and Support", show: true },
  ];

  return (
    <div className="min-h-screen lg:flex">
      <header className="flex items-center justify-between bg-navy-900 px-4 py-3 text-white lg:hidden">
        <span className="font-bold">{meta.product_name}</span>
        <button className="btn border border-white/30 px-3 py-1 text-white" aria-expanded={open} aria-controls="sidenav" onClick={() => setOpen(!open)}>Menu</button>
      </header>
      <nav id="sidenav" aria-label="Main" className={`${open ? "block" : "hidden"} w-full bg-navy-900 text-navy-100 lg:block lg:min-h-screen lg:w-64 lg:shrink-0`}>
        <div className="hidden px-5 py-5 lg:block">
          <p className="text-lg font-bold text-white">{meta.product_name}</p>
          {meta.environment !== "production" && <p className="mt-1 inline-block rounded bg-amber-400 px-1.5 text-[10px] font-bold uppercase text-navy-950">{meta.environment}</p>}
        </div>
        <ul className="space-y-0.5 px-3 pb-4">
          {nav.filter((n) => n.show).map((n) => {
            const active = n.href === "/app" ? path === "/app" : path.startsWith(n.href);
            return (
              <li key={n.label}>
                <Link href={n.href} onClick={() => setOpen(false)} aria-current={active ? "page" : undefined}
                  className={`block rounded-md px-3 py-2 text-sm ${active ? "bg-navy-700 font-semibold text-white" : "hover:bg-navy-800 hover:text-white"}`}>{n.label}</Link>
              </li>
            );
          })}
        </ul>
        <div className="border-t border-navy-800 px-5 py-4 text-xs">
          <p className="font-semibold text-white">{me.full_name}</p>
          <p className="truncate">{me.email}</p>
          <div className="mt-2 flex gap-3">
            <Link href="/app/security" className="underline">Security</Link>
            <button onClick={signOut} className="underline">Sign out</button>
          </div>
        </div>
      </nav>
      <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-8">{children}</main>
    </div>
  );
}

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return <SessionProvider><Shell>{children}</Shell></SessionProvider>;
}
