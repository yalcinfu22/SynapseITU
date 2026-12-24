import { afterEach, expect, it, vi } from "vitest";
import { createBrowserSession } from "@/lib/browser-session";

const origin = "https://synapse.example";
const token = "synthetic.header.signature";
const sid = "a0000000-0000-4000-8000-000000000001";
const other = "b0000000-0000-4000-8000-000000000002";
const pair = (id = sid) => Response.json({ access_token: token, token_type: "Bearer", session_id: id });

function storage() {
  const values = new Map<string, string>();
  return {
    getItem: (k: string) => values.get(k) ?? null, setItem: (k: string, v: string) => values.set(k, v),
    removeItem: (k: string) => values.delete(k), values
  };
}

function browser(ui = origin, api = origin) {
  const shared = storage();
  const makeTab = () => Object.assign(new EventTarget(), {
    location: new URL(ui), isSecureContext: true,
    localStorage: shared, sessionStorage: storage()
  });
  vi.stubGlobal("window", makeTab());
  let last: Promise<unknown> = Promise.resolve();
  const request = vi.fn((_name: string, work: () => Promise<unknown>) => {
    const result = last.then(work);
    last = result.catch(() => { });
    return result;
  });
  vi.stubGlobal("navigator", { locks: { request } });
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", api);
  const fetcher = vi.fn<typeof fetch>();
  vi.stubGlobal("fetch", fetcher);
  return { fetcher, request, shared, makeTab };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

it("requests deletion confirmation without retiring the session", async () => {
  const { fetcher, shared } = browser();
  const onInvalidate = vi.fn();
  const session = createBrowserSession({ onInvalidate });
  fetcher.mockResolvedValueOnce(pair()).mockResolvedValueOnce(pair())
    .mockResolvedValueOnce(Response.json({ status: "confirmation_sent" }, { status: 202 }));
  await session.login("student@example.edu", "synthetic password");
  const beforeRequest = onInvalidate.mock.calls.length;
  await expect(session.requestAccountDeletion("private password")).resolves.toBe("confirmation_sent");
  expect(onInvalidate).toHaveBeenCalledTimes(beforeRequest);
  expect(shared.getItem("synapseitu.browser-session.v1")).not.toBeNull();
  const [url, init] = fetcher.mock.calls[2];
  expect(url).toBe(origin + "/auth/account-deletions/requests");
  expect(init).toMatchObject({ method: "POST", body: JSON.stringify({ confirmed: true, password: "private password" }),
    credentials: "include", redirect: "error", cache: "no-store", referrerPolicy: "no-referrer" });
  expect(init?.headers).toMatchObject({ Authorization: "Bearer " + token, "X-Synapse-Request": "browser" });
  session.dispose();
});

it("sends account deletion confirmation once with a fenced bearer request and retires the session on 201 or 202", async () => {
  const deletionToken = "D".repeat(43);
  for (const [code, status] of [[201, "deleted"], [202, "deletion_in_progress"]] as const) {
    const { fetcher, shared } = browser();
    const onInvalidate = vi.fn();
    const session = createBrowserSession({ onInvalidate });
    fetcher.mockResolvedValueOnce(pair()).mockResolvedValueOnce(pair())
      .mockResolvedValueOnce(Response.json({ status }, { status: code }));
    await session.login("student@example.edu", "synthetic password");
    const beforeDeletion = onInvalidate.mock.calls.length;
    await expect(session.confirmAccountDeletion("private password", deletionToken)).resolves.toBe(status);
    expect(onInvalidate).toHaveBeenCalledTimes(beforeDeletion + 1);
    expect(fetcher).toHaveBeenCalledTimes(3);
    const [url, init] = fetcher.mock.calls[2];
    expect(url).toBe(origin + "/auth/account-deletions/confirm");
    expect(init).toMatchObject({
      method: "POST",
      body: JSON.stringify({ confirmed: true, password: "private password", token: deletionToken }),
      credentials: "include", redirect: "error", cache: "no-store", referrerPolicy: "no-referrer",
    });
    expect(init?.headers).toMatchObject({ Authorization: "Bearer " + token, "X-Synapse-Request": "browser" });
    expect(shared.getItem("synapseitu.browser-session.v1")).toBeNull();
    await expect(session.confirmAccountDeletion("private password", deletionToken))
      .rejects.toMatchObject({ code: "browser_session_changed" });
    expect(fetcher).toHaveBeenCalledTimes(3);
    session.dispose();
  }
});

it("keeps definite confirmation failures, but retires an uncertain deletion without replay", async () => {
  const deletionToken = "E".repeat(43);
  const { fetcher, shared } = browser();
  const onInvalidate = vi.fn();
  const session = createBrowserSession({ onInvalidate });
  fetcher.mockResolvedValueOnce(pair()).mockResolvedValueOnce(pair()).mockResolvedValueOnce(
    Response.json({ error: { code: "invalid_deletion_token" } }, { status: 422 }));
  await session.login("student@example.edu", "synthetic password");
  const beforeDeletion = onInvalidate.mock.calls.length;
  await expect(session.confirmAccountDeletion("private password", deletionToken))
    .rejects.toMatchObject({ code: "invalid_deletion_token" });
  expect(shared.getItem("synapseitu.browser-session.v1")).not.toBeNull();
  expect(onInvalidate).toHaveBeenCalledTimes(beforeDeletion);
  fetcher.mockResolvedValueOnce(pair()).mockRejectedValueOnce(new TypeError("network lost"));
  await expect(session.confirmAccountDeletion("private password", deletionToken))
    .rejects.toThrow("network lost");
  expect(shared.getItem("synapseitu.browser-session.v1")).toBeNull();
  expect(onInvalidate).toHaveBeenCalledTimes(beforeDeletion + 1);
  expect(fetcher).toHaveBeenCalledTimes(5);
  session.dispose();
});

it.each([
  [500, "deletion_unavailable", true],
  [422, "invalid_deletion_password", false],
  [422, "invalid_deletion_token", false],
  [409, "deletion_blocked", false],
] as const)("handles deletion confirmation HTTP %s (%s) without replay", async (status, code, retires) => {
  const deletionToken = "F".repeat(43);
  const { fetcher, shared } = browser();
  const onInvalidate = vi.fn();
  const session = createBrowserSession({ onInvalidate });
  fetcher.mockResolvedValueOnce(pair()).mockResolvedValueOnce(pair()).mockResolvedValueOnce(
    Response.json({ error: { code } }, { status }));
  await session.login("student@example.edu", "synthetic password");
  const beforeDeletion = onInvalidate.mock.calls.length;
  await expect(session.confirmAccountDeletion("private password", deletionToken))
    .rejects.toMatchObject({ status, code });
  expect(shared.getItem("synapseitu.browser-session.v1") === null).toBe(retires);
  expect(onInvalidate).toHaveBeenCalledTimes(beforeDeletion + Number(retires));
  expect(fetcher.mock.calls.filter(([url]) => url === origin + "/auth/account-deletions/confirm")).toHaveLength(1);
  session.dispose();
});

it("keeps bearer access per instance and sends it only to the configured API", async () => {
  const { fetcher, request } = browser();
  const session = createBrowserSession();
  fetcher.mockResolvedValueOnce(pair());
  expect(await session.login("student@example.edu", "synthetic password")).toBeUndefined();
  expect(request).toHaveBeenCalledWith("synapseitu-auth-session", expect.any(Function));
  expect(fetcher.mock.calls[0]).toEqual([origin + "/auth/sessions", expect.objectContaining({
    method: "POST", credentials: "include", redirect: "error", cache: "no-store",
    referrerPolicy: "no-referrer", headers: { "X-Synapse-Request": "browser", "Content-Type": "application/json" },
  })]);
  await expect(createBrowserSession().get("/private")).rejects.toMatchObject({ status: 401 });
  for (const url of ["//other.example/private", "https://other.example/private", "/\\other.example"]) {
    await expect(session.get(url)).rejects.toThrow("Invalid API path");
  }
  expect(fetcher).toHaveBeenCalledTimes(1);
  fetcher.mockResolvedValueOnce(Response.json({ items: [] }));
  await expect(session.get("/private")).resolves.toEqual({ items: [] });
  expect(fetcher.mock.calls[1]).toEqual([origin + "/private", expect.objectContaining({
    credentials: "omit", redirect: "error", headers: { Accept: "application/json", Authorization: "Bearer " + token },
  })]);
  fetcher.mockResolvedValueOnce(new Response(null, { status: 401 })).mockResolvedValueOnce(new Response(null, { status: 401 }));
  await expect(session.get("/private")).rejects.toMatchObject({ status: 401 });
  await expect(session.get("/private")).rejects.toMatchObject({ status: 401 });
  expect(fetcher).toHaveBeenCalledTimes(4);
});

it("uses bodies and the CSRF marker for every credential change, including empty responses", async () => {
  const { fetcher } = browser();
  const session = createBrowserSession();
  fetcher.mockImplementation(async () => new Response(null, { status: 204 }));
  await session.register({ email: "synthetic@example.edu", name: "Test", role: "student", password: "test password" });
  await session.requestReset("synthetic@example.edu");
  await session.completeReset("private-test-reset", "test password");
  fetcher.mockResolvedValueOnce(pair());
  await session.login("test@example.edu", "test password");
  fetcher.mockResolvedValueOnce(pair());
  await session.refresh();
  await session.logout();
  await expect(session.get("/private")).rejects.toMatchObject({ status: 401 });
  expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
    "/auth/registrations", "/auth/password-resets", "/auth/password-resets/complete",
    "/auth/sessions", "/auth/sessions/refresh", "/auth/sessions/current",
  ].map(path => origin + path));
  for (const [, init] of fetcher.mock.calls) {
    expect(init?.headers).toMatchObject({ "X-Synapse-Request": "browser" });
    expect(init?.credentials).toBe("include");
    expect(init?.redirect).toBe("error");
  }
});

