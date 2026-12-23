// @vitest-environment-options {"url":"https://synapse.example"}

import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AuthProvider, useAuth } from "@/components/auth-provider";
import { ConnectedDiscoverySection } from "@/components/discovery/connected-discovery";
import { LanguageProvider } from "@/i18n/language-provider";

const key = "synapseitu.browser-session.v1";
const sid = "a0000000-0000-4000-8000-000000000001";
const origin = "https://synapse.example";
const token = "synthetic.header.signature";
const candidateId = "00000000-0000-4000-8000-000000000001";
const found = {
  outcome: "ok", mode: "full_text", coverage_degraded: false,
  items: [{ opportunity_id: candidateId, title: "Python research",
    institution: "ITU", status: "closed", deadline: null, link: `/opportunities/${candidateId}` }],
};

const reset = { outcome: "switch_off", mode: null, coverage_degraded: false, items: [] };
let identity: { id: string; role: string; verified: boolean; suspended: boolean };
let featureFetch: ReturnType<typeof vi.fn>;

function Identity() {
  const { ready, user } = useAuth();
  return ready ? <span>{user?.id ?? "signed out"}</span> : null;
}
function application() {
  return render(<LanguageProvider initialLanguage="en"><AuthProvider>
    <main><Identity /><ConnectedDiscoverySection /></main>
  </AuthProvider></LanguageProvider>);
}

beforeEach(() => {
  identity = { id: "student-a", role: "student", verified: true, suspended: false };
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", origin);
  vi.stubEnv("NEXT_PUBLIC_AUTH_LOCAL_DEVELOPMENT", "false");
  vi.stubEnv("NEXT_PUBLIC_AUTH_LOCAL_DEMO", "false");
  vi.stubEnv("NEXT_PUBLIC_DISCOVERY_ENABLED", "true");
  Object.defineProperty(window, "isSecureContext", { configurable: true, value: true });
  let last: Promise<unknown> = Promise.resolve();
  Object.defineProperty(navigator, "locks", {
    configurable: true, value: {
      request: (_name: string, work: () => Promise<unknown>) => {
        const result = last.then(work);
        last = result.catch(() => {});
        return result;
      },
    },
  });
  sessionStorage.setItem(key, sid);
  localStorage.setItem(key, sid + ":marker");
  featureFetch = vi.fn(async (url: string) =>
    Response.json(url.endsWith("/availability") ? { enabled: true } : found));
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const path = new URL(url).pathname;
    if (path === "/auth/sessions/refresh") return Response.json({
      token_type: "Bearer", access_token: token, session_id: sid,
    });
    if (path === "/auth/sessions/me") return Response.json(identity);
    return featureFetch(url, init);
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  sessionStorage.clear();
  localStorage.clear();
});

it("does not make a Discovery request without the deployment opt-in", async () => {
  vi.stubEnv("NEXT_PUBLIC_DISCOVERY_ENABLED", "false");
  application();
  await screen.findByText("student-a");
  expect(featureFetch).not.toHaveBeenCalled();
  expect(screen.queryByRole("region", { name: "Also interesting" })).toBeNull();
});

it.each([
  { role: "owner", verified: true, suspended: false },
  { role: "student", verified: false, suspended: false },
  { role: "student", verified: true, suspended: true },
])("does not probe for an unauthorized identity: %j", async (changes) => {
  identity = { ...identity, ...changes };
  application();
  await screen.findByText("student-a");
  expect(featureFetch).not.toHaveBeenCalled();
  expect(screen.queryByRole("region", { name: "Also interesting" })).toBeNull();
});

it.each([
  [200, { enabled: false }],
  [200, { enabled: "true" }],
  [503, { error: { code: "not_configured" } }],
])("hides the feature on unavailable or invalid capability (%s)", async (status, body) => {
  featureFetch.mockResolvedValue(Response.json(body, { status }));
  application();
  await waitFor(() => expect(featureFetch).toHaveBeenCalledTimes(1));
  await act(async () => {});
  expect(screen.queryByRole("region", { name: "Also interesting" })).toBeNull();
});

it("uses only the authenticated main API and exact request bodies", async () => {
  application();
  const search = await screen.findByRole("button", { name: "Search with CV summary" });
  expect(featureFetch).toHaveBeenCalledTimes(1);
  fireEvent.click(search);
  await screen.findByText("Python research");
  expect(featureFetch).toHaveBeenCalledTimes(2);
  const [url, init] = featureFetch.mock.calls[1];
  expect(url).toBe(origin + "/discovery/search");
  expect(init.method).toBe("POST");
  expect(init.credentials).toBe("omit");
  expect(init.redirect).toBe("error");
  expect(init.cache).toBe("no-store");
  expect(new Headers(init.headers).get("Authorization")).toBe(`Bearer ${token}`);
  expect(JSON.parse(init.body)).toEqual({ limit: 10 });
  fireEvent.click(screen.getByRole("button", { name: "Discover by interests" }));
  await waitFor(() => expect(featureFetch).toHaveBeenCalledTimes(3));
  expect(featureFetch.mock.calls[2][0]).toBe(origin + "/discovery/interests");
  expect(featureFetch.mock.calls[2][1].body).toBeUndefined();
});

