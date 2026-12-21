// Minimal API client. The access token lives in memory only. The refresh token is an httpOnly,
// SameSite=Strict cookie scoped to /api/auth that page scripts can't read (see docs/04-security.md).
// sessionStorage keeps only a "signed in" flag so a tab refresh knows to try the cookie.
let accessToken: string | null = null;
const FLAG = "ss_signed_in";

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    super(typeof detail === "string" ? detail : (detail as { message?: string })?.message ?? `Request failed (${status})`);
  }
}

/** Store a new access token after sign-in. Pass null to forget the session in this tab. */
export function setTokens(access: string | null) {
  accessToken = access;
  if (typeof window === "undefined") return;
  if (access) sessionStorage.setItem(FLAG, "1");
  else sessionStorage.removeItem(FLAG);
}

export function hasSession() {
  return typeof window !== "undefined" && (!!accessToken || !!sessionStorage.getItem(FLAG));
}

async function refresh(): Promise<boolean> {
  if (typeof window === "undefined" || !sessionStorage.getItem(FLAG)) return false;
  const r = await fetch("/api/auth/refresh", { method: "POST", credentials: "same-origin" });
  if (!r.ok) { setTokens(null); return false; }
  setTokens((await r.json()).access_token);
  return true;
}

/** Sign out: revokes this browser's session on the server and clears the cookie. */
export async function signOutEverywhere(): Promise<void> {
  await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" }).catch(() => undefined);
  setTokens(null);
}

export async function api<T = unknown>(path: string, opts: { method?: string; body?: unknown; params?: Record<string, string | number | undefined> } = {}, retry = true): Promise<T> {
  if (!accessToken && retry && path !== "/api/auth/login") await refresh();
  const qs = opts.params ? "?" + new URLSearchParams(Object.entries(opts.params).filter(([, v]) => v !== undefined && v !== "").map(([k, v]) => [k, String(v)])).toString() : "";
  const r = await fetch(path + qs, {
    method: opts.method ?? (opts.body ? "POST" : "GET"),
    headers: { "content-type": "application/json", ...(accessToken ? { authorization: `Bearer ${accessToken}` } : {}) },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  if (r.status === 401 && retry && (await refresh())) return api<T>(path, opts, false);
  if (r.status === 204) return undefined as T;
  const text = await r.text();
  const data = text ? JSON.parse(text) : undefined;
  if (r.status === 403 && data?.detail?.code === "mfa_required" && typeof window !== "undefined" && !window.location.pathname.startsWith("/app/security")) {
    window.location.assign("/app/security?mfa=required");
  }
  if (!r.ok) throw new ApiError(r.status, data?.detail ?? data);
  return data as T;
}

export function errorText(e: unknown): string {
  if (e instanceof ApiError) {
    const d = e.detail as unknown;
    if (Array.isArray(d)) return d.map((x: { msg?: string; loc?: string[] }) => `${x.loc?.slice(-1)[0] ?? ""}: ${x.msg}`).join("; ");
    if (d && typeof d === "object") {
      const o = d as Record<string, unknown>;
      if (o.missing) return `${o.message}: ${(o.missing as string[]).join(", ")}`;
      if (o.password) return (o.password as string[]).join(" ");
    }
    return e.message;
  }
  return "Something went wrong. Please try again.";
}

/** Multipart upload (documents). Same auth and refresh handling as api(). */
export async function apiUpload<T = unknown>(path: string, form: FormData, retry = true): Promise<T> {
  if (!accessToken && retry) await refresh();
  const r = await fetch(path, { method: "POST", headers: accessToken ? { authorization: `Bearer ${accessToken}` } : {}, body: form });
  if (r.status === 401 && retry && (await refresh())) return apiUpload<T>(path, form, false);
  const text = await r.text();
  const data = text ? JSON.parse(text) : undefined;
  if (!r.ok) throw new ApiError(r.status, data?.detail ?? data);
  return data as T;
}

/** Authenticated file download (e.g. the application pack). The file never gets a public URL. */
export async function downloadBlob(path: string, filename: string, retry = true): Promise<void> {
  if (!accessToken && retry) await refresh();
  const r = await fetch(path, { headers: accessToken ? { authorization: `Bearer ${accessToken}` } : {} });
  if (r.status === 401 && retry && (await refresh())) return downloadBlob(path, filename, false);
  if (!r.ok) {
    const text = await r.text();
    let detail: unknown = text;
    try { detail = JSON.parse(text)?.detail ?? text; } catch { /* plain text */ }
    throw new ApiError(r.status, detail);
  }
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