it("fails closed on invalid configuration or a missing browser capability", () => {
  browser(origin, "https://other.example");
  expect(() => createBrowserSession()).toThrow();
  browser("http://localhost:3000", "http://localhost:8000");
  expect(() => createBrowserSession()).toThrow();
  expect(() => createBrowserSession({ localDevelopment: true })).not.toThrow();
  vi.stubEnv("NODE_ENV", "production");
  expect(() => createBrowserSession({ localDevelopment: true })).toThrow();
  browser();
  vi.stubGlobal("navigator", {});
  expect(() => createBrowserSession()).toThrow();
});

it("clears in-memory access when refresh or logout fails", async () => {
  const { fetcher } = browser();
  const session = createBrowserSession();
  for (const change of [() => session.refresh(), () => session.logout()]) {
    fetcher.mockResolvedValueOnce(pair());
    await session.login("test@example.edu", "test password");
    fetcher.mockResolvedValueOnce(new Response(null, { status: 503 }));
    await expect(change()).rejects.toMatchObject({ status: 503 });
    await expect(session.get("/private")).rejects.toMatchObject({ status: 401 });
  }
});

it("serializes same-family rotation and refuses a queued refresh after an explicit switch", async () => {
  const { fetcher, makeTab, shared } = browser();
  const a = createBrowserSession();
  fetcher.mockResolvedValueOnce(pair());
  await a.login("a@example.test", "password for A");
  vi.stubGlobal("window", makeTab());
  const b = createBrowserSession();
  await expect(b.refresh()).rejects.toMatchObject({ status: 409 });
  fetcher.mockResolvedValueOnce(pair());
  await b.resume();
  fetcher.mockResolvedValueOnce(pair()).mockResolvedValueOnce(pair());
  await Promise.all([a.refresh(), b.refresh()]);
  for (const [, init] of fetcher.mock.calls.slice(-2)) {
    expect(init?.headers).toMatchObject({ "X-Synapse-Session": sid });
  }
  fetcher.mockResolvedValueOnce(Response.json({ id: "a" }));
  await expect(a.get("/private")).resolves.toEqual({ id: "a" });
  fetcher.mockResolvedValueOnce(pair(other));
  const switching = b.login("b@example.test", "password for B");
  const stale = a.refresh();
  await switching;
  await expect(stale).rejects.toMatchObject({ status: 409 });
  const count = fetcher.mock.calls.length;
  await expect(a.logout()).rejects.toMatchObject({ status: 409 });
  expect(fetcher).toHaveBeenCalledTimes(count);
  expect([...shared.values.values()]).toEqual([expect.stringMatching(new RegExp("^" + other + ":[a-f0-9-]{36}$"))]);
  a.dispose(); b.dispose();
});

