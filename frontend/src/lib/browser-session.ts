"use client";

import { ApiRequestError, getApiBaseUrl, isTransientSessionError, parseErrorBody } from "@/lib/api";

import { categories, type NotificationWrite } from "@/lib/notifications";
import type { RunResult } from "@/lib/ai-search";

// Embedding and ranking run in sequence. The checked-in local AI configuration
// allows 30 s + 90 s; leave another 30 s for eligibility, quota and network overhead.
const AI_SEARCH_TIMEOUT_MS = 150_000;

type Registration = { email: string; name: string; password: string; role: "student" | "owner" };

/** Bearer feature requests. Multipart upload and deletion are restricted to the CV endpoint. */
export type AuthenticatedRequestOptions =
  | { method?: "GET"; signal?: AbortSignal }
  | { method: "POST" | "PATCH"; body?: object; timeoutMs?: number; signal?: AbortSignal }
  | { method: "DELETE"; signal?: AbortSignal };

/** Auth forms show errors only for their own fields. Feature requests (``request``) keep
 * every field name, so a form such as the opportunity form can mark each invalid field. */
async function check(response: Response, allFields = false): Promise<void> {
  if (response.ok) return;
  const body = await response.json().catch(() => null);
  const { code, fields } = parseErrorBody(body);
  throw new ApiRequestError(
    response.status,
    code,
    allFields ? fields : fields.filter((name) => ["name", "email", "password", "role"].includes(name)),
  );
}

