import axios, { AxiosError } from "axios";

export const API_PREFIX = "/api/v1";
export const TOKEN_KEY = "wq.token";

// The token lives in sessionStorage: it survives a reload but is dropped when the tab closes.
export const tokenStore = {
  get: (): string | null => {
    try {
      return sessionStorage.getItem(TOKEN_KEY);
    } catch {
      return null;
    }
  },
  set: (t: string) => {
    try {
      sessionStorage.setItem(TOKEN_KEY, t);
    } catch {
      /* storage blocked: the session lasts until reload */
    }
  },
  clear: () => {
    try {
      sessionStorage.removeItem(TOKEN_KEY);
    } catch {
      /* ignore */
    }
  },
};

export const api = axios.create({ baseURL: API_PREFIX, timeout: 180_000 });

api.interceptors.request.use((cfg) => {
  const t = tokenStore.get();
  if (t) cfg.headers.Authorization = `Bearer ${t}`;
  return cfg;
});

let unauthorizedHandler: (() => void) | null = null;
export function setUnauthorizedHandler(fn: (() => void) | null) {
  unauthorizedHandler = fn;
}

api.interceptors.response.use(
  (r) => r,
  (e: AxiosError) => {
    if (e.response?.status === 401 && !String(e.config?.url ?? "").startsWith("/auth/")) unauthorizedHandler?.();
    return Promise.reject(e);
  },
);

/** Backend URLs arrive as "/api/v1/..."; axios already prefixes baseURL. */
export function apiPath(url: string): string {
  return url.startsWith(API_PREFIX) ? url.slice(API_PREFIX.length) : url;
}

/** Human-readable message from the backend error shape {detail: {message, errors?}}. */
export function errorMessage(e: unknown, fallback = "Something went wrong."): string {
  if (axios.isAxiosError(e)) {
    if (!e.response) return e.code === "ECONNABORTED" ? "The request timed out." : "Cannot reach the server.";
    const d = (e.response.data as { detail?: unknown } | undefined)?.detail;
    if (typeof d === "string") return d;
    if (d && typeof d === "object") {
      const o = d as { message?: string; errors?: { loc?: unknown[]; msg?: string }[] };
      if (o.errors?.length) {
        return o.errors
          .map((x) => `${(x.loc ?? []).filter((p) => p !== "body").join(".")}: ${x.msg ?? ""}`.replace(/^: /, ""))
          .join("; ");
      }
      if (o.message) return o.message;
    }
    return `${fallback} (HTTP ${e.response.status})`;
  }
  return e instanceof Error ? e.message : fallback;
}

export function cleanParams(p: Record<string, unknown>): Record<string, string | number | boolean> {
  const out: Record<string, string | number | boolean> = {};
  for (const [k, v] of Object.entries(p)) {
    if (v === undefined || v === null || v === "") continue;
    out[k] = v as string | number | boolean;
  }
  return out;
}

/** Downloads a protected file (CSV, PDF) with the auth header and saves it in the browser. */
export async function downloadFile(path: string, fallbackName: string, params?: Record<string, unknown>) {
  const r = await api.get(path, { params: params ? cleanParams(params) : undefined, responseType: "blob" });
  const cd = String(r.headers["content-disposition"] ?? "");
  const name = /filename="?([^";]+)"?/.exec(cd)?.[1] ?? fallbackName;
  const url = URL.createObjectURL(r.data as Blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
