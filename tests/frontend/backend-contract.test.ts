import { afterEach, expect, it, vi } from "vitest";
import { ApiRequestError, apiFetch } from "@/lib/api";
import { createBrowserSession } from "@/lib/browser-session";

// Bodies are shaped like the backend's ErrorDetail and FieldError models (app/errors.py).
const envelope = (code: string, fields?: { field: string; code: string; message: string }[]) => ({
  error: { code, message: "Synthetic message.", ...(fields ? { fields } : {}) },
});
const invalid = envelope("validation_failed", [
  { field: "email", code: "value_error", message: "Enter a valid email." },
  { field: "password", code: "too_short", message: "Too short." },
]);

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

it.each([
  [401, "not_authenticated"],
  [403, "forbidden"],
  [409, "browser_session_changed"],
  [422, "validation_failed"],
])("apiFetch keeps status %i and code %s from the backend envelope", async (status, code) => {
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.test");
  vi.stubGlobal("fetch", vi.fn(async () => Response.json(envelope(code), { status })));
  const error = await apiFetch("/notifications").catch((reason) => reason);
  expect(error).toBeInstanceOf(ApiRequestError);
  expect([error.status, error.code, error.fields]).toEqual([status, code, []]);
});

it("apiFetch and the browser session report the same validation field names", async () => {
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "https://synapse.example");
  vi.stubGlobal("fetch", vi.fn(async () => Response.json(invalid, { status: 422 })));
  const viaFetch = await apiFetch("/auth/registrations").catch((reason) => reason);
  expect([viaFetch.code, viaFetch.fields]).toEqual(["validation_failed", ["email", "password"]]);

  vi.stubGlobal("window", Object.assign(new EventTarget(), {
    location: new URL("https://synapse.example"), isSecureContext: true,
    localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    sessionStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
  }));
  vi.stubGlobal("navigator", { locks: { request: (_n: string, work: () => Promise<unknown>) => work() } });
  const viaSession = await createBrowserSession()
    .register({ email: "a@example.edu", name: "A", password: "x", role: "student" })
    .catch((reason) => reason);
  expect([viaSession.status, viaSession.code, viaSession.fields]).toEqual([
    422, "validation_failed", ["email", "password"],
  ]);
});

it("apiFetch ignores malformed field entries and non-JSON bodies", async () => {
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.test");
  const responses = [
    Response.json({ error: { code: "validation_failed", fields: [null, { field: 3 }, { field: "name" }] } }, { status: 422 }),
    new Response("<html>Bad gateway</html>", { status: 502 }),
  ];
  vi.stubGlobal("fetch", vi.fn(async () => responses.shift()));
  expect((await apiFetch("/x").catch((reason) => reason)).fields).toEqual(["name"]);
  expect(await apiFetch("/x").catch((reason) => reason)).toMatchObject({ status: 502, code: "http_error", fields: [] });
});