it("drops a delayed private response after a missed account-change event", async () => {
  const { fetcher, makeTab } = browser();
  const clearUI = vi.fn();
  const a = createBrowserSession({ onInvalidate: clearUI });
  fetcher.mockResolvedValueOnce(pair());
  await a.login("a@example.test", "first password");
  let finish!: (response: Response) => void;
  fetcher.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  const oldRead = a.get("/private");
  await vi.waitFor(() => expect(finish).toBeTypeOf("function"));
  // An uncoordinated/missed external identity change must still fence the response.
  window.localStorage.setItem("synapseitu.browser-session.v1", other + ":external-change");
  clearUI.mockClear();
  finish(Response.json({ owner: "A" }));
  await expect(oldRead).rejects.toMatchObject({ status: 409 });
  expect(clearUI).toHaveBeenCalledOnce();
  await expect(a.refresh()).rejects.toMatchObject({ status: 409 });
  fetcher.mockResolvedValueOnce(pair(other));
  await a.resume();
  fetcher.mockResolvedValueOnce(Response.json({ owner: "B" }));
  await expect(a.get("/private")).resolves.toEqual({ owner: "B" });
  a.dispose();
});

it.each(["logout", "recovery"])("clears another tab's authenticated UI after %s", async (change) => {
  const { fetcher, makeTab } = browser();
  const a = createBrowserSession();
  fetcher.mockResolvedValueOnce(pair());
  await a.login("a@example.test", "first password");
  const secondWindow = makeTab();
  vi.stubGlobal("window", secondWindow);
  const clearUI = vi.fn();
  const b = createBrowserSession({ onInvalidate: clearUI });
  fetcher.mockResolvedValueOnce(pair());
  await b.resume();
  clearUI.mockClear();
  fetcher.mockResolvedValueOnce(new Response(null, { status: 204 }));
  if (change === "logout") await a.logout();
  else await a.completeReset("synthetic reset credential", "replacement password");
  secondWindow.dispatchEvent(new Event("pageshow"));
  expect(clearUI).toHaveBeenCalledOnce();
  secondWindow.dispatchEvent(new Event("storage"));
  expect(clearUI).toHaveBeenCalledOnce();
  await expect(b.get("/private")).rejects.toMatchObject({ status: 401 });
  await expect(b.refresh()).rejects.toMatchObject({ status: 409 });
  a.dispose(); b.dispose();
});


it("rotation does not change the shared identity or invalidate another joined tab", async () => {
  const { fetcher, shared, makeTab } = browser();
  const first = createBrowserSession();
  fetcher.mockImplementation(async () => pair());
  await first.login("synthetic@example.edu", "synthetic password");
  const marker = shared.getItem("synapseitu.browser-session.v1");
  const otherWindow = makeTab();
  vi.stubGlobal("window", otherWindow);
  const invalidated = vi.fn();
  const second = createBrowserSession({ onInvalidate: invalidated });
  await second.resume();
  const count = invalidated.mock.calls.length;
  await first.refresh();
  otherWindow.dispatchEvent(new Event("storage"));
  expect(shared.getItem("synapseitu.browser-session.v1")).toBe(marker);
  expect(invalidated).toHaveBeenCalledTimes(count);
  fetcher.mockResolvedValueOnce(Response.json({ id: "synthetic" }));
  await expect(second.get("/auth/sessions/me")).resolves.toEqual({ id: "synthetic" });
});

it("serializes identity reads with rotation and fences an external account change", async () => {
  const { fetcher, shared } = browser();
  const client = createBrowserSession();
  fetcher.mockResolvedValueOnce(pair());
  await client.login("one@example.edu", "synthetic password");
  let finish!: (value: Response) => void;
  fetcher.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  const reading = client.get("/auth/sessions/me");
  await vi.waitFor(() => expect(finish).toBeTypeOf("function"));
  fetcher.mockResolvedValueOnce(pair());
  const rotating = client.refresh();
  finish(Response.json({id:"one"}));
  await expect(reading).resolves.toEqual({id:"one"});
  await rotating;
  finish = undefined!;
  fetcher.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  const stale = client.get("/auth/sessions/me");
  await vi.waitFor(() => expect(finish).toBeTypeOf("function"));
  shared.setItem("synapseitu.browser-session.v1", other + ":external-change");
  finish(Response.json({id:"one"}));
  await expect(stale).rejects.toMatchObject({code:"browser_session_changed"});
});


it("lets logout finish while a single authenticated AI search is still waiting", async () => {
  const { fetcher } = browser();
  const session = createBrowserSession();
  const accept = vi.fn();
  const timeout = vi.spyOn(AbortSignal, "timeout");
  let finish!: (response: Response) => void;
  fetcher.mockResolvedValueOnce(pair()).mockResolvedValueOnce(pair())
    .mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }))
    .mockResolvedValueOnce(new Response(null, { status: 204 }));
  try {
    await session.login("student@example.edu", "synthetic password");
    const search = session.runAiSearch("run-key", accept);
    const rejected = expect(search).rejects.toMatchObject({ code: "browser_session_changed" });
    await vi.waitFor(() => expect(finish).toBeTypeOf("function"));
    expect(timeout).toHaveBeenLastCalledWith(150_000);
    await session.logout();
    expect(fetcher.mock.calls[3]?.[1]?.method).toBe("DELETE");
    finish(Response.json({ outcome: "ok", mode: "llm", items: [] }));
    await rejected;
    expect(accept).not.toHaveBeenCalled();
    expect(fetcher.mock.calls.filter(([url]) => String(url).endsWith("/ai-search/runs"))).toHaveLength(1);
  } finally {
    timeout.mockRestore();
    session.dispose();
  }
});