/** Instantiate once per browser UI. The access credential stays private to this instance. */
export function createBrowserSession({ localDevelopment = false, localDemo = false, onInvalidate = () => { } }:
  { localDevelopment?: boolean; localDemo?: boolean; onInvalidate?: () => void } = {}) {
  if (typeof window === "undefined") throw new Error("Browser session requires a browser.");
  const base = getApiBaseUrl();
  const origin = window.location.origin;
  // The demo is an explicit opt-in, not a production HTTPS exception for arbitrary hosts.
  // /backend is reserved for the same-origin loopback proxy; /api/health stays with Next.js.
  const valid = localDemo
    ? !localDevelopment && origin === "http://localhost" && base === origin + "/backend"
    : localDevelopment
      ? process.env.NODE_ENV !== "production" &&
        origin === "http://localhost:3000" && base === "http://localhost:8000"
      : window.location.protocol === "https:" && base === origin;
  if (!valid || !window.isSecureContext || !navigator.locks) {
    throw new Error("Browser authentication is not configured.");
  }
  const apiOrigin = new URL(base).origin;
  const apiPrefix = localDemo ? "/backend" : "";
  function resolveApiPath(path: string): URL {
    if (!path.startsWith("/") || path.startsWith("//") || path.includes("\\") ||
        path.includes("#") || /[\u0000-\u0020\u007f]/.test(path)) {
      throw new Error("Invalid API path.");
    }
    const url = new URL(base + path);
    if (url.origin !== apiOrigin || url.username || url.password || url.hash ||
        !url.pathname.startsWith(apiPrefix + "/") || /%(?:2f|5c)/i.test(url.pathname)) {
      throw new Error("Invalid API path.");
    }
    return url;
  }
  let access: string | undefined;
  const key = "synapseitu.browser-session.v1";
  const shared = window.localStorage;
  const tab = window.sessionStorage;
  let pinned = tab.getItem(key);
  let seen = shared.getItem(key);
  let disposed = false;
  let generation = 0;
  function invalidate() {
    generation++;
    access = undefined;
    onInvalidate();
  }
  function reconcile() {
    if (disposed) throw new Error("Browser session was disposed.");
    let current;
    try {
      current = shared.getItem(key);
    } catch (error) {
      invalidate();
      throw error;
    }
    if (current !== seen) {
      seen = current;
      invalidate();
    }
    return current;
  }
  function changed() {
    return new ApiRequestError(409, "browser_session_changed");
  }
  function publish(sid?: string) {
    invalidate();
    const marker = sid ? sid + ":" + crypto.randomUUID() : null;
    if (marker) shared.setItem(key, marker);
    else shared.removeItem(key);
    seen = marker;
  }
  function bound(explicitJoin = false) {
    const sid = reconcile()?.split(":")[0];
    if (!sid || (!explicitJoin && pinned !== sid)) throw changed();
    return sid;
  }
  function wake() { if (!disposed) reconcile(); }
  window.addEventListener("storage", wake);
  window.addEventListener("pageshow", wake);
  window.addEventListener("focus", wake);
  document.addEventListener("visibilitychange", wake);
  // Tabs share one rotating cookie. Serialize operations that replace or clear it.
  const locked = <T>(work: () => Promise<T>) =>
    navigator.locks.request("synapseitu-auth-session", work);

  async function action(path: string, body?: object, method = "POST", sid?: string): Promise<Response> {
    const headers: Record<string, string> = { "X-Synapse-Request": "browser" };
    if (sid) headers["X-Synapse-Session"] = sid;
    if (body) headers["Content-Type"] = "application/json";
    const response = await fetch(base + path, {
      signal: AbortSignal.timeout(15_000),
      method,
      headers,
      body: body ? JSON.stringify(body) : undefined,
      credentials: "include",
      redirect: "error",
      referrerPolicy: "no-referrer",
      cache: "no-store",
    });
    await check(response);
    return response;
  }

  async function issue(body?: { email: string; password: string }, explicitJoin = false) {
    // Bind the intention when the UI calls, then recheck after acquiring the lock.
    const expected = body ? undefined : bound(explicitJoin);
    return locked(() => issueLocked(body, expected, explicitJoin));
  }

  // Caller already holds the browser-session lock.
  async function issueLocked(body: { email: string; password: string } | undefined,
    expected: string | undefined, explicitJoin = false) {
    if (disposed || (!body && bound(explicitJoin) !== expected)) throw changed();
    // Rotation keeps the same account identity. Changing the shared marker here
    // would unnecessarily invalidate every other tab and its in-flight reads.
    if (body) publish();
    const marker = reconcile();
    const started = generation;
    function assertCurrent() {
      if (disposed || reconcile() !== marker || generation !== started) throw changed();
    }
    let response;
    try {
      response = await action(body ? "/auth/sessions" : "/auth/sessions/refresh", body, "POST", expected);
    } catch (error) {
      assertCurrent();
      if (!body && isTransientSessionError(error)) {
        // Rotation may have committed without a response. Discard the credential, not the identity.
        access = undefined;
      } else if (error instanceof ApiRequestError && [401, 409].includes(error.status)) {
        publish();
      } else {
        invalidate();
      }
      throw error;
    }
    const data = await response.json();
    assertCurrent();
    if (
      data?.token_type !== "Bearer" ||
      typeof data.access_token !== "string" ||
      data.access_token.length > 4096 ||
      !/^[\w-]+\.[\w-]+\.[\w-]+$/.test(data.access_token) ||
      typeof data.session_id !== "string" ||
      !/^[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}$/.test(data.session_id) ||
      (expected && data.session_id !== expected)
    ) {
      throw new Error("Invalid authentication response.");
    }
    if (body) publish(data.session_id);
    if (reconcile()?.split(":")[0] !== data.session_id) throw changed();
    tab.setItem(key, data.session_id);
    pinned = data.session_id;
    access = data.access_token;
  }

  // Release the Web Lock after dispatch so a long AI request cannot block logout.
  // Its response is still fenced against account changes and is never replayed.
  async function postJson<T>(path: string, body: object | undefined, timeoutMs: number,
    accept?: (result: T) => void, method: "POST" | "PATCH" | "DELETE" = "POST",
    allFields = false, signal?: AbortSignal): Promise<T> {
    signal?.throwIfAborted();
    const url = resolveApiPath(path);
    const multipart = body instanceof FormData;
    const payload = body === undefined || multipart ? body as FormData | undefined : JSON.stringify(body);
    const marker = reconcile();
    const expected = bound();
    const started = generation;
    function assertCurrent() {
      if (disposed || reconcile() !== marker || generation !== started) throw changed();
    }

    const { pending, credential } = await locked(async () => {
      assertCurrent();
      signal?.throwIfAborted();
      // Serialize credential rotation and dispatch. The POST cannot rotate the cookie.
      await issueLocked(undefined, expected);
      assertCurrent();
      signal?.throwIfAborted();
      const credential = access;
      if (!credential) throw new ApiRequestError(401, "not_authenticated");
      const pending = fetch(url.href, {
        method,
        headers: {
          Accept: "application/json",
          ...(payload !== undefined && !multipart && { "Content-Type": "application/json" }),
          Authorization: `Bearer ${credential}`,
          "X-Synapse-Request": "browser",
        },
        body: payload,
        credentials: "omit",
        redirect: "error",
        referrerPolicy: "no-referrer",
        cache: "no-store",
        signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(timeoutMs)]) : AbortSignal.timeout(timeoutMs),
      }).then((response) => ({ response }), (error: unknown) => ({ error }));
      // Return the pending request without awaiting it under the lock.
      return { pending, credential };
    });

    try {
      const received = await pending;
      assertCurrent();
      signal?.throwIfAborted();
      if ("error" in received) throw received.error;
      const { response } = received;
      await check(response, allFields);
      const result = response.status === 204 && !accept ? undefined as T : (await response.json()) as T;
      assertCurrent();
      signal?.throwIfAborted();
      accept?.(result);
      return result;
    } catch (error) {
      assertCurrent();
      if (error instanceof ApiRequestError &&
          (error.status === 401 || error.code === "account_suspended") &&
          access === credential) {
        // A late failure is not proof that the shared refresh session was revoked.
        invalidate();
      }
      throw error;
    }
  }

  async function mutate<T>(url: URL, method: "PATCH" | "PUT", body?: object): Promise<T> {
    const marker = reconcile();
    const expected = bound();
    return locked(async () => {
      if (reconcile() !== marker || bound() !== expected) throw changed();
      // Refresh before sending exactly one mutation under the same lock.
      await issueLocked(undefined, expected);
      if (reconcile() !== marker || bound() !== expected) throw changed();
      const response = await fetch(url.href, {
        method,
        headers: { Accept: "application/json", ...(body && { "Content-Type": "application/json" }),
          Authorization: `Bearer ${access}`, "X-Synapse-Request": "browser" },
        body: body ? JSON.stringify(body) : undefined,
        credentials: "omit", redirect: "error", cache: "no-store",
        referrerPolicy: "no-referrer", signal: AbortSignal.timeout(15_000),
      });
      if (response.status === 401) publish();
      if (response.status === 403) invalidate();
      await check(response);
      const result = await response.json() as T;
      if (reconcile() !== marker || !access) throw changed();
      return result;
    });
  }

  const client = {
    login(email: string, password: string) {
      return issue({ email, password });
    },
    refresh() {
      return issue();
    },
    // Explicit UI action to join the currently selected browser account in this tab.
    resume() {
      return issue(undefined, true);
    },
    async logout() {
      const expected = bound();
      return locked(async () => {
        if (bound() !== expected) throw changed();
        publish(expected);
        try {
          await action("/auth/sessions/current", undefined, "DELETE", expected);
        } catch (error) {
          if (error instanceof ApiRequestError && [401, 409].includes(error.status)) publish();
          throw error;
        }
        publish();
      });
    },
    async requestAccountDeletion(password: string): Promise<"confirmation_sent"> {
      const marker = reconcile();
      const expected = bound();
      return locked(async () => {
        const current = () => !disposed && reconcile() === marker && bound() === expected;
        if (!current()) throw changed();
        await issueLocked(undefined, expected);
        if (!current() || !access) throw changed();
        const response = await fetch(resolveApiPath("/auth/account-deletions/requests").href, {
          method: "POST",
          headers: { Accept: "application/json", "Content-Type": "application/json",
            Authorization: `Bearer ${access}`, "X-Synapse-Request": "browser" },
          body: JSON.stringify({ confirmed: true, password }),
          credentials: "include", redirect: "error", referrerPolicy: "no-referrer",
          cache: "no-store", signal: AbortSignal.timeout(15_000),
        });
        if (!current()) throw changed();
        await check(response, true);
        if (response.status !== 202) throw new Error("Invalid deletion response.");
        const data = await response.json() as { status?: string };
        if (!current()) throw changed();
        if (data.status !== "confirmation_sent") throw new Error("Invalid deletion response.");
        return "confirmation_sent" as const;
      });
    },
    async confirmAccountDeletion(
      password: string,
      token: string,
    ): Promise<"deleted" | "deletion_in_progress"> {
      const marker = reconcile();
      const expected = bound();
      return locked(async () => {
        const current = () => !disposed && reconcile() === marker && bound() === expected;
        if (!current()) throw changed();
        await issueLocked(undefined, expected);
        if (!current() || !access) throw changed();
        let response: Response;
        try {
          response = await fetch(resolveApiPath("/auth/account-deletions/confirm").href, {
            method: "POST",
            headers: { Accept: "application/json", "Content-Type": "application/json",
              Authorization: `Bearer ${access}`, "X-Synapse-Request": "browser" },
            body: JSON.stringify({ confirmed: true, password, token }),
            credentials: "include", redirect: "error", referrerPolicy: "no-referrer",
            cache: "no-store", signal: AbortSignal.timeout(15_000),
          });
        } catch (error) {
          // A timed-out POST may have committed. Retire only the still-selected account.
          if (current()) { publish(); tab.removeItem(key); pinned = null; }
          throw error;
        }
        if (!current()) throw changed();
        if (response.status >= 500) {
          // The server may have committed deletion before returning an error.
          publish(); tab.removeItem(key); pinned = null;
        }
        await check(response, true);
        if (response.status !== 201 && response.status !== 202) {
          publish(); tab.removeItem(key); pinned = null;
          throw new Error("Invalid deletion response.");
        }
        let data: { status?: string };
        try { data = await response.json() as { status?: string }; }
        catch (error) {
          if (current()) { publish(); tab.removeItem(key); pinned = null; }
          throw error;
        }
        if (!current()) throw changed();
        if (data.status !== (response.status === 201 ? "deleted" : "deletion_in_progress")) {
          publish(); tab.removeItem(key); pinned = null;
          throw new Error("Invalid deletion response.");
        }
        publish();
        tab.removeItem(key);
        pinned = null;
        return data.status;
      });
    },
    async register(data: Registration) {
      await action("/auth/registrations", data);
    },
    async requestReset(email: string) {
      await action("/auth/password-resets", { email });
    },
    completeReset(token: string, password: string) {
      return locked(async () => {
        // Invalidate views even if the server commits and this page misses the response.
        publish(reconcile()?.split(":")[0]);
        await action("/auth/password-resets/complete", { token, password });
        publish();
      });
    },
    async runAiSearch(
      key: string,
      accept: (result: RunResult) => void,
      language: "tr" | "en" = "en",
    ): Promise<void> {
      // The reasons of the ranking come in the language of the page.
      await postJson<RunResult>("/ai-search/runs", { key, language }, AI_SEARCH_TIMEOUT_MS, accept);
    },
    async downloadCvAdaptation(adaptationId: string): Promise<{
      blob: Blob;
      filename: string;
    }> {
      if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(adaptationId)) {
        throw new Error("Invalid adaptation ID.");
      }

      const url = resolveApiPath(`/cv-adaptations/${adaptationId}/export`);
      const marker = reconcile();

      if (!access) throw new ApiRequestError(401, "not_authenticated");

      const expected = bound();

      return locked(async () => {
        if (reconcile() !== marker || bound() !== expected) throw changed();
        if (!access) throw new ApiRequestError(401, "not_authenticated");

        const read = () => fetch(url.href, {
          signal: AbortSignal.timeout(15_000),
          headers: {
            Accept: "application/pdf, text/html",
            Authorization: `Bearer ${access}`,
          },
          credentials: "omit",
          redirect: "error",
          referrerPolicy: "no-referrer",
          cache: "no-store",
        });

        let response = await read();

        if (response.status === 401) {
          if (reconcile() !== marker || bound() !== expected) throw changed();
          await issueLocked(undefined, expected);
          response = await read();
        }

        if (response.status === 401) publish();
        if (response.status === 403) invalidate();

        await check(response, true);

        const contentType = response.headers.get("content-type")
          ?.split(";")[0].trim().toLowerCase();

        if (contentType !== "application/pdf" && contentType !== "text/html") {
          throw new ApiRequestError(503, "cv_export_unavailable");
        }

        const length = Number(response.headers.get("content-length"));

        if (length > 10_000_000) {
          throw new ApiRequestError(503, "cv_export_unavailable");
        }

        const blob = await response.blob();

        if (reconcile() !== marker || !access) throw changed();

        if (blob.size === 0 || blob.size > 10_000_000) {
          throw new ApiRequestError(503, "cv_export_unavailable");
        }

        return {
          blob,
          filename: contentType === "application/pdf"
            ? "original-cv.pdf"
            : "adapted-cv.html",
        };
      });
    },
    async get<T>(path: string, signal?: AbortSignal): Promise<T> {
      const url = resolveApiPath(path);
      const marker = reconcile();
      if (!access) throw new ApiRequestError(401, "not_authenticated");
      const expected = bound();
      return locked(async () => {
        if (reconcile() !== marker || bound() !== expected) throw changed();
        if (!access) throw new ApiRequestError(401, "not_authenticated");
        const read = () => fetch(url.href, {
          signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(15_000)]) : AbortSignal.timeout(15_000),
          headers: { Accept: "application/json", Authorization: `Bearer ${access}` },
          credentials: "omit",
          redirect: "error",
          referrerPolicy: "no-referrer",
          cache: "no-store",
        });
        let response = await read();
        if (response.status === 401) {
          // Another tab may have replaced access_jti. Rotate once under the same
          // lock and retry only this GET. No mutation is automatically retried.
          if (reconcile() !== marker || bound() !== expected) throw changed();
          await issueLocked(undefined, expected);
          response = await read();
        }
        if (response.status === 401) publish();
        if (response.status === 403) invalidate();
        await check(response);
        const result = (await response.json()) as T;
        if (reconcile() !== marker || !access) throw changed();
        return result;
      });
    },
    async patch<T>(path: string, body: object): Promise<T> {
      const url = resolveApiPath(path);
      if (!path.startsWith("/admin/") || !url.pathname.startsWith(apiPrefix + "/admin/") ||
          url.search) {
        throw new Error("Invalid administration path.");
      }
      return mutate<T>(url, "PATCH", body);
    },
    updateNotification<T>(change: NotificationWrite): Promise<T> {
      if (change.kind === "read" && /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(change.id)) {
        return mutate<T>(resolveApiPath(`/notifications/${change.id}/read`), "PUT");
      }
      if (change.kind === "preference" && categories.includes(change.category) && typeof change.enabled === "boolean") {
        return mutate<T>(resolveApiPath(`/notifications/preferences/${change.category}`), "PUT", { enabled: change.enabled });
      }
      if (change.kind === "email" && categories.includes(change.category) && typeof change.enabled === "boolean") {
        return mutate<T>(resolveApiPath(`/notifications/preferences/${change.category}/email`), "PUT", { enabled: change.enabled });
      }
      return Promise.reject(new Error("Invalid notification update."));
    },
    dispose() {
      disposed = true;
      window.removeEventListener("storage", wake);
      window.removeEventListener("pageshow", wake);
      window.removeEventListener("focus", wake);
      document.removeEventListener("visibilitychange", wake);
      invalidate();
    },
  };
  return {
    ...client,
    async request<T>(path: string, options: AuthenticatedRequestOptions = {}): Promise<T> {
      if (!options.method || options.method === "GET") return client.get<T>(path, options.signal);
      if (options.method !== "POST" && options.method !== "PATCH" && options.method !== "DELETE") {
        throw new Error("Unsupported authenticated request method.");
      }
      const route = resolveApiPath(path).pathname.slice(apiPrefix.length);
      // Never route cookie-changing or public credential endpoints through this bearer helper.
      if (route.startsWith("/auth/") && route !== "/auth/verification/resend") {
        throw new Error("Use the dedicated authentication method.");
      }
      if (options.method === "DELETE") {
        if (route !== "/profiles/me/cv") throw new Error("Unsupported authenticated deletion.");
        return postJson<T>(path, undefined, 15_000, undefined, "DELETE", true, options.signal);
      }
      if (options.body instanceof FormData && (options.method !== "POST" || route !== "/profiles/me/cv")) {
        throw new Error("Unsupported multipart request.");
      }
      const timeout = options.timeoutMs ?? 15_000;
      if (!Number.isInteger(timeout) || timeout < 1 || timeout > AI_SEARCH_TIMEOUT_MS) {
        throw new Error("Invalid authenticated request timeout.");
      }
      return postJson<T>(path, options.body, timeout, undefined, options.method, true, options.signal);
    },
  };
}