it.each([
  [200, reset],
  [403, { error: { code: "forbidden" } }],
  [409, { error: { code: "browser_session_changed" } }],
])("withdraws the capability without replay on %s", async (status, body) => {
  application();
  const search = await screen.findByRole("button", { name: "Search with CV summary" });
  featureFetch.mockResolvedValueOnce(Response.json(body, { status }));
  fireEvent.click(search);
  await waitFor(() => expect(screen.queryByRole("region", { name: "Also interesting" })).toBeNull());
  expect(featureFetch).toHaveBeenCalledTimes(2);
});

it("discards a delayed response after the browser selects another account", async () => {
  application();
  const search = await screen.findByRole("button", { name: "Search with CV summary" });
  let finish!: (value: Response) => void;
  featureFetch.mockImplementationOnce(() => new Promise<Response>(resolve => { finish = resolve; }));
  fireEvent.click(search);
  await waitFor(() => expect(finish).toBeTypeOf("function"));
  const signal = featureFetch.mock.calls[1][1].signal as AbortSignal;
  act(() => {
    localStorage.setItem(key, "b0000000-0000-4000-8000-000000000002:marker");
    window.dispatchEvent(new Event("storage"));
  });
  await waitFor(() => expect(screen.queryByRole("region", { name: "Also interesting" })).toBeNull());
  expect(signal.aborted).toBe(true);
  await act(async () => finish(Response.json(found)));
  expect(screen.queryByText("Python research")).toBeNull();
});

// The availability check races the automatic Most Fitting run of the page: the run refreshes
// the access token after the main API accepted the availability token and before Discovery
// checks it again, so Discovery answers 401 for a session that is still valid.
function racedApplication() {
  let issued = 0;
  let pageRequest: ReturnType<typeof useAuth>["request"] | undefined;
  function PageRun() {
    pageRequest = useAuth().request;
    return null;
  }
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const path = new URL(url).pathname;
    if (path === "/auth/sessions/refresh") return Response.json({
      token_type: "Bearer", access_token: `synthetic${++issued}.header.signature`, session_id: sid,
    });
    if (path === "/auth/sessions/me") return Response.json(identity);
    return featureFetch(url, init);
  });
  render(<LanguageProvider initialLanguage="en"><AuthProvider>
    <main><Identity /><PageRun /><ConnectedDiscoverySection /></main>
  </AuthProvider></LanguageProvider>);
  return async () => {
    // The other request of the page rotates the access token.
    await pageRequest!("/ai-search/runs", { method: "POST", timeoutMs: 5_000 });
  };
}

const denied = () => Response.json({ error: { code: "not_authenticated" } }, { status: 401 });
const availabilityCalls = () =>
  featureFetch.mock.calls.filter(([url]) => String(url).endsWith("/discovery/availability"));

it("asks for availability once more when a token rotation makes Discovery answer 401", async () => {
  let pageRun: () => Promise<void> = async () => {};
  let first = true;
  featureFetch = vi.fn(async (url: string) => {
    if (url.endsWith("/availability") && first) {
      first = false;
      await pageRun();
      return denied();
    }
    return Response.json(url.endsWith("/availability") ? { enabled: true } : reset);
  });
  pageRun = racedApplication();

  expect(await screen.findByRole("region", { name: "Also interesting" })).toBeTruthy();
  expect(availabilityCalls()).toHaveLength(2);
});

it("stays hidden after a second 401 and asks no third time", async () => {
  let pageRun: () => Promise<void> = async () => {};
  let first = true;
  featureFetch = vi.fn(async (url: string) => {
    if (url.endsWith("/availability")) {
      if (first) {
        first = false;
        await pageRun();
      }
      return denied();
    }
    return Response.json(reset);
  });
  pageRun = racedApplication();

  await waitFor(() => expect(availabilityCalls()).toHaveLength(2));
  await act(async () => {});
  expect(screen.queryByRole("region", { name: "Also interesting" })).toBeNull();
  expect(availabilityCalls()).toHaveLength(2);
});

it.each([403, 503])("does not ask for availability again after %s", async (status) => {
  featureFetch.mockResolvedValue(Response.json({ error: { code: "denied" } }, { status }));
  application();
  await waitFor(() => expect(availabilityCalls()).toHaveLength(1));
  await act(async () => {});
  await act(async () => {});
  expect(availabilityCalls()).toHaveLength(1);
  expect(screen.queryByRole("region", { name: "Also interesting" })).toBeNull();
});