it.each([200, 401])("rejects an AI search if the shared account changes during refresh (HTTP %s)", async status => {
  const { fetcher, shared } = browser();
  const session = createBrowserSession();
  const accept = vi.fn();
  let finish!: (response: Response) => void;
  fetcher.mockResolvedValueOnce(pair())
    .mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  await session.login("student@example.edu", "synthetic password");
  const search = session.runAiSearch("run-key", accept);
  const rejected = expect(search).rejects.toMatchObject({ code: "browser_session_changed" });
  await vi.waitFor(() => expect(finish).toBeTypeOf("function"));
  shared.setItem("synapseitu.browser-session.v1", other + ":switched");
  finish(status === 200 ? pair() : Response.json({ error: { code: "not_authenticated" } }, { status }));
  await rejected;
  expect(shared.getItem("synapseitu.browser-session.v1")).toBe(other + ":switched");
  expect(fetcher).toHaveBeenCalledTimes(2);
  expect(accept).not.toHaveBeenCalled();
  session.dispose();
});

it.each([sid, other])("fences a search whose result is parsing during sign-in to session %s", async next => {
  const { fetcher } = browser();
  const session = createBrowserSession();
  const accept = vi.fn();
  let parse!: (result: object) => void;
  const response = Response.json({});
  vi.spyOn(response, "json").mockImplementation(() => new Promise(resolve => { parse = resolve; }));
  fetcher.mockResolvedValueOnce(pair()).mockResolvedValueOnce(pair())
    .mockResolvedValueOnce(response).mockResolvedValueOnce(pair(next));
  await session.login("student@example.edu", "synthetic password");
  const search = session.runAiSearch("run-key", accept);
  const rejected = expect(search).rejects.toMatchObject({ code: "browser_session_changed" });
  await vi.waitFor(() => expect(parse).toBeTypeOf("function"));
  await session.login(next === sid ? "student@example.edu" : "other@example.edu", "synthetic password");
  parse({ outcome: "ok", mode: "llm", items: [] });
  await rejected;
  expect(accept).not.toHaveBeenCalled();
  expect(fetcher.mock.calls.filter(([url]) => String(url).endsWith("/ai-search/runs"))).toHaveLength(1);
  session.dispose();
});

it("does not clear a renewed credential or replay a late AI-search 401", async () => {
  const { fetcher, shared } = browser();
  const session = createBrowserSession();
  const accept = vi.fn();
  let finish!: (response: Response) => void;
  fetcher.mockResolvedValueOnce(pair()).mockResolvedValueOnce(pair())
    .mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }))
    .mockResolvedValueOnce(Response.json({ access_token: "new.header.signature", token_type: "Bearer", session_id: sid }))
    .mockResolvedValueOnce(Response.json({ id: "student" }));
  await session.login("student@example.edu", "synthetic password");
  const search = session.runAiSearch("run-key", accept);
  const rejected = expect(search).rejects.toMatchObject({ status: 401 });
  await vi.waitFor(() => expect(finish).toBeTypeOf("function"));
  const marker = shared.getItem("synapseitu.browser-session.v1");
  await session.refresh();
  finish(Response.json({ error: { code: "not_authenticated" } }, { status: 401 }));
  await rejected;
  expect(shared.getItem("synapseitu.browser-session.v1")).toBe(marker);
  await expect(session.get("/auth/sessions/me")).resolves.toEqual({ id: "student" });
  expect(fetcher.mock.calls.filter(([url]) => String(url).endsWith("/ai-search/runs"))).toHaveLength(1);
  expect(accept).not.toHaveBeenCalled();
  session.dispose();
});

/** The backend stores exactly one access_jti per family; refresh replaces it. */
function statefulBackend() {
  const ui = browser();
  let family = sid;
  let serial = 0;
  let latest = "";
  let revoked = false;
  let role = "student";
  let refreshStatus = 200;
  let denyReads = false;
  let rotations = 0;
  let active = 0;
  let peak = 0;
  const deny = (status: number) => Response.json({error:{code:status === 403 ? "account_suspended":"not_authenticated"}},{status});
  ui.fetcher.mockImplementation(async (input, init) => {
    active++; peak = Math.max(peak, active);
    await Promise.resolve();
    try {
      const path = new URL(String(input)).pathname;
      if (path === "/auth/sessions" || path.endsWith("/refresh")) {
        if (path.endsWith("/refresh")) {
          rotations++;
          if (revoked || refreshStatus !== 200) return deny(revoked ? 401 : refreshStatus);
          expect(init?.headers).toMatchObject({"X-Synapse-Session":family});
        } else {
          const body = JSON.parse(String(init?.body));
          family = body.email.startsWith("other") ? other : sid;
          revoked = false;
        }
        latest = "synthetic.jti" + (++serial) + ".signature";
        return Response.json({access_token:latest,token_type:"Bearer",session_id:family});
      }
      if (revoked || denyReads || (init?.headers as Record<string,string>)?.Authorization !== "Bearer " + latest) return deny(401);
      if (refreshStatus === 403) return deny(403);
      return Response.json({id:family,role});
    } finally {active--;}
  });
  return {...ui, revoke:()=>{revoked=true;}, role:(value:string)=>{role=value;},
    failRefresh:(status:number)=>{refreshStatus=status;}, deny:()=>{denyReads=true;},
    rotations:()=>rotations, peak:()=>peak};
}

async function joinedTabs(backend: ReturnType<typeof statefulBackend>) {
  const invalidatedA = vi.fn(), invalidatedB = vi.fn();
  const a = createBrowserSession({onInvalidate:invalidatedA});
  await a.login("first@example.edu", "synthetic password");
  vi.stubGlobal("window", backend.makeTab());
  const b = createBrowserSession({onInvalidate:invalidatedB});
  await b.resume(); // Replaces A's JTI, exactly as the PostgreSQL adapter does.
  invalidatedA.mockClear(); invalidatedB.mockClear();
  return {a,b,invalidatedA,invalidatedB};
}

