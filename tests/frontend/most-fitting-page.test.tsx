// @vitest-environment-options {"url":"https://synapse.example"}


// WBS-8.2 "Most fitting for me" page (UC-07, FR-38, FR-39, FR-59).
// Decisions: D-EP-5 (changed) with the conditions S1 and S2, C2, EP-3.
// Shared TR/EN language resources (WBS-14.4).
import { StrictMode } from "react";
import {
  act,
  cleanup,
  fireEvent,
  render as renderBase,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import {
  afterEach,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";
import { AuthProvider, useAuth } from "@/components/auth-provider";
import MostFittingPage from "@/app/most-fitting/page";
import MostFittingLayout from "@/app/most-fitting/layout";
import {
  DEFAULT_LANGUAGE,
  LanguageProvider,
  useLanguage,
} from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/most-fitting";

function render(ui: Parameters<typeof renderBase>[0]) {
  return renderBase(ui, {
    wrapper: ({ children }) => (
      <LanguageProvider><AuthProvider>{children}</AuthProvider></LanguageProvider>
    ),
  });
}

const sessionKey = "synapseitu.browser-session.v1";
const sessionId = "a0000000-0000-4000-8000-000000000001";
const token = "synthetic.header.signature";
const storagePrefix = "synapseitu.most-fitting.";
const student = { id: "user-a", role: "student", verified: true, suspended: false };

function Logout() {
  const { run } = useAuth();
  return <button onClick={() => void run((session) => session.logout())}>Sign out</button>;
}

const t = texts[DEFAULT_LANGUAGE];
const UUID =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const MINUTE = 60_000;
const START = new Date("2026-12-01T10:00:00Z");


type Json = Record<string, unknown>;

function item(id: string, title: string, reason: string | null, missingPlus: Json[] = []) {
  return {
    opportunity: { id, title, description: `About ${title}.`, institution: "ITU", deadline: null },
    reason,
    missing_plus: missingPlus,
  };
}

const PLUS = [
  { requirement_id: "p1", rule_type: "skill", threshold: { skill: "medical imaging" }, status: "not_met", reason: "skill_missing" },
  { requirement_id: "p2", rule_type: "skill", threshold: { skill: "Docker" }, status: "cannot_check", reason: "missing_profile_data" },
];
const VISION = "Medical image segmentation assistant";
const NLP = "Turkish NLP intern";

function ranked(mode = "llm", titles = [VISION, NLP]): Json {
  const reason = (title: string) => (mode === "llm" ? `Your skills fit ${title}.` : null);
  return {
    outcome: "ok",
    mode,
    items: titles.map((title, n) => item(`o${n}`, title, reason(title), n === 0 ? PLUS : [])),
  };
}

function outcome(name: string): Json {
  return { outcome: name, mode: null, items: [] };
}

function json(status: number, body: Json): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function apiError(status: number, code: string): Response {
  return json(status, { error: { code, message: "Developer text that the page must not show." } });
}

let fetchMock: ReturnType<typeof vi.fn>;
let identity: Json;
let refreshCount: number;
let refreshFailureAt: number;
let tick: () => void;

/** Makes every request answer with `response` (a new copy for each request). */
function answer(response: () => Response | Promise<Response>) {
  fetchMock.mockImplementation(async () => response());
}

/** The requests of the page without the reads of the allowance line (FR-59) and the profile card. */
function runCalls() {
  return fetchMock.mock.calls.filter(([input]) =>
    !String(input).endsWith("/credits/ai-allowance") && !String(input).endsWith("/profiles/me"));
}

/** The key of each run request that the page sent, after a check of the request itself. */
function sentKeys(): string[] {
  return runCalls().map(([input, init]) => {
    expect(String(input)).toBe("https://synapse.example/ai-search/runs");
    expect(init.method).toBe("POST");
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer " + token);
    expect(init.credentials).toBe("omit");
    expect(new Headers(init.headers).get("Content-Type")).toContain("application/json");
    const body = JSON.parse(init.body);
    expect(Object.keys(body)).toEqual(["key", "language"]);
    expect(body.language).toBe("tr"); // the language of the page in these tests
    return body.key;
  });
}

/** How the browser reached the page (Navigation Timing), for the condition S1. */
function arriveBy(type: "navigate" | "reload" | "back_forward", url = window.location.href) {
  Object.defineProperty(performance, "getEntriesByType", {
    configurable: true,
    value: (kind: string) => (kind === "navigation" ? [{ type, name: url }] : []),
  });
}

/** The list entry of one result, found by its title. */
async function result(title: string): Promise<HTMLElement> {
  const heading = await screen.findByText(title);
  const entry = heading.closest("li");
  if (!entry) throw new Error(`"${title}" is not inside a list item`);
  return entry;
}

/** Opens the page, waits for the first result, then closes it (as if the tab moved away). */
async function firstVisit(body: Json = ranked()) {
  answer(() => json(200, body));
  render(<MostFittingPage />);
  await result(VISION);
  cleanup();
}

beforeEach(() => {
  fetchMock = vi.fn();
  identity = student;
  refreshCount = 0;
  refreshFailureAt = -1;
  const setIntervalOriginal = window.setInterval;
  vi.spyOn(window, "setInterval").mockImplementation((callback, delay, ...args) => {
    if (delay === 10 * MINUTE) { tick = callback as () => void; return 123456; }
    return setIntervalOriginal(callback, delay, ...args);
  });
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "https://synapse.example");
  vi.stubEnv("NEXT_PUBLIC_AUTH_LOCAL_DEVELOPMENT", "false");
  Object.defineProperty(window, "isSecureContext", { configurable: true, value: true });
  let last: Promise<unknown> = Promise.resolve();
  Object.defineProperty(navigator, "locks", {
    configurable: true,
    value: { request: (_name: string, work: () => Promise<unknown>) => {
      const result = last.then(work);
      last = result.catch(() => {});
      return result;
    } },
  });
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const path = new URL(url).pathname;
    if (path === "/auth/sessions/me") return json(200, identity);
    if (path === "/auth/sessions/refresh") {
      if (++refreshCount === refreshFailureAt) return apiError(503, "auth_unavailable");
      return json(200, { token_type: "Bearer", access_token: token, session_id: sessionId });
    }
    if (path === "/auth/sessions/current") return new Response(null, { status: 204 });
    return fetchMock(url, init);
  });
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(START);
  window.sessionStorage.clear();
  window.sessionStorage.setItem(sessionKey, sessionId);
  window.localStorage.setItem(sessionKey, sessionId + ":test");
  arriveBy("navigate");
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("opening the page starts one run (FR-38, D-EP-5)", () => {
  it("sends one request with a new UUID key and shows a loading text", async () => {
    let finish: (response: Response) => void = () => {};
    answer(() => new Promise<Response>((resolve) => (finish = resolve)));
    render(<MostFittingPage />);
    expect(await screen.findByText(t.loading)).toBeTruthy();
    await waitFor(() => expect(runCalls()).toHaveLength(1));
    expect(sentKeys()[0]).toMatch(UUID);

    finish(json(200, ranked()));
    await result(VISION);
    expect(screen.queryByText(t.loading)).toBeNull();
    expect(runCalls()).toHaveLength(1);
  });

  it("sends only one request when React runs the effects twice (development mode)", async () => {
    answer(() => json(200, ranked()));
    render(
      <StrictMode>
        <MostFittingPage />
      </StrictMode>,
    );
    await result(VISION);
    expect(runCalls()).toHaveLength(1);
  });

  it("starts a new run with a different key when the student selects Run again", async () => {
    answer(() => json(200, ranked("llm", [VISION])));
    render(<MostFittingPage />);
    await result(VISION);

    answer(() => json(200, ranked("llm", [NLP])));
    fireEvent.click(screen.getByRole("button", { name: t.runAgain }));
    await result(NLP);

    const keys = sentKeys();
    expect(keys).toHaveLength(2);
    expect(keys[1]).toMatch(UUID);
    expect(keys[1]).not.toBe(keys[0]);
    expect(screen.queryByText(VISION)).toBeNull();
  });
});

describe("ranked results", () => {
  it("shows the results in order, each with its reason and its missing plus requirements", async () => {
    answer(() => json(200, ranked()));
    render(<MostFittingPage />);
    const first = await result(VISION);
    const second = await result(NLP);
    expect(first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(first.closest("ol")).toBeTruthy();
    expect(within(first).getByText(`Your skills fit ${VISION}.`)).toBeTruthy();
    expect(within(first).getByText("ITU", { exact: false })).toBeTruthy();
    expect(within(second).getByText(`Your skills fit ${NLP}.`)).toBeTruthy();
    // The missing plus requirements, each with its status (US-34).
    expect(within(first).getByText(t.missingPlus)).toBeTruthy();
    const notMet = within(first).getByText("medical imaging", { exact: false }).closest("li");
    expect(notMet?.textContent).toContain(t.status.not_met);
    const unknown = within(first).getByText("Docker", { exact: false }).closest("li");
    expect(unknown?.textContent).toContain(t.status.cannot_check);
    expect(within(second).queryByText(t.missingPlus)).toBeNull();
  });

  it("links each title to the opportunity's page, where the student applies (FR-30)", async () => {
    answer(() => json(200, ranked()));
    render(<MostFittingPage />);
    const link = within(await result(NLP)).getByRole("link", { name: NLP });
    expect(link.getAttribute("href")).toBe("/opportunities/o1");
  });

  it.each(["similarity", "full_text"] as const)(
    "shows the %s note on every fallback result and one notice at the top (C2)",
    async (mode) => {
      answer(() => json(200, ranked(mode)));
      render(<MostFittingPage />);
      for (const title of [VISION, NLP]) {
        expect(within(await result(title)).getByText(t.modeNote[mode])).toBeTruthy();
      }
      expect(screen.getAllByText(t.modeNote[mode])).toHaveLength(2);
      expect(screen.getAllByText(t.fallbackNotice)).toHaveLength(1);
      expect(within(await result(VISION)).getByText(t.missingPlus)).toBeTruthy();
    },
  );
});

describe("outcomes without a result (UC-07 A1, A2)", () => {
  it.each(["switch_off", "limit_reached"] as const)("shows the message for %s", async (name) => {
    answer(() => json(200, outcome(name)));
    render(<MostFittingPage />);
    expect(await screen.findByText(t.outcomes[name])).toBeTruthy();
    expect(screen.queryByRole("listitem")).toBeNull();
  });

  it("sends a student without a CV summary to the profile page", async () => {
    answer(() => json(200, outcome("no_cv_summary")));
    render(<MostFittingPage />);
    expect(await screen.findByText(t.outcomes.no_cv_summary)).toBeTruthy();
    expect(screen.getByRole("link", { name: t.addCv }).getAttribute("href")).toBe("/profile");
  });

  it("does not tell a student with a pending summary to upload the CV first", () => {
    // A CV can be uploaded while its summary is still pending: the text covers both cases.
    expect(texts.tr.outcomes.no_cv_summary).toBe(
      "Yapay zekâ araması CV özetinizi kullanır. CV'niz yoksa yükleyin; yüklediyseniz özet hazır olunca tekrar deneyin.",
    );
    expect(texts.en.outcomes.no_cv_summary).toBe(
      "The AI search uses your CV summary. If you have no CV, upload one; if you have, try again when its summary is ready.",
    );
  });

  it("links to the filtered search when the eligible pool is empty", async () => {
    answer(() => json(200, outcome("empty_pool")));
    render(<MostFittingPage />);
    expect(await screen.findByText(t.outcomes.empty_pool)).toBeTruthy();
    expect(screen.getByRole("link", { name: t.openSearch }).getAttribute("href")).toBe("/search");
  });

  it("tells all hidden from nothing eligible and links to the hidden list (#139)", async () => {
    answer(() => json(200, { ...outcome("empty_pool"), hidden_eligible: 2 }));
    render(<MostFittingPage />);
    const message = await screen.findByText(t.allHidden, { exact: false });
    expect(message.textContent).toContain("2");
    expect(screen.queryByText(t.outcomes.empty_pool)).toBeNull();
    expect(screen.getByRole("link", { name: t.openHidden }).getAttribute("href")).toBe("/search#hidden");
  });
});

describe("errors (NFR-19, EP-3)", () => {
  it.each([
    [401, "not_authenticated", t.loginRequired],
    [409, "ai_search_request_already_claimed", t.requestAlreadyClaimed],
    [503, "not_configured", t.error],
  ])("does not replay the POST after HTTP %i", async (status, code, message) => {
    answer(() => apiError(status, code));
    render(<MostFittingPage />);
    await screen.findByText(message);
    expect(sentKeys()).toHaveLength(1);
    expect(window.sessionStorage.getItem(storagePrefix + student.id)).toBeNull();
  });

  it("sends a student without a profile to the profile page, not to the error text", async () => {
    answer(() => apiError(404, "profile_not_found"));
    render(<MostFittingPage />);
    expect(await screen.findByText(t.profileMissing)).toBeTruthy();
    expect(screen.getByRole("link", { name: t.completeProfile }).getAttribute("href")).toBe("/profile");
    expect(screen.queryByText(t.error)).toBeNull();
  });
});

describe("the stored result (D-EP-5, S1, S2)", () => {
  it("shows the stored result after a back or forward navigation", async () => {
    await firstVisit();
    arriveBy("back_forward");
    render(<MostFittingPage />);
    await result(VISION);
    expect(runCalls()).toHaveLength(1);
  });

  it("starts a new run when the student comes to the page by a link (S1)", async () => {
    await firstVisit();
    arriveBy("navigate");
    answer(() => json(200, ranked("llm", [NLP])));
    render(<MostFittingPage />);
    await result(NLP);
    expect(runCalls()).toHaveLength(2);
    expect(screen.queryByText(VISION)).toBeNull();
  });

  it("starts a new run when the reload was on a different page (S1)", async () => {
    await firstVisit();
    arriveBy("reload", new URL("/search", window.location.href).href);
    answer(() => json(200, ranked("llm", [NLP])));
    render(<MostFittingPage />);
    await result(NLP);
    expect(runCalls()).toHaveLength(2);
  });

  it("uses a stored result for 15 minutes at most (S1)", async () => {
    await firstVisit();
    arriveBy("reload");

    vi.setSystemTime(START.getTime() + 14 * MINUTE);
    render(<MostFittingPage />);
    await result(VISION);
    expect(runCalls()).toHaveLength(1);
    cleanup();

    vi.setSystemTime(START.getTime() + 16 * MINUTE);
    answer(() => json(200, ranked("llm", [NLP])));
    render(<MostFittingPage />);
    await result(NLP);
    expect(runCalls()).toHaveLength(2);
  });

  it("shows the time of the run next to Run again, also for a stored result (S1)", async () => {
    answer(() => json(200, ranked()));
    const first = render(<MostFittingPage />);
    await result(VISION);
    const shown = () => document.querySelector("time")?.getAttribute("datetime");
    expect(new Date(String(shown())).getTime()).toBe(START.getTime());
    expect(screen.getByRole("button", { name: t.runAgain })).toBeTruthy();
    first.unmount();

    arriveBy("reload");
    vi.setSystemTime(START.getTime() + 5 * MINUTE);
    render(<MostFittingPage />);
    await result(VISION);
    expect(new Date(String(shown())).getTime()).toBe(START.getTime());
  });

  it("puts the user id in every storage key (S2)", async () => {
    await firstVisit();
    const keys = Object.keys(window.sessionStorage).filter((key) => key.startsWith(storagePrefix));
    expect(keys.length).toBeGreaterThan(0);
    for (const key of keys) expect(key).toContain("user-a");
  });

  it("clears a previous result and sends no POST when signed out", async () => {
    window.localStorage.removeItem(sessionKey);
    window.sessionStorage.setItem(storagePrefix + student.id, JSON.stringify({ at: START, result: ranked() }));
    arriveBy("reload");
    render(<MostFittingPage />);
    await screen.findByText(t.loginRequired);
    expect(screen.queryByText(VISION)).toBeNull();
    expect(runCalls()).toHaveLength(0);
    expect(window.sessionStorage.getItem(storagePrefix + student.id)).toBeNull();
  });

  it.each([
    [{ verified: false }, t.notVerified],
    [{ suspended: true }, t.forbidden],
    [{ role: "owner" }, t.forbidden],
  ])("does not restore cached results under a changed authorization state", async (change, message) => {
    await firstVisit();
    identity = { ...student, ...change };
    arriveBy("reload");
    render(<MostFittingPage />);
    await screen.findByText(message);
    expect(screen.queryByText(VISION)).toBeNull();
    expect(runCalls()).toHaveLength(1);
    expect(window.sessionStorage.getItem(storagePrefix + student.id)).toBeNull();
  });

  it("removes the displayed and stored result on logout", async () => {
    answer(() => json(200, ranked()));
    render(<><Logout /><MostFittingPage /></>);
    await result(VISION);
    window.sessionStorage.setItem("unrelated", "keep");
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await screen.findByText(t.loginRequired);
    expect(screen.queryByText(VISION)).toBeNull();
    expect(window.sessionStorage.getItem(storagePrefix + student.id)).toBeNull();
    expect(window.sessionStorage.getItem("unrelated")).toBe("keep");
  });

  it("discards an in-flight response after another tab changes accounts", async () => {
    let finish!: (response: Response) => void;
    answer(() => new Promise<Response>((resolve) => { finish = resolve; }));
    render(<MostFittingPage />);
    await waitFor(() => expect(runCalls()).toHaveLength(1));
    await act(async () => {
      window.localStorage.setItem(sessionKey, "another-session:changed");
      finish(json(200, ranked()));
    });
    await screen.findByText(t.loginRequired);
    expect(screen.queryByText(VISION)).toBeNull();
    expect(window.sessionStorage.getItem(storagePrefix + student.id)).toBeNull();
    expect(runCalls()).toHaveLength(1);
  });

  it("does not restore a result stored for a different user", async () => {
    window.sessionStorage.setItem(storagePrefix + "user-b", JSON.stringify({ at: START, result: ranked() }));
    arriveBy("reload");
    answer(() => json(200, ranked("llm", [NLP])));
    render(<MostFittingPage />);
    await result(NLP);
    expect(screen.queryByText(VISION)).toBeNull();
    expect(runCalls()).toHaveLength(1);
  });
});



describe("runtime language switching (WBS-14.4)", () => {
  it("translates existing results without starting another AI run", async () => {
    function LanguageControl() {
      const { setLanguage } = useLanguage();

      return (
        <button type="button" onClick={() => setLanguage("en")}>
          EN
        </button>
      );
    }

    answer(() => json(200, ranked("similarity")));

    render(
      <>
        <LanguageControl />
        <MostFittingPage />
      </>,
    );

    await result(VISION);

    expect(
      screen.getByRole("heading", {
        name: texts.tr.title,
        level: 1,
      }),
    ).toBeTruthy();

    expect(runCalls()).toHaveLength(1);

    fireEvent.click(
      screen.getByRole("button", { name: "EN" }),
    );

    expect(
      screen.getByRole("heading", {
        name: texts.en.title,
        level: 1,
      }),
    ).toBeTruthy();

    expect(
      screen.getByText(texts.en.fallbackNotice),
    ).toBeTruthy();

    expect(
      screen.getAllByText(texts.en.modeNote.similarity),
    ).toHaveLength(2);

    expect(screen.getByText(VISION)).toBeTruthy();
    expect(runCalls()).toHaveLength(1);
  });
});

it("offers explicit retry after a failed pre-POST refresh without spending a run", async () => {
  refreshFailureAt = 2;
  answer(() => json(200, ranked()));
  render(<MostFittingLayout><MostFittingPage /></MostFittingLayout>);
  await screen.findByText(t.error);
  expect(runCalls()).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: t.runAgain }));
  await result(VISION);
  expect(runCalls()).toHaveLength(1);
});

