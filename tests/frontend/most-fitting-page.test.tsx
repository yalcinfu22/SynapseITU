// WBS-8.2 "Most fitting for me" page (UC-07, FR-38, FR-39, FR-59).
// Decisions: D-EP-5 (changed) with the conditions S1 and S2, C2, EP-3.
// The page is frontend/src/app/most-fitting/page.tsx; its texts are in texts.ts (TR and EN).
import { StrictMode } from "react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import MostFittingPage from "@/app/most-fitting/page";
import { LANG, texts } from "@/app/most-fitting/texts";

// The logged-in user of the browser. WBS-1.1 gives the real value; null means "not known".
const session = vi.hoisted(() => ({ userId: "user-a" as string | null }));
vi.mock("@/lib/current-user", () => ({ getCurrentUserId: () => session.userId }));

const t = texts[LANG];
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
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

/** Makes every request answer with `response` (a new copy for each request). */
function answer(response: () => Response | Promise<Response>) {
  fetchMock.mockImplementation(async () => response());
}

/** The key of each request that the page sent, after a check of the request itself. */
function sentKeys(): string[] {
  return fetchMock.mock.calls.map(([input, init]) => {
    expect(String(input)).toBe("http://api.test/ai-search/runs");
    expect(init.method).toBe("POST");
    expect(new Headers(init.headers).get("Content-Type")).toContain("application/json");
    const body = JSON.parse(init.body);
    expect(Object.keys(body)).toEqual(["key"]);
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
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.test");
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(START);
  window.sessionStorage.clear();
  session.userId = "user-a";
  arriveBy("navigate");
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("opening the page starts one run (FR-38, D-EP-5)", () => {
  it("sends one request with a new UUID key and shows a loading text", async () => {
    let finish: (response: Response) => void = () => {};
    answer(() => new Promise<Response>((resolve) => (finish = resolve)));
    render(<MostFittingPage />);
    expect(await screen.findByText(t.loading)).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(sentKeys()[0]).toMatch(UUID);

    finish(json(200, ranked()));
    await result(VISION);
    expect(screen.queryByText(t.loading)).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("sends only one request when React runs the effects twice (development mode)", async () => {
    answer(() => json(200, ranked()));
    render(
      <StrictMode>
        <MostFittingPage />
      </StrictMode>,
    );
    await result(VISION);
    expect(fetchMock).toHaveBeenCalledTimes(1);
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
  it("shows the results in the order of the answer, each with its reason", async () => {
    answer(() => json(200, ranked()));
    render(<MostFittingPage />);
    const first = await result(VISION);
    const second = await result(NLP);
    expect(first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(first.closest("ol")).toBeTruthy();
    expect(within(first).getByText(`Your skills fit ${VISION}.`)).toBeTruthy();
    expect(within(first).getByText("ITU", { exact: false })).toBeTruthy();
    expect(within(second).getByText(`Your skills fit ${NLP}.`)).toBeTruthy();
  });

  it("lists the missing plus requirements with their status", async () => {
    answer(() => json(200, ranked()));
    render(<MostFittingPage />);
    const first = await result(VISION);
    expect(within(first).getByText(t.missingPlus)).toBeTruthy();
    const notMet = within(first).getByText("medical imaging", { exact: false }).closest("li");
    expect(notMet?.textContent).toContain(t.status.not_met);
    const unknown = within(first).getByText("Docker", { exact: false }).closest("li");
    expect(unknown?.textContent).toContain(t.status.cannot_check);
  });

  it("shows no missing plus part for a result that misses nothing", async () => {
    answer(() => json(200, ranked()));
    render(<MostFittingPage />);
    expect(within(await result(NLP)).queryByText(t.missingPlus)).toBeNull();
  });

  it("shows no fallback text for an LLM ranking", async () => {
    answer(() => json(200, ranked()));
    render(<MostFittingPage />);
    await result(VISION);
    expect(screen.queryByText(t.fallbackNotice)).toBeNull();
    expect(screen.queryByText(t.modeNote.similarity)).toBeNull();
    expect(screen.queryByText(t.modeNote.full_text)).toBeNull();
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

  it("links to the filtered search when the eligible pool is empty", async () => {
    answer(() => json(200, outcome("empty_pool")));
    render(<MostFittingPage />);
    expect(await screen.findByText(t.outcomes.empty_pool)).toBeTruthy();
    expect(screen.getByRole("link", { name: t.openSearch }).getAttribute("href")).toBe("/search");
  });
});

describe("errors (NFR-19, EP-3)", () => {
  it.each([
    ["a server error", () => apiError(500, "internal_error")],
    ["a missing configuration", () => apiError(503, "not_configured")],
    ["a network failure", () => Promise.reject(new TypeError("Failed to fetch"))],
  ])("shows the unified error message for %s", async (_name, response) => {
    answer(response);
    render(<MostFittingPage />);
    expect(await screen.findByText(t.error)).toBeTruthy();
    expect(screen.queryByText(/Developer text/)).toBeNull();
  });

  it.each([
    [401, "not_authenticated", "loginRequired"],
    [403, "not_verified", "notVerified"],
    [403, "forbidden", "forbidden"],
  ] as const)("shows its own text for %i %s", async (status, code, key) => {
    answer(() => apiError(status, code));
    render(<MostFittingPage />);
    expect(await screen.findByText(t[key])).toBeTruthy();
    expect(screen.queryByText(t.error)).toBeNull();
  });

  it("sends a student without a profile to the profile page, not to the error text", async () => {
    answer(() => apiError(404, "profile_not_found"));
    render(<MostFittingPage />);
    expect(await screen.findByText(t.profileMissing)).toBeTruthy();
    expect(screen.getByRole("link", { name: t.completeProfile }).getAttribute("href")).toBe("/profile");
    expect(screen.queryByText(t.error)).toBeNull();
  });

  it("lets the student try again after an error", async () => {
    answer(() => apiError(500, "internal_error"));
    render(<MostFittingPage />);
    await screen.findByText(t.error);

    answer(() => json(200, ranked()));
    fireEvent.click(screen.getByRole("button", { name: t.runAgain }));
    await result(VISION);
    expect(screen.queryByText(t.error)).toBeNull();
    expect(new Set(sentKeys()).size).toBe(2);
  });
});

describe("the stored result (D-EP-5, S1, S2)", () => {
  it("shows the stored result after a reload and sends no request", async () => {
    await firstVisit();
    arriveBy("reload");
    answer(() => json(200, ranked("llm", [NLP])));
    render(<MostFittingPage />);
    await result(VISION);
    expect(within(await result(VISION)).getByText(t.missingPlus)).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("shows the stored result after a back or forward navigation", async () => {
    await firstVisit();
    arriveBy("back_forward");
    render(<MostFittingPage />);
    await result(VISION);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("keeps the mode of a stored fallback result", async () => {
    await firstVisit(ranked("similarity"));
    arriveBy("reload");
    render(<MostFittingPage />);
    expect(within(await result(VISION)).getByText(t.modeNote.similarity)).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("starts a new run when the student comes to the page by a link (S1)", async () => {
    await firstVisit();
    arriveBy("navigate");
    answer(() => json(200, ranked("llm", [NLP])));
    render(<MostFittingPage />);
    await result(NLP);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(screen.queryByText(VISION)).toBeNull();
  });

  it("starts a new run when the reload was on a different page (S1)", async () => {
    await firstVisit();
    arriveBy("reload", new URL("/search", window.location.href).href);
    answer(() => json(200, ranked("llm", [NLP])));
    render(<MostFittingPage />);
    await result(NLP);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("uses a stored result for 15 minutes at most (S1)", async () => {
    await firstVisit();
    arriveBy("reload");

    vi.setSystemTime(START.getTime() + 14 * MINUTE);
    render(<MostFittingPage />);
    await result(VISION);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    cleanup();

    vi.setSystemTime(START.getTime() + 16 * MINUTE);
    answer(() => json(200, ranked("llm", [NLP])));
    render(<MostFittingPage />);
    await result(NLP);
    expect(fetchMock).toHaveBeenCalledTimes(2);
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

  it("replaces the stored result after Run again", async () => {
    await firstVisit();
    arriveBy("reload");
    render(<MostFittingPage />);
    await result(VISION);

    answer(() => json(200, ranked("llm", [NLP])));
    fireEvent.click(screen.getByRole("button", { name: t.runAgain }));
    await result(NLP);
    cleanup();

    render(<MostFittingPage />);
    await result(NLP);
    expect(screen.queryByText(VISION)).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it.each(["switch_off", "no_cv_summary", "limit_reached", "empty_pool"] as const)(
    "does not store the outcome %s",
    async (name) => {
      answer(() => json(200, outcome(name)));
      render(<MostFittingPage />);
      await screen.findByText(t.outcomes[name]);
      expect(window.sessionStorage.length).toBe(0);
    },
  );

  it("does not store an error", async () => {
    answer(() => apiError(500, "internal_error"));
    render(<MostFittingPage />);
    await screen.findByText(t.error);
    expect(window.sessionStorage.length).toBe(0);
  });

  it("puts the user id in every storage key (S2)", async () => {
    await firstVisit();
    const keys = Object.keys(window.sessionStorage);
    expect(keys.length).toBeGreaterThan(0);
    for (const key of keys) expect(key).toContain("user-a");
  });

  it("never shows the stored result of another user (S2)", async () => {
    await firstVisit();
    session.userId = "user-b";
    arriveBy("reload");
    answer(() => json(200, ranked("llm", [NLP])));
    render(<MostFittingPage />);
    await result(NLP);
    expect(screen.queryByText(VISION)).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("stores nothing when the user id is not known (S2)", async () => {
    session.userId = null;
    await firstVisit();
    expect(window.sessionStorage.length).toBe(0);

    arriveBy("reload");
    render(<MostFittingPage />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
  });

  it("starts a new run when the stored entry is damaged", async () => {
    await firstVisit();
    for (const key of Object.keys(window.sessionStorage)) {
      window.sessionStorage.setItem(key, "{not json");
    }
    arriveBy("reload");
    answer(() => json(200, ranked("llm", [NLP])));
    render(<MostFittingPage />);
    await result(NLP);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});

describe("page texts (NFR-16)", () => {
  function keys(value: unknown, prefix = ""): string[] {
    if (typeof value !== "object" || value === null) return [prefix];
    return Object.entries(value).flatMap(([k, v]) => keys(v, prefix ? `${prefix}.${k}` : k));
  }

  it("has every text in Turkish and in English", () => {
    expect(keys(texts.tr).sort()).toEqual(keys(texts.en).sort());
    expect(keys(texts.tr).length).toBeGreaterThan(0);
  });

  it("has a text for every outcome, fallback mode and status of the API", () => {
    for (const language of [texts.tr, texts.en]) {
      expect(Object.keys(language.outcomes).sort()).toEqual([
        "empty_pool",
        "limit_reached",
        "no_cv_summary",
        "switch_off",
      ]);
      expect(Object.keys(language.modeNote).sort()).toEqual(["full_text", "similarity"]);
      expect(Object.keys(language.status).sort()).toEqual(["cannot_check", "not_met"]);
    }
  });
});