it("recovers alternating and concurrent two-tab reads after JTI replacement", async () => {
  const backend = statefulBackend();
  const {a,b,invalidatedA,invalidatedB} = await joinedTabs(backend);
  for (const client of [a,b,a,b]) {
    const before = backend.rotations();
    await expect(client.get("/auth/sessions/me")).resolves.toMatchObject({id:sid});
    expect(backend.rotations()-before).toBe(1);
  }
  await a.refresh(); // Ordinary AuthProvider background rotation.
  backend.role("owner");
  await expect(b.get("/auth/sessions/me")).resolves.toMatchObject({role:"owner"});
  await Promise.all([a.get("/auth/sessions/me"),b.get("/auth/sessions/me")]);
  expect(backend.peak()).toBe(1);
  expect(invalidatedA).not.toHaveBeenCalled();
  expect(invalidatedB).not.toHaveBeenCalled();
  a.dispose(); b.dispose();
});

it("refuses an old tab after account switching, including when a read was queued", async () => {
  const backend = statefulBackend();
  const {a,b} = await joinedTabs(backend);
  const switching = b.login("other@example.edu","synthetic password");
  const read = a.get("/auth/sessions/me");
  await switching;
  await expect(read).rejects.toMatchObject({code:"browser_session_changed"});
  const calls = backend.fetcher.mock.calls.length;
  await expect(a.get("/auth/sessions/me")).rejects.toMatchObject({status:401});
  expect(backend.fetcher).toHaveBeenCalledTimes(calls);
  a.dispose(); b.dispose();
});

it.each([401,403,503])("bounds recovery when refresh fails with %s", async status => {
  const backend = statefulBackend();
  const {a,b} = await joinedTabs(backend);
  backend.failRefresh(status);
  const before = backend.rotations();
  await expect(a.get("/auth/sessions/me")).rejects.toMatchObject({status});
  expect(backend.rotations()-before).toBe(1);
  const calls = backend.fetcher.mock.calls.length;
  await expect(a.get("/auth/sessions/me")).rejects.toMatchObject({status:401});
  expect(backend.fetcher).toHaveBeenCalledTimes(calls);
  a.dispose(); b.dispose();
});

it("cannot resurrect revoked sessions and stops after a retried GET is still denied", async () => {
  const backend = statefulBackend();
  const {a,b} = await joinedTabs(backend);
  backend.revoke();
  await expect(a.get("/auth/sessions/me")).rejects.toMatchObject({status:401});
  await expect(b.get("/auth/sessions/me")).rejects.toMatchObject({status:401});
  expect(backend.rotations()).toBe(2); // One explicit join and one failed recovery.
  a.dispose(); b.dispose();

  const again = statefulBackend();
  const client = createBrowserSession();
  await client.login("first@example.edu","synthetic password");
  again.deny();
  await expect(client.get("/auth/sessions/me")).rejects.toMatchObject({status:401});
  expect(again.rotations()).toBe(1);
  client.dispose();
});

it("does not rotate on a direct forbidden read and never retries a credential mutation", async () => {
  const backend = statefulBackend();
  const client = createBrowserSession();
  await client.login("first@example.edu","synthetic password");
  backend.failRefresh(403);
  await expect(client.get("/auth/sessions/me")).rejects.toMatchObject({status:403});
  expect(backend.rotations()).toBe(0);
  backend.fetcher.mockResolvedValueOnce(Response.json({error:{code:"unavailable"}},{status:503}));
  const before = backend.fetcher.mock.calls.length;
  await expect(client.register({email:"new@example.edu",name:"Synthetic",password:"synthetic password",role:"student"})).rejects.toMatchObject({status:503});
  expect(backend.fetcher.mock.calls.length-before).toBe(1);
  client.dispose();
});


it("refreshes to the latest JTI before a mutation and sends it exactly once", async () => {
  const backend=statefulBackend();
  const {a,b}=await joinedTabs(backend);
  const before=backend.rotations();
  await a.patch("/admin/settings/monthly_limit",{value:10});
  expect(backend.rotations()-before).toBe(1);
  const writes=backend.fetcher.mock.calls.filter(([,init])=>init?.method==="PATCH");
  expect(writes).toHaveLength(1);
  expect(writes[0][1]).toMatchObject({body:'{"value":10}',credentials:"omit"});
  await b.get("/auth/sessions/me");
  a.dispose();b.dispose();
});

it.each([401,409,503])("does not replay a submitted mutation returning %s", async status => {
  const backend=statefulBackend();
  const client=createBrowserSession();
  await client.login("first@example.edu","synthetic password");
  const original=backend.fetcher.getMockImplementation()!;
  backend.fetcher.mockImplementation((url,init)=>init?.method==="PATCH"?
    Promise.resolve(Response.json({error:{code:"mutation_failed"}},{status})):original(url,init));
  await expect(client.patch("/admin/settings/monthly_limit",{value:10})).rejects.toMatchObject({status});
  expect(backend.fetcher.mock.calls.filter(([,init])=>init?.method==="PATCH")).toHaveLength(1);
  client.dispose();
});

it("bounds a stalled read and releases the lock for logout", async () => {
  const backend=statefulBackend();
  const client=createBrowserSession();
  await client.login("first@example.edu","synthetic password");
  const original=backend.fetcher.getMockImplementation()!;
  let abort!:()=>void;
  const timeout=vi.spyOn(AbortSignal,"timeout").mockImplementation(()=>{
    const controller=new AbortController();
    abort=()=>controller.abort(new DOMException("Timed out","TimeoutError"));
    return controller.signal;
  });
  backend.fetcher.mockImplementation((url,init)=>String(url).endsWith("/current") ? Promise.resolve(new Response(null,{status:204})) : String(url).endsWith("/stalled")?
    new Promise((_resolve,reject)=>init?.signal?.addEventListener("abort",()=>reject(init.signal!.reason))):original(url,init));
  const stalled=client.get("/stalled");
  await vi.waitFor(()=>expect(abort).toBeTypeOf("function"));
  const rejected=expect(stalled).rejects.toMatchObject({name:"TimeoutError"});
  const logout=client.logout();
  abort();
  await rejected;
  await logout;
  expect(timeout).toHaveBeenCalledWith(15_000);
  timeout.mockRestore();client.dispose();
});

