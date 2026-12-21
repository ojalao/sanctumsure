"use client";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useSession } from "@/lib/session";

export default function AppHome() {
  const { me } = useSession();
  const router = useRouter();
  useEffect(() => {
    const d = me.memberships.find((m) => ["denomination", "region", "district"].includes(m.organisation_type));
    const c = me.memberships.find((m) => m.organisation_type === "church");
    const onlyTrustee = me.memberships.length > 0 && me.memberships.every((m) => m.role === "church_trustee");
    if (onlyTrustee) router.replace("/app/trustee");
    else if (d) router.replace(`/app/denominations/${d.organisation_id}`);
    else if (c) router.replace(`/app/churches/${c.organisation_id}`);
    else if (me.memberships.some((m) => m.organisation_type === "platform")) router.replace("/app/churches");
  }, [me, router]);
  if (me.memberships.length === 0)
    return (
      <div className="card max-w-xl">
        <h1 className="h1">Welcome, {me.full_name}</h1>
        <p className="mt-2 text-sm">You do not have access to any church or organisation yet. Ask your church or denominational administrator to invite you, or sign up again with a church name to create a new church workspace.</p>
      </div>
    );
  return <p role="status">Opening your dashboard…</p>;
}
