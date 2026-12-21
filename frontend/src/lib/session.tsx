"use client";
import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, hasSession, signOutEverywhere } from "@/lib/api";
import type { Me, Meta } from "@/lib/types";

type Ctx = { me: Me; meta: Meta; reload: () => Promise<void>; signOut: () => void };
const SessionCtx = createContext<Ctx | null>(null);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [meta, setMeta] = useState<Meta | null>(null);
  const reload = useCallback(async () => {
    try { setMe(await api<Me>("/api/auth/me")); } catch { router.replace("/login"); }
  }, [router]);
  useEffect(() => {
    if (!hasSession()) { router.replace("/login"); return; }
    reload();
    fetch("/api/meta").then((r) => r.json()).then(setMeta);
  }, [reload, router]);
  const signOut = async () => { await signOutEverywhere(); router.replace("/login"); };
  if (!me || !meta) return <p className="p-8 text-sm" role="status">Loading…</p>;
  return <SessionCtx.Provider value={{ me, meta, reload, signOut }}>{children}</SessionCtx.Provider>;
}

export function useSession() {
  const c = useContext(SessionCtx);
  if (!c) throw new Error("useSession outside provider");
  return c;
}