it("shares the one-retry GET transport with generic authorized requests", async () => {
  const { fetcher } = browser();
  const session = createBrowserSession();
  fetcher.mockResolvedValueOnce(pair());
  await session.login("student@example.edu", "synthetic password");
  fetcher.mockResolvedValueOnce(new Response(null, { status: 401 }))
    .mockResolvedValueOnce(pair()).mockResolvedValueOnce(Response.json({ items: [] }));
  await expect(session.request<{ items: unknown[] }>("/eligibility/opportunities?q=math"))
    .resolves.toEqual({ items: [] });
  expect(fetcher.mock.calls.filter(([url]) => String(url).includes("/eligibility/opportunities"))).toHaveLength(2);
  session.dispose();
});

it.each(["/chat/conversations", "/chat/messages", "/opportunities/example/candidate-ranking", "/auth/verification/resend"])(
  "dispatches a single authorized POST to %s without cookies",
  async path => {
    const { fetcher } = browser();
    const session = createBrowserSession();
    fetcher.mockResolvedValueOnce(pair()).mockResolvedValueOnce(pair())
      .mockResolvedValueOnce(Response.json({ ok: true }));
    await session.login("student@example.edu", "synthetic password");
    await expect(session.request(path, { method: "POST", body: { key: "synthetic" } })).resolves.toEqual({ ok: true });
    expect(fetcher.mock.calls[2]).toEqual([origin + path, expect.objectContaining({
      method: "POST", body: JSON.stringify({ key: "synthetic" }), credentials: "omit",
      redirect: "error", cache: "no-store", referrerPolicy: "no-referrer",
      headers: { Accept: "application/json", "Content-Type": "application/json",
        Authorization: "Bearer " + token, "X-Synapse-Request": "browser" },
    })]);
    expect(fetcher).toHaveBeenCalledTimes(3);
    session.dispose();
  },
);

it.each([401, 403, 409, 503])("does not replay an authorized POST after HTTP %s", async status => {
  const { fetcher } = browser();
  const session = createBrowserSession();
  fetcher.mockResolvedValueOnce(pair()).mockResolvedValueOnce(pair())
    .mockResolvedValueOnce(new Response(null, { status }));
  await session.login("student@example.edu", "synthetic password");
  await expect(session.request("/chat/messages", { method: "POST" })).rejects.toMatchObject({ status });
  expect(fetcher.mock.calls.filter(([url]) => String(url).endsWith("/chat/messages"))).toHaveLength(1);
  session.dispose();
});

it("does not replay a POST when its response is lost or dispatch on a failed pre-submit refresh", async () => {
  const { fetcher } = browser();
  const session = createBrowserSession();
  fetcher.mockResolvedValueOnce(pair()).mockResolvedValueOnce(pair())
    .mockRejectedValueOnce(new TypeError("lost response"));
  await session.login("student@example.edu", "synthetic password");
  await expect(session.request("/chat/messages", { method: "POST" })).rejects.toThrow("lost response");
  fetcher.mockResolvedValueOnce(new Response(null, { status: 503 }));
  await expect(session.request("/chat/messages", { method: "POST" })).rejects.toMatchObject({ status: 503 });
  expect(fetcher.mock.calls.filter(([url]) => String(url).endsWith("/chat/messages"))).toHaveLength(1);
  session.dispose();
});

it("lets logout complete during a generic POST and discards its late response", async () => {
  const { fetcher } = browser();
  const session = createBrowserSession();
  let finish!: (response: Response) => void;
  fetcher.mockResolvedValueOnce(pair()).mockResolvedValueOnce(pair())
    .mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }))
    .mockResolvedValueOnce(new Response(null, { status: 204 }));
  await session.login("student@example.edu", "synthetic password");
  const pending = session.request("/chat/messages", { method: "POST", timeoutMs: 150_000 });
  const rejected = expect(pending).rejects.toMatchObject({ code: "browser_session_changed" });
  await vi.waitFor(() => expect(finish).toBeTypeOf("function"));
  await session.logout();
  finish(Response.json({ private: "retired account" }));
  await rejected;
  expect(fetcher.mock.calls.filter(([url]) => String(url).endsWith("/chat/messages"))).toHaveLength(1);
  session.dispose();
});

it("rejects external, malformed and cookie-changing paths before credential rotation", async () => {
  const { fetcher } = browser();
  const session = createBrowserSession();
  fetcher.mockResolvedValueOnce(pair());
  await session.login("student@example.edu", "synthetic password");
  for (const path of ["//other.example", "https://other.example", "/\\other.example",
    "/chat/messages#fragment", "/auth/sessions/refresh", "/auth/password-resets/complete",
    "/chat/../auth/sessions/current", "/auth%2fsessions/refresh"]) {
    await expect(session.request(path, { method: "POST" })).rejects.toThrow();
  }
  await expect(session.request("/chat/messages", { method: "POST", timeoutMs: 150_001 })).rejects.toThrow();
  expect(fetcher).toHaveBeenCalledTimes(1);
  session.dispose();
});

