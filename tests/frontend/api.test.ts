import { afterEach, expect, it, vi } from "vitest";
import { ApiRequestError, apiFetch, buildApiUrl, getApiBaseUrl } from "@/lib/api";

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

it("builds API URLs from the default and the configured base URL", () => {
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "");
  expect(getApiBaseUrl()).toBe("http://localhost:8000");
  expect(buildApiUrl("/health")).toBe("http://localhost:8000/health");

  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "https://api.example.test/");
  expect(buildApiUrl("/v1/search")).toBe("https://api.example.test/v1/search");
  expect(buildApiUrl("v1/search")).toBe("https://api.example.test/v1/search");
});

// Every page uses apiFetch, so its error contract is shared code (ADR-0004, NFR-19).
it("apiFetch gives the status and the error code of a failed request", async () => {
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.test");
  const errorBody = { error: { code: "profile_not_found", message: "Complete your profile." } };
  const responses = [
    new Response(JSON.stringify(errorBody), { status: 404 }),
    new Response("<html>Bad gateway</html>", { status: 502 }),
    new Response(JSON.stringify({ items: [] }), { status: 200 }),
  ];
  vi.stubGlobal("fetch", vi.fn(async () => responses.shift()));

  const known = await apiFetch("/eligibility/opportunities").catch((error) => error);
  expect(known).toBeInstanceOf(ApiRequestError);
  expect([known.status, known.code]).toEqual([404, "profile_not_found"]);

  // A body that is not the unified error format still gives the status.
  const unknown = await apiFetch("/eligibility/opportunities").catch((error) => error);
  expect([unknown.status, unknown.code]).toEqual([502, "http_error"]);

  await expect(apiFetch("/eligibility/opportunities")).resolves.toEqual({ items: [] });
});