it("keeps the existing result through a temporary background refresh failure and recovery", async () => {
  answer(() => json(200, ranked()));
  render(<MostFittingLayout><MostFittingPage /></MostFittingLayout>);
  await result(VISION);
  const stored = sessionStorage.getItem(storagePrefix + student.id);
  refreshFailureAt = 3;
  await act(async () => { tick(); });
  await waitFor(() => expect(refreshCount).toBe(3));
  expect(screen.getByText(VISION)).toBeTruthy();
  expect(sessionStorage.getItem(storagePrefix + student.id)).toBe(stored);
  await act(async () => { tick(); });
  await waitFor(() => expect(refreshCount).toBe(4));
  expect(screen.getByText(VISION)).toBeTruthy();
  expect(runCalls()).toHaveLength(1);
});

it("renders the actual route fallback with a unique focusable main target", async () => {
  identity = { ...student, verified: false };
  render(<MostFittingLayout><MostFittingPage /></MostFittingLayout>);
  await screen.findByText(t.notVerified);
  expect(document.querySelectorAll("main#main-content")).toHaveLength(1);
  expect(document.querySelector("main")?.tabIndex).toBe(-1);
  expect(runCalls()).toHaveLength(0);
});

describe("Not interested (#139)", () => {
  const RUNS = "/ai-search/runs";
  const hidePath = (id: string) => `/eligibility/opportunities/${id}/hide`;
  let hideAnswer: () => Response;

  function backend() {
    hideAnswer = () => new Response(null, { status: 204 });
    fetchMock.mockImplementation(async (input: string) => {
      const path = new URL(input).pathname;
      return path === RUNS ? json(200, ranked()) : hideAnswer();
    });
  }

  const sent = () => runCalls().map(([input, init]) => `${init.method} ${new URL(input).pathname}`);
  const stored = () => JSON.parse(sessionStorage.getItem(storagePrefix + student.id) ?? "null");

  it("moves the focus to the next card after Not interested, and says when every card is hidden", async () => {
    backend();
    render(<MostFittingPage />);
    const vision = await result(VISION);

    fireEvent.click(within(vision).getByRole("button", { name: t.notInterested }));
    await waitFor(() => expect(screen.queryByText(VISION)).toBeNull());
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("link", { name: NLP })));

    fireEvent.click(within(await result(NLP)).getByRole("button", { name: t.notInterested }));
    expect(await screen.findByText(t.allHiddenHere)).toBeTruthy();
    expect(screen.getByRole("link", { name: t.openHidden }).getAttribute("href")).toBe("/search#hidden");
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1, name: t.title })));
  });

  it("allows no hide while a run works, and no run while a hide works", async () => {
    backend();
    render(<MostFittingPage />);
    await result(VISION);
    const runAgain = () => screen.getByRole("button", { name: t.runAgain }) as HTMLButtonElement;
    const hideOf = async (title: string) =>
      within(await result(title)).getByRole("button", { name: t.notInterested }) as HTMLButtonElement;

    // The second run waits: the old cards stay, and they cannot be hidden.
    let answerRun: (response: Response) => void = () => {};
    fetchMock.mockImplementation((input: string) =>
      new URL(input).pathname === RUNS
        ? new Promise<Response>((resolve) => { answerRun = resolve; })
        : Promise.resolve(hideAnswer()));
    fireEvent.click(runAgain());
    await waitFor(() => expect(runAgain().disabled).toBe(true));
    expect((await hideOf(VISION)).disabled).toBe(true);
    fireEvent.click(await hideOf(VISION));
    expect(sent().filter((line) => line.includes("/hide"))).toHaveLength(0);
    answerRun(json(200, ranked()));
    await waitFor(() => expect(runAgain().disabled).toBe(false));

    // A hide waits: no run can start.
    let answerHide: (response: Response) => void = () => {};
    hideAnswer = () => new Response(null, { status: 204 });
    fetchMock.mockImplementation((input: string) =>
      new URL(input).pathname === RUNS
        ? Promise.resolve(json(200, ranked()))
        : new Promise<Response>((resolve) => { answerHide = resolve; }));
    const runsBefore = sent().filter((line) => line.endsWith(RUNS)).length;
    fireEvent.click(await hideOf(VISION));
    await waitFor(() => expect(runAgain().disabled).toBe(true));
    fireEvent.click(runAgain());
    expect(sent().filter((line) => line.endsWith(RUNS))).toHaveLength(runsBefore);
    answerHide(new Response(null, { status: 204 }));
    await waitFor(() => expect(screen.queryByText(VISION)).toBeNull());
    expect(runAgain().disabled).toBe(false);
  });

  it("removes the card with one hide request and no new run, also from the stored result", async () => {
    backend();
    render(<MostFittingPage />);
    const vision = await result(VISION);

    fireEvent.click(within(vision).getByRole("button", { name: t.notInterested }));
    await waitFor(() => expect(screen.queryByText(VISION)).toBeNull());
    expect(screen.getByText(NLP)).toBeTruthy();
    // One run from the open of the page, then the hide. No second run (FR-59).
    expect(sent()).toEqual([`POST ${RUNS}`, `POST ${hidePath("o0")}`]);
    const init = runCalls()[1][1] as RequestInit;
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer " + token);
    expect(stored().result.items.map((i: { opportunity: { title: string } }) => i.opportunity.title)).toEqual([NLP]);
  });

  it("keeps the card and shows an error when the hide request fails", async () => {
    backend();
    render(<MostFittingPage />);
    const vision = await result(VISION);
    hideAnswer = () => apiError(503, "not_configured");

    fireEvent.click(within(vision).getByRole("button", { name: t.notInterested }));
    expect(await screen.findByText(t.hideError)).toBeTruthy();
    expect(screen.getByText(VISION)).toBeTruthy();
    expect(stored().result.items).toHaveLength(2);
    expect(sent().filter((line) => line.endsWith(RUNS))).toHaveLength(1);
  });
});