it("opts into a production-build loopback demo only at the agreed proxy prefix", async () => {
  const demo = "http://localhost";
  const { fetcher } = browser(demo, demo + "/backend");
  vi.stubEnv("NODE_ENV", "production");
  expect(() => createBrowserSession()).toThrow();
  expect(() => createBrowserSession({ localDemo: true, localDevelopment: true })).toThrow();
  const session = createBrowserSession({ localDemo: true });
  fetcher.mockResolvedValueOnce(pair()).mockResolvedValueOnce(Response.json({ id: "student" }))
    .mockResolvedValueOnce(pair()).mockResolvedValueOnce(Response.json({ ok: true }));
  await session.login("student@example.edu", "synthetic password");
  await expect(session.request("/auth/sessions/me")).resolves.toEqual({ id: "student" });
  await expect(session.request("/chat/conversations", { method: "POST" })).resolves.toEqual({ ok: true });
  expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
    demo + "/backend/auth/sessions", demo + "/backend/auth/sessions/me",
    demo + "/backend/auth/sessions/refresh", demo + "/backend/chat/conversations",
  ]);
  await expect(session.request("/../outside")).rejects.toThrow("Invalid API path");
  await expect(session.request("/%2e%2e/outside", { method: "POST" })).rejects.toThrow("Invalid API path");
  expect(fetcher).toHaveBeenCalledTimes(4);
  session.dispose();
});

it.each([
  ["http://example.test", "http://example.test/backend"],
  ["http://localhost:3000", "http://localhost:3000/backend"],
  ["http://localhost", "http://localhost:8000"],
  ["http://localhost", "http://localhost/api"],
  ["http://localhost", "https://example.test/backend"],
])("denies unapproved demo UI/API pair %s / %s", (ui, api) => {
  browser(ui, api);
  vi.stubEnv("NODE_ENV", "production");
  expect(() => createBrowserSession({ localDemo: true })).toThrow();
});

it("refreshes the latest JTI and sends only the supported notification PUTs", async () => {
  const backend = statefulBackend();
  const { a, b } = await joinedTabs(backend);
  await a.updateNotification({ kind: "read", id: sid });
  await b.updateNotification({ kind: "preference", category: "answers", enabled: false });
  await b.updateNotification({ kind: "email", category: "answers", enabled: false });
  const writes = backend.fetcher.mock.calls.filter(([, init]) => init?.method === "PUT");
  expect(writes).toHaveLength(3);
  expect(writes[0]).toMatchObject([origin + "/notifications/" + sid + "/read", { body: undefined }]);
  expect(writes[1]).toMatchObject([origin + "/notifications/preferences/answers", { body: '{"enabled":false}' }]);
  expect(writes[2]).toMatchObject([origin + "/notifications/preferences/answers/email", { body: '{"enabled":false}' }]);
  await expect(a.updateNotification({ kind: "read", id: "../preferences" })).rejects.toThrow();
  await expect(a.updateNotification({ kind: "email", category: "../x" as "answers", enabled: true })).rejects.toThrow();
  expect(backend.fetcher.mock.calls.filter(([, init]) => init?.method === "PUT")).toHaveLength(3);
  a.dispose();
  b.dispose();
});

it.each([401, 403, 404, 503])("does not replay a notification mutation denied with %s", async status => {
  const backend = statefulBackend();
  const { a, b, invalidatedA } = await joinedTabs(backend);
  const original = backend.fetcher.getMockImplementation()!;
  backend.fetcher.mockImplementation((url, init) => init?.method === "PUT"
    ? Promise.resolve(Response.json({ error: { code: "denied" } }, { status }))
    : original(url, init));
  await expect(a.updateNotification({ kind: "read", id: sid })).rejects.toMatchObject({ status });
  expect(backend.fetcher.mock.calls.filter(([, init]) => init?.method === "PUT")).toHaveLength(1);
  if (status === 401 || status === 403) expect(invalidatedA).toHaveBeenCalled();
  a.dispose();
  b.dispose();
});

it("fences a queued notification mutation across a switch to another account", async () => {
  const backend = statefulBackend();
  const { a, b } = await joinedTabs(backend);
  const switching = b.login("other@example.edu", "synthetic password");
  const update = a.updateNotification({ kind: "read", id: sid });
  await switching;
  await expect(update).rejects.toMatchObject({ code: "browser_session_changed" });
  expect(backend.fetcher.mock.calls.filter(([, init]) => init?.method === "PUT")).toHaveLength(0);
  a.dispose();
  b.dispose();
});

it("dispatches a single authorized PATCH, as the opportunity edit form needs (WBS-5.1)", async () => {
  const { fetcher } = browser();
  const session = createBrowserSession();
  fetcher.mockResolvedValueOnce(pair()).mockResolvedValueOnce(pair())
    .mockResolvedValueOnce(Response.json({ id: "opp" }));
  await session.login("owner@example.edu", "synthetic password");
  await expect(session.request("/opportunities/opp", { method: "PATCH", body: { title: "New" } }))
    .resolves.toEqual({ id: "opp" });
  expect(fetcher.mock.calls[2]).toEqual([origin + "/opportunities/opp", expect.objectContaining({
    method: "PATCH", body: JSON.stringify({ title: "New" }), credentials: "omit",
  })]);
  expect(fetcher).toHaveBeenCalledTimes(3);
  session.dispose();
});

it("keeps every field name of a feature request's validation error (FR-25.2)", async () => {
  const { fetcher } = browser();
  const session = createBrowserSession();
  const invalid = Response.json({ error: { code: "validation_failed", message: "x", fields: [
    { field: "deadline", code: "deadline_in_past", message: "x" },
    { field: "requirements.0.threshold", code: "invalid_threshold", message: "x" },
  ] } }, { status: 422 });
  fetcher.mockResolvedValueOnce(pair()).mockResolvedValueOnce(pair()).mockResolvedValueOnce(invalid);
  await session.login("owner@example.edu", "synthetic password");
  await expect(session.request("/opportunities", { method: "POST", body: {} })).rejects.toMatchObject({
    status: 422, code: "validation_failed", fields: ["deadline", "requirements.0.threshold"],
  });
  session.dispose();
});

it("refuses unsupported methods and deletion outside the CV endpoint", async () => {
  const { fetcher } = browser();
  const session = createBrowserSession();
  await expect(session.request("/opportunities/opp", { method: "PUT" } as never)).rejects.toThrow(
    "Unsupported authenticated request method.",
  );
  await expect(session.request("/opportunities/opp", { method: "DELETE" })).rejects.toThrow(
    "Unsupported authenticated deletion.",
  );
  expect(fetcher).not.toHaveBeenCalled();
  session.dispose();
});

