import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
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

it("apiFetch returns a backend-shaped success list unchanged", async () => {
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.test");
  const page = { items: [{ id: "n1", kind: "answers", target: { kind: "question", id: "q1" }, created_at: "2026-01-01T00:00:00Z", read_at: null }] };
  vi.stubGlobal("fetch", vi.fn(async () => Response.json(page)));
  await expect(apiFetch("/notifications")).resolves.toEqual(page);
});

// The runtime does not serve these routes yet (teammate or policy owned). No page may call them.
it("calls no route that the backend runtime leaves unmounted", () => {
  const unavailable = [
    "/auth/account-deletions", "/admin/verification-requests", "/admin/university-import", "/admin/ai-usage",
  ];
  const files: string[] = [];
  const walk = (dir: string) => {
    for (const name of readdirSync(dir)) {
      const path = join(dir, name);
      if (statSync(path).isDirectory()) walk(path);
      else if (/\.tsx?$/.test(name)) files.push(path);
    }
  };
  walk(join(process.cwd(), "src"));
  const hits = files.flatMap((file) =>
    unavailable.filter((route) => readFileSync(file, "utf8").includes(route)).map((route) => `${file}: ${route}`));
  expect(hits).toEqual([]);
});
