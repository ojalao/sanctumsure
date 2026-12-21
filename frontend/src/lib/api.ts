// Minimal API client. The access token lives in memory only; the refresh token
// is kept in sessionStorage so a tab refresh keeps you signed in. See
// docs/04-security.md: production moves refresh tokens to an httpOnly cookie.
let accessToken: string | null = null;
const RT = "ss_rt";

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    super(typeof detail === "string" ? detail : (detail as { message?: string })?.message ?? `Request failed (${status})`);
  }
}

export function setTokens(access: string | null, refresh?: string | null) {
  accessToken = access;
  if (typeof window === "undefined") return;
  if (refresh === null) sessionStorage.removeItem(RT);
  else if (refresh) sessionStorage.setItem(RT, refresh);
}

export function hasSession() {
  return typeof window !== "undefined" && (!!accessToken || !!sessionStorage.getItem(RT));
}

async function refresh(): Promise<boolean> {
  const rt = typeof window !== "undefined" ? sessionStorage.getItem(RT) : null;
  if (!rt) return false;
  const r = await fetch("/api/auth/refresh", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ refresh_token: rt }) });
  if (!r.ok) { setTokens(null, null); return false; }
  const j = await r.json();
  setTokens(j.access_token, j.refresh_token);
  return true;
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