it("sends CV multipart and delete with bearer auth and no replay or cookie", async () => {
  const { fetcher } = browser();
  const session = createBrowserSession();
  fetcher.mockResolvedValueOnce(pair());
  await session.login("student@example.edu", "synthetic password");
  const form = new FormData();
  form.append("file", new Blob(["%PDF-1.7"], { type: "application/pdf" }), "synthetic.pdf");
  form.append("accepted", "true");
  form.append("consent_version", "a".repeat(64));
  fetcher.mockResolvedValueOnce(pair()).mockResolvedValueOnce(Response.json({ id: "cv" }));
  await expect(session.request("/profiles/me/cv", { method: "POST", body: form })).resolves.toEqual({ id: "cv" });
  const [, upload] = fetcher.mock.calls.at(-1)!;
  expect(upload?.body).toBe(form);
  expect(upload?.credentials).toBe("omit");
  expect(new Headers(upload?.headers).get("Authorization")).toBe("Bearer " + token);
  expect(new Headers(upload?.headers).has("Content-Type")).toBe(false);
  fetcher.mockResolvedValueOnce(pair()).mockResolvedValueOnce(new Response(null, { status: 204 }));
  await expect(session.request("/profiles/me/cv", { method: "DELETE" })).resolves.toBeUndefined();
  expect(fetcher.mock.calls.at(-1)?.[1]?.method).toBe("DELETE");
  await expect(session.request("/auth/sessions/current", { method: "DELETE" })).rejects.toThrow();
  await expect(session.request("/other", { method: "POST", body: form })).rejects.toThrow();
});

it("does not refresh or dispatch a pre-cancelled Discovery request", async () => {
  const { fetcher } = browser();
  const client = createBrowserSession();
  fetcher.mockResolvedValueOnce(pair());
  await client.login("student@example.edu", "synthetic password");
  const controller = new AbortController();
  controller.abort();
  await expect(client.request("/discovery/search", {
    method: "POST", body: { limit: 10 }, signal: controller.signal,
  })).rejects.toMatchObject({ name: "AbortError" });
  expect(fetcher).toHaveBeenCalledTimes(1);
  client.dispose();
});

it("does not dispatch Discovery if cancelled while refreshing credentials", async () => {
  const { fetcher } = browser();
  const client = createBrowserSession();
  fetcher.mockResolvedValueOnce(pair());
  await client.login("student@example.edu", "synthetic password");
  let finish!: (value: Response) => void;
  fetcher.mockImplementationOnce(() => new Promise<Response>(resolve => { finish = resolve; }));
  const controller = new AbortController();
  const pending = client.request("/discovery/search", {
    method: "POST", body: { limit: 10 }, signal: controller.signal,
  });
  const rejected = expect(pending).rejects.toMatchObject({ name: "AbortError" });
  await vi.waitFor(() => expect(finish).toBeTypeOf("function"));
  controller.abort();
  finish(pair());
  await rejected;
  expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
    origin + "/auth/sessions", origin + "/auth/sessions/refresh",
  ]);
  client.dispose();
});

it.each([
  ["application/pdf", "original-cv.pdf"],
  ["text/html; charset=utf-8", "adapted-cv.html"],
])("downloads an authorized CV as %s", async (mediaType, filename) => {
  const { fetcher } = browser();
  const session = createBrowserSession();

  fetcher.mockResolvedValueOnce(pair());
  await session.login("student@example.test", "synthetic password");

  fetcher.mockResolvedValueOnce(new Response("synthetic file", {
    headers: { "Content-Type": mediaType },
  }));

  const result = await session.downloadCvAdaptation(sid);

  expect(result.filename).toBe(filename);
  expect(await result.blob.text()).toBe("synthetic file");

  expect(fetcher.mock.calls[1]).toEqual([
    origin + `/cv-adaptations/${sid}/export`,
    expect.objectContaining({
      credentials: "omit",
      redirect: "error",
      cache: "no-store",
      headers: {
        Accept: "application/pdf, text/html",
        Authorization: "Bearer " + token,
      },
    }),
  ]);

  session.dispose();
});

it("refuses arbitrary export paths before network access", async () => {
  const { fetcher } = browser();
  const session = createBrowserSession();

  fetcher.mockResolvedValueOnce(pair());
  await session.login("student@example.test", "synthetic password");

  await expect(
    session.downloadCvAdaptation("https://other.example/private")
  ).rejects.toThrow("Invalid adaptation ID.");

  expect(fetcher).toHaveBeenCalledTimes(1);

  session.dispose();
});

it("refuses an unexpected download content type", async () => {
  const { fetcher } = browser();
  const session = createBrowserSession();

  fetcher.mockResolvedValueOnce(pair());
  await session.login("student@example.test", "synthetic password");

  fetcher.mockResolvedValueOnce(Response.json({ private: "unexpected" }));

  await expect(session.downloadCvAdaptation(sid)).rejects.toMatchObject({
    status: 503,
    code: "cv_export_unavailable",
  });

  session.dispose();
});

it("drops a delayed CV download after an account change", async () => {
  const { fetcher } = browser();
  const session = createBrowserSession();

  fetcher.mockResolvedValueOnce(pair());
  await session.login("student@example.test", "synthetic password");

  let finish!: (response: Response) => void;

  fetcher.mockImplementationOnce(() => new Promise((resolve) => {
    finish = resolve;
  }));

  const pending = session.downloadCvAdaptation(sid);
  await vi.waitFor(() => expect(finish).toBeTypeOf("function"));

  window.localStorage.setItem(
    "synapseitu.browser-session.v1",
    other + ":external-change",
  );

  finish(new Response("synthetic file", {
    headers: { "Content-Type": "application/pdf" },
  }));

  await expect(pending).rejects.toMatchObject({ status: 409 });

  session.dispose();
});