describe("the runs left and the credit options (FR-59)", () => {
  const ALLOWANCE = "/credits/ai-allowance";
  const OPTIONS = { remaining_runs: 9, credit_balance: 10, extra_cv_adaptor_run_cost: 10, can_buy_extra_cv_adaptor_run: false };

  /** The run answers with `run`; the read of the allowance answers with `allowance()`. */
  function backend(run: Json, allowance: () => Response) {
    fetchMock.mockImplementation(async (input: string) =>
      String(input).endsWith(ALLOWANCE) ? allowance() : json(200, run),
    );
  }

  it("shows the runs left and the credit balance after a result, read with the session", async () => {
    backend(ranked(), () => json(200, OPTIONS));
    render(<MostFittingPage />);
    await result(VISION);

    const line = await screen.findByTestId("ai-allowance");
    expect(line.textContent).toContain(`${t.allowance.runsLeft} 9`);
    expect(line.textContent).toContain(`${t.allowance.credits} 10`);
    expect(line.textContent).not.toContain(t.allowance.extraRunCost);
    const [input, init] = fetchMock.mock.calls.find(([url]) => String(url).endsWith(ALLOWANCE))!;
    expect(String(input)).toBe("https://synapse.example" + ALLOWANCE);
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer " + token);
    expect(runCalls()).toHaveLength(1); // the line spends no run
  });

  it("shows the cost of an extra run when the monthly limit is reached", async () => {
    backend(outcome("limit_reached"), () => json(200, { ...OPTIONS, remaining_runs: 0, extra_cv_adaptor_run_cost: 7 }));
    render(<MostFittingPage />);
    expect(await screen.findByText(t.outcomes.limit_reached)).toBeTruthy();

    const line = await screen.findByTestId("ai-allowance");
    expect(line.textContent).toContain(`${t.allowance.runsLeft} 0`);
    expect(line.textContent).toContain(`${t.allowance.extraRunCost} 7`);
  });

  it.each([
    ["an error answer", () => apiError(503, "not_configured")],
    ["a body with other fields", () => json(200, { remaining_runs: "many" })],
  ])("keeps the result and shows no line for %s", async (_name, allowance) => {
    backend(ranked(), allowance);
    render(<MostFittingPage />);
    await result(VISION);

    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith(ALLOWANCE))).toBe(true),
    );
    expect(screen.queryByTestId("ai-allowance")).toBeNull();
    expect(screen.getByText(VISION)).toBeTruthy();
    expect(screen.queryByText(t.error)).toBeNull();
  });
});
