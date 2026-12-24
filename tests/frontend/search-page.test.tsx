// @vitest-environment-options {"url":"https://synapse.example"}

// WBS-7.1 search page (UC-06, FR-35, FR-36): form, verdict badges, reasons and page states.
// Shared TR/EN language resources (WBS-14.4). The page reads with the browser session of
// WBS-1.1 (#46): the tests keep the real AuthProvider and session, and replace only fetch.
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
import SearchPage from "@/app/search/page";
import { AuthProvider, useAuth } from "@/components/auth-provider";
import {
  DEFAULT_LANGUAGE,
  LanguageProvider,
  useLanguage,
} from "@/i18n/language-provider";
import { texts as mostFittingTexts } from "@/i18n/resources/most-fitting";
import { texts as opportunityTexts } from "@/i18n/resources/opportunities";
import { texts } from "@/i18n/resources/search";
import { formatDateTime } from "@/lib/format-date";

function render(ui: Parameters<typeof renderBase>[0]) {
  return renderBase(ui, {
    wrapper: ({ children }) => (
      <LanguageProvider><AuthProvider>{children}</AuthProvider></LanguageProvider>
    ),
  });
}

const API = "https://synapse.example";
const sessionKey = "synapseitu.browser-session.v1";
const sessionId = "a0000000-0000-4000-8000-000000000001";
const token = "synthetic.header.signature";
const student = { id: "user-a", role: "student", verified: true, suspended: false };

const t = texts[DEFAULT_LANGUAGE];

type Json = Record<string, unknown>;

function requirement(id: string, ruleType: string, threshold: Json, status: string, reason: string) {
  return { requirement_id: id, rule_type: ruleType, threshold, status, reason };
}

function item(id: string, title: string, verdict: string, extra: Json = {}) {
  return {
    opportunity: { id, title, description: `About ${title}.`, institution: "ITU", deadline: "2026-12-31" },
    verdict,
    blockers: [],
    unmet: [],
    cannot_check: [],
    ...extra,
  };
}

const VISION = item("vision", "Medical image segmentation assistant", "eligible");
const MSC = item("msc", "MSc position in power systems", "not_eligible", {
  unmet: [
    requirement("r1", "degree_level", { min: "bachelor" }, "not_met", "degree_too_low"),
    requirement("r2", "skill", { skill: "MATLAB" }, "not_met", "skill_missing"),
  ],
});
const BROKEN = item("broken", "Robotics lab assistant", "cannot_check", {
  cannot_check: [
    requirement("r1", "language", { code: "en", min: "X9" }, "cannot_check", "invalid_requirement"),
  ],
});
const OLD = item("old", "Summer school assistant", "not_eligible", { blockers: ["deadline_passed"] });
const NLP = item("nlp", "Turkish NLP intern", "cannot_check", {
  cannot_check: [
    requirement("r1", "language", { code: "tr", min: "C1" }, "cannot_check", "missing_profile_data"),
  ],
});
// The profile page can take a grade, so the student can repair this one.
const THESIS = item("thesis", "Thesis student in control systems", "cannot_check", {
  cannot_check: [
    requirement("r1", "grade", { min: 3, scale: 4 }, "cannot_check", "missing_profile_data"),
  ],
});
const BOTH = item("both", "Exchange research assistant", "cannot_check", {
  cannot_check: [
    requirement("r1", "language", { code: "de", min: "B1" }, "cannot_check", "missing_profile_data"),
    requirement("r2", "grade", { min: 3, scale: 4 }, "cannot_check", "missing_profile_data"),
  ],
});
const GERMAN = item("german", "German-taught seminar tutor", "not_eligible", {
  unmet: [requirement("r1", "language", { code: "de", min: "B2" }, "not_met", "language_too_low")],
});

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
/** Says which refresh requests (counted from 1) answer 503. */
let refreshFails: (n: number) => boolean;
/** The 10-minute refresh of the AuthProvider, started by the test. */
let tick: () => void;

/** Makes every request answer with `response` (a new copy for each request). */
function answer(response: () => Response | Promise<Response>) {
  fetchMock.mockImplementation(async () => response());
}

function requests(): URL[] {
  return fetchMock.mock.calls.map(([input]) => new URL(String(input instanceof Request ? input.url : input)));
}

/** Renders the page and waits until the session check is done and the form is there. */
async function open(ui: Parameters<typeof renderBase>[0] = <SearchPage />) {
  render(ui);
  await screen.findByLabelText(t.keywords);
}

function search(fields: { keywords?: string; institution?: string } = {}) {
  if (fields.keywords !== undefined) {
    fireEvent.change(screen.getByLabelText(t.keywords), { target: { value: fields.keywords } });
  }
  if (fields.institution !== undefined) {
    fireEvent.change(screen.getByLabelText(t.institution), { target: { value: fields.institution } });
  }
  fireEvent.click(screen.getByRole("button", { name: t.search }));
}

/** The list entry of one result, found by its title. */
async function result(title: string): Promise<HTMLElement> {
  const heading = await screen.findByText(title);
  const entry = heading.closest("li");
  if (!entry) throw new Error(`"${title}" is not inside a list item`);
  return entry;
}

beforeEach(() => {
  fetchMock = vi.fn();
  identity = student;
  refreshCount = 0;
  refreshFails = () => false;
  const setIntervalOriginal = window.setInterval;
  vi.spyOn(window, "setInterval").mockImplementation((callback, delay, ...args) => {
    if (delay === 10 * 60_000) { tick = callback as () => void; return 123456; }
    return setIntervalOriginal(callback, delay, ...args);
  });
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", API);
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
  // The session requests answer here; every other request goes to fetchMock.
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const path = new URL(url).pathname;
    if (path === "/auth/sessions/me") return json(200, identity);
    if (path === "/auth/sessions/refresh") {
      if (refreshFails(++refreshCount)) return apiError(503, "auth_unavailable");
      return json(200, { token_type: "Bearer", access_token: token, session_id: sessionId });
    }
    if (path === "/auth/sessions/current") return new Response(null, { status: 204 });
    return fetchMock(url, init);
  });
  window.sessionStorage.clear();
  window.sessionStorage.setItem(sessionKey, sessionId);
  window.localStorage.setItem(sessionKey, sessionId + ":test");
});

afterEach(() => {
  cleanup();
  window.location.hash = "";
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("search form", () => {
  it("sends the keywords and the filters to the eligibility endpoint", async () => {
    answer(() => json(200, { items: [VISION], hint: null }));
    await open();
    search({ keywords: "segmentation", institution: "ITU" });
    await result(VISION.opportunity.title);

    const [url] = requests();
    expect(requests()).toHaveLength(1);
    expect(url.origin + url.pathname).toBe(`${API}/eligibility/opportunities`);
    // The request goes with the credential of the session and with no cookie.
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer " + token);
    expect(init.credentials).toBe("omit");
    expect(url.searchParams.get("q")).toBe("segmentation");
    expect(url.searchParams.get("institution")).toBe("ITU");
    expect(url.searchParams.get("eligible_only") ?? "false").toBe("false");
  });

  it("sends the detail filters that are chosen, and no empty one", async () => {
    const od = opportunityTexts[DEFAULT_LANGUAGE].details;
    answer(() => json(200, { items: [VISION], hint: null }));
    await open();
    fireEvent.click(screen.getByText(t.moreFilters));
    fireEvent.change(screen.getByLabelText(od.workTime), { target: { value: "part_time" } });
    fireEvent.change(screen.getByLabelText(od.locationType), { target: { value: "hybrid" } });
    fireEvent.change(screen.getByLabelText(t.institutionKind), { target: { value: "hospital" } });
    fireEvent.change(screen.getByLabelText(t.city), { target: { value: " Ankara " } });
    search();
    await result(VISION.opportunity.title);

    const [url] = requests();
    expect(url.searchParams.get("work_time")).toBe("part_time");
    expect(url.searchParams.get("location_type")).toBe("hybrid");
    expect(url.searchParams.get("institution_kind")).toBe("hospital");
    expect(url.searchParams.get("city")).toBe("Ankara");
    expect(url.searchParams.has("tag")).toBe(false);
  });

  it("shows the details of a result and marks one that fits the working-time preference", async () => {
    const o = opportunityTexts[DEFAULT_LANGUAGE];
    const details = { work_time: "flexible", location_type: "remote", tags: ["NLP", "Türkçe"], institution_kind: "university" };
    const FITS = item("fits", "Remote NLP assistant", "eligible");
    FITS.opportunity = { ...FITS.opportunity, ...details } as typeof FITS.opportunity;
    const OTHER = item("other", "Full-time lab engineer", "eligible");
    OTHER.opportunity = { ...OTHER.opportunity, work_time: "full_time" } as typeof OTHER.opportunity;
    answer(() => json(200, { items: [FITS, OTHER], hint: null, work_time_preference: "part_time" }));
    await open();
    search();

    const fits = await result("Remote NLP assistant");
    expect(within(fits).getByText(
      `${o.details.workTimes.flexible} · ${o.details.locationTypes.remote} · ${o.institution.kinds.university}`,
    )).toBeTruthy();
    expect(within(within(fits).getByRole("list", { name: o.details.tags })).getAllByRole("listitem")
      .map((li) => li.textContent)).toEqual(["NLP", "Türkçe"]);
    expect(within(fits).getByText(t.fitsWorkTime)).toBeTruthy();
    expect(within(await result("Full-time lab engineer")).queryByText(t.fitsWorkTime)).toBeNull();
  });

  it("asks the server again when the student switches to eligible only", async () => {
    answer(() => json(200, { items: [VISION, MSC], hint: null }));
    await open();
    search({ keywords: "position" });
    await result(MSC.opportunity.title);

    answer(() => json(200, { items: [VISION], hint: null }));
    fireEvent.click(screen.getByLabelText(t.eligibleOnly));
    await waitFor(() => expect(requests()).toHaveLength(2));

    const second = requests()[1];
    expect(second.searchParams.get("eligible_only")).toBe("true");
    expect(second.searchParams.get("q")).toBe("position");
    await waitFor(() => expect(screen.queryByText(MSC.opportunity.title)).toBeNull());
    expect(screen.getByText(VISION.opportunity.title)).toBeTruthy();
  });
});

describe("results", () => {
  beforeEach(async () => {
    answer(() => json(200, { items: [VISION, MSC, OLD, NLP, BROKEN, THESIS], hint: null }));
    await open();
    search();
  });

  it("shows each result with its institution and one verdict badge", async () => {
    const vision = await result(VISION.opportunity.title);
    expect(within(vision).getByText("ITU", { exact: false })).toBeTruthy();
    expect(within(vision).getByText(t.verdict.eligible)).toBeTruthy();
    expect(within(await result(MSC.opportunity.title)).getByText(t.verdict.not_eligible)).toBeTruthy();
    expect(within(await result(NLP.opportunity.title)).getByText(t.verdict.cannot_check)).toBeTruthy();
  });

  it("links each title to the opportunity's page, where the student applies (FR-30)", async () => {
    const vision = await result(VISION.opportunity.title);
    const link = within(vision).getByRole("link", { name: VISION.opportunity.title });
    expect(link.getAttribute("href")).toBe("/opportunities/vision");
  });

  it("shows one reason for each unmet requirement", async () => {
    const msc = await result(MSC.opportunity.title);
    expect(within(msc).getByText(t.reasons.degree_too_low, { exact: false })).toBeTruthy();
    const skill = within(msc).getByText(t.reasons.skill_missing, { exact: false });
    expect(skill.closest("li")?.textContent).toContain("MATLAB");
  });

  it("asks the student to complete the profile when a requirement cannot be checked", async () => {
    const thesis = await result(THESIS.opportunity.title);
    expect(within(thesis).getByText(t.reasons.missing_profile_data, { exact: false })).toBeTruthy();
    const link = within(thesis).getByRole("link", { name: t.completeProfile });
    expect(link.getAttribute("href")).toBe("/profile");

    // A fault in the opportunity data is not the student's task: a neutral text, no link.
    const broken = await result(BROKEN.opportunity.title);
    expect(within(broken).getByText(t.reasons.invalid_requirement, { exact: false })).toBeTruthy();
    expect(within(broken).queryByRole("link", { name: t.completeProfile })).toBeNull();
  });
});

// The profile has no field for languages, so the server cannot check a language requirement
// for any student. The page must not send the student to the profile page for it.
describe("a requirement that the profile has no field for (FR-36)", () => {
  beforeEach(async () => {
    answer(() => json(200, { items: [NLP, THESIS, BOTH, GERMAN], hint: null }));
    await open();
    search();
  });

  it("says that the profile has no field for it, with the value of the requirement", async () => {
    const nlp = await result(NLP.opportunity.title);
    const reason = within(nlp).getByText(t.noProfileField.reason, { exact: false });
    expect(reason.closest("li")?.textContent).toContain("TR C1");
    expect(within(nlp).queryByText(t.reasons.missing_profile_data, { exact: false })).toBeNull();
  });

  it("does not send the student to the profile page for it", async () => {
    const nlp = await result(NLP.opportunity.title);
    expect(within(nlp).queryByRole("link", { name: t.completeProfile })).toBeNull();
  });

  it("says what follows for the student", async () => {
    const nlp = await result(NLP.opportunity.title);
    expect(within(nlp).getByText(t.noProfileField.note)).toBeTruthy();
  });

  it("links to the board of this opportunity, where the student can ask the owner", async () => {
    const nlp = await result(NLP.opportunity.title);
    const link = within(nlp).getByRole("link", { name: t.noProfileField.ask });
    expect(link.getAttribute("href")).toBe("/boards?opportunity=nlp");
  });

  it("keeps the profile link, with no note, for data that the profile page can take", async () => {
    const thesis = await result(THESIS.opportunity.title);
    expect(within(thesis).getByText(t.reasons.missing_profile_data, { exact: false })).toBeTruthy();
    expect(within(thesis).getByRole("link", { name: t.completeProfile })).toBeTruthy();
    expect(within(thesis).queryByText(t.noProfileField.note)).toBeNull();
    expect(within(thesis).queryByRole("link", { name: t.noProfileField.ask })).toBeNull();
  });

  it("shows the profile link and the note when a result has both kinds", async () => {
    const both = await result(BOTH.opportunity.title);
    expect(within(both).getByText(t.noProfileField.reason, { exact: false })).toBeTruthy();
    expect(within(both).getByText(t.reasons.missing_profile_data, { exact: false })).toBeTruthy();
    expect(within(both).getByRole("link", { name: t.completeProfile })).toBeTruthy();
    expect(within(both).getAllByText(t.noProfileField.note)).toHaveLength(1);
    const ask = within(both).getByRole("link", { name: t.noProfileField.ask });
    expect(ask.getAttribute("href")).toBe("/boards?opportunity=both");
  });

  it("shows a language requirement that the server did check as a normal reason", async () => {
    const german = await result(GERMAN.opportunity.title);
    const reason = within(german).getByText(t.reasons.language_too_low, { exact: false });
    expect(reason.closest("li")?.textContent).toContain("DE B2");
    expect(within(german).queryByText(t.noProfileField.note)).toBeNull();
  });

  it.each(["tr", "en"] as const)(
    "names the two pages as the application names them (%s)",
    (language) => {
      const own = texts[language].noProfileField;
      expect(own.note).toContain(mostFittingTexts[language].title);
      expect(own.ask).toContain(opportunityTexts[language].boardLink);
    },
  );
});

// The server gives the instant of a deadline (`closes_at`). `deadline` is its calendar day in
// UTC, which is the day before for a deadline from 00:00 to 02:59 in Istanbul.
describe("the deadline in the time of the student", () => {
  const INSTANT = "2026-12-19T22:00:00Z"; // 20 December 01:00 in Istanbul
  const REACT = {
    ...item("react", "React assistant", "eligible"),
    opportunity: {
      id: "react", title: "React assistant", description: "d", institution: "ITU",
      deadline: "2026-12-19", closes_at: INSTANT,
    },
  };

  async function shown(zone: string): Promise<HTMLElement> {
    vi.stubEnv("TZ", zone);
    answer(() => json(200, { items: [REACT, VISION], hint: null }));
    await open();
    search();
    return result(REACT.opportunity.title);
  }

  it.each([
    ["Europe/Istanbul", "20 Aralık 2026 01:00"],
    ["UTC", "19 Aralık 2026 22:00"],
    ["America/New_York", "19 Aralık 2026 17:00"],
  ])("shows the day and the time of the instant in %s", async (zone, text) => {
    const react = await shown(zone);
    expect(within(react).getByText(text)).toBeTruthy();
  });

  it("does not show the UTC day to a student in Istanbul", async () => {
    const react = await shown("Europe/Istanbul");
    expect(within(react).queryByText("19 Aralık", { exact: false })).toBeNull();
  });

  it("marks the text with the instant, and shows it as the opportunity's page does", async () => {
    const react = await shown("Europe/Istanbul");
    const time = react.querySelector("time");
    expect(time?.getAttribute("datetime")).toBe(INSTANT);
    expect(time?.textContent).toBe(formatDateTime(INSTANT, DEFAULT_LANGUAGE));
  });

  it("shows the day as before when the answer has no instant", async () => {
    await shown("Europe/Istanbul");
    const vision = await result(VISION.opportunity.title);
    const time = vision.querySelector("time");
    expect(time?.textContent).toBe("31 Aralık 2026");
    expect(time?.getAttribute("datetime")).toBe("2026-12-31");
  });
});

describe("page states", () => {
  it("shows a loading text while the request runs", async () => {
    let finish: (response: Response) => void = () => {};
    answer(() => new Promise<Response>((resolve) => (finish = resolve)));
    await open();
    search();
    expect(await screen.findByText(t.loading)).toBeTruthy();

    finish(json(200, { items: [VISION], hint: null }));
    await result(VISION.opportunity.title);
    expect(screen.queryByText(t.loading)).toBeNull();
  });

  it("shows the hint to relax the filters when there is no result (A1)", async () => {
    answer(() => json(200, { items: [], hint: "relax_filters" }));
    await open();
    search({ keywords: "astronomy" });
    expect(await screen.findByText(t.empty)).toBeTruthy();
  });

  it.each([
    ["a server error", () => apiError(500, "internal_error")],
    ["a missing configuration", () => apiError(503, "not_configured")],
    ["a network failure", () => Promise.reject(new TypeError("Failed to fetch"))],
  ])("shows the unified error message for %s (E1)", async (_name, response) => {
    answer(response);
    await open();
    search();
    expect(await screen.findByText(t.error)).toBeTruthy();
    expect(screen.queryByText(/Developer text/)).toBeNull();
    expect(requests()).toHaveLength(1); // a failed read is not sent again
  });

  it("asks a visitor to log in, shows no form and sends no request", async () => {
    window.localStorage.removeItem(sessionKey); // no session in this browser
    render(<SearchPage />);
    expect(await screen.findByText(t.loginRequired)).toBeTruthy();
    expect(screen.getByRole("link").getAttribute("href")).toBe("/account");
    expect(screen.queryByLabelText(t.keywords)).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("sends a student without a profile to the profile page, not to the error text", async () => {
    answer(() => apiError(404, "profile_not_found"));
    await open();
    search();
    expect(await screen.findByText(t.profileMissing)).toBeTruthy();
    expect(screen.getByRole("link", { name: t.completeProfile }).getAttribute("href")).toBe("/profile");
    expect(screen.queryByText(t.error)).toBeNull();
  });

  it("removes the old results when a new search fails", async () => {
    answer(() => json(200, { items: [VISION], hint: null }));
    await open();
    search();
    await result(VISION.opportunity.title);

    answer(() => apiError(500, "internal_error"));
    search();
    expect(await screen.findByText(t.error)).toBeTruthy();
    expect(screen.queryByText(VISION.opportunity.title)).toBeNull();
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
});


describe("runtime language switching (WBS-14.4)", () => {
  it("translates search results without losing filters or sending another request", async () => {
    function LanguageControl() {
      const { setLanguage } = useLanguage();

      return (
        <button type="button" onClick={() => setLanguage("en")}>
          EN
        </button>
      );
    }

    answer(() =>
      json(200, {
        items: [VISION, MSC],
        hint: null,
      }),
    );

    await open(
      <>
        <LanguageControl />
        <SearchPage />
      </>,
    );

    search({
      keywords: "position",
      institution: "ITU",
    });

    await result(VISION.opportunity.title);

    expect(fetchMock).toHaveBeenCalledTimes(1);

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
      screen.getByText(texts.en.verdict.eligible),
    ).toBeTruthy();

    expect(
      screen.getByText(texts.en.reasons.skill_missing, {
        exact: false,
      }),
    ).toBeTruthy();

    expect(
      (screen.getByLabelText(texts.en.keywords) as HTMLInputElement).value,
    ).toBe("position");

    expect(
      (screen.getByLabelText(texts.en.institution) as HTMLInputElement).value,
    ).toBe("ITU");

    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("the browser session (WBS-1.1, #46)", () => {
  function Logout() {
    const { run } = useAuth();
    return <button onClick={() => void run((session) => session.logout())}>Sign out</button>;
  }

  /** Runs the 10-minute refresh of the provider and waits for its request. */
  async function backgroundRefresh() {
    const before = refreshCount;
    await act(async () => { tick(); });
    await waitFor(() => expect(refreshCount).toBe(before + 1));
  }

  it("does not send the search for a user who is not a student", async () => {
    // A 403 answer of a session read clears the identity, so the page must not ask.
    identity = { ...student, role: "owner" };
    render(<SearchPage />);
    expect(await screen.findByText(t.forbidden)).toBeTruthy();
    expect(screen.queryByLabelText(t.keywords)).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("lets a student who is not verified search (read-only access, FR-03)", async () => {
    identity = { ...student, verified: false };
    answer(() => json(200, { items: [VISION], hint: null }));
    await open();
    search();
    await result(VISION.opportunity.title);
  });

  it("refreshes once and reads again when the session has no credential", async () => {
    answer(() => json(200, { items: [VISION], hint: null }));
    await open();
    refreshFails = (n) => n === 2; // the 10-minute refresh fails: identity stays, credential goes
    await backgroundRefresh();
    expect(screen.getByLabelText(t.keywords)).toBeTruthy(); // the student is still logged in

    search();
    await result(VISION.opportunity.title);
    expect(refreshCount).toBe(3);
    expect(requests()).toHaveLength(1);
  });

  it("shows the error text when that refresh fails too, and the next search works", async () => {
    answer(() => json(200, { items: [VISION], hint: null }));
    await open();
    refreshFails = (n) => n === 2 || n === 3;
    await backgroundRefresh();

    search();
    expect(await screen.findByText(t.error)).toBeTruthy();
    expect(screen.queryByText(t.loginRequired)).toBeNull();
    expect(requests()).toHaveLength(0);

    search();
    await result(VISION.opportunity.title);
    expect(requests()).toHaveLength(1);
  });

  it("asks to log in when the server refuses the credential, after one more read only", async () => {
    answer(() => apiError(401, "not_authenticated"));
    await open();
    search();
    expect(await screen.findByText(t.loginRequired)).toBeTruthy();
    expect(screen.queryByText(t.error)).toBeNull();
    // The session reads once more after its own refresh. The page adds no third read.
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(requests()).toHaveLength(2);
  });

  it("removes the results when the student logs out", async () => {
    answer(() => json(200, { items: [VISION], hint: null }));
    await open(<><Logout /><SearchPage /></>);
    search();
    await result(VISION.opportunity.title);

    fireEvent.click(screen.getByText("Sign out"));
    expect(await screen.findByText(t.loginRequired)).toBeTruthy();
    expect(screen.queryByText(VISION.opportunity.title)).toBeNull();
  });
});

describe("hidden opportunities, read side (#139)", () => {
  const HIDDEN_LIST = "/eligibility/hidden-opportunities";
  const hiddenVision = { ...VISION, hidden: true };
  const mark = (entry: typeof VISION, at: string) => ({ opportunity: entry.opportunity, hidden_at: at });

  /** The search answers without hidden items, or with them when the request asks. */
  function backend(marks: Json[] = []) {
    fetchMock.mockImplementation(async (input: string) => {
      const url = new URL(input);
      if (url.pathname === HIDDEN_LIST) return json(200, { items: marks });
      const all = url.searchParams.get("include_hidden") === "true";
      return json(200, { items: all ? [hiddenVision, MSC] : [MSC], hint: null });
    });
  }

  it("shows a hidden opportunity only with Show hidden, with a Hidden label", async () => {
    backend();
    await open();
    search();
    await result(MSC.opportunity.title);
    expect(screen.queryByText(VISION.opportunity.title)).toBeNull();
    expect(requests()[0].searchParams.get("include_hidden") ?? "false").toBe("false");

    fireEvent.click(screen.getByLabelText(t.showHidden));
    const vision = await result(VISION.opportunity.title);
    expect(requests()).toHaveLength(2);
    expect(requests()[1].searchParams.get("include_hidden")).toBe("true");
    expect(within(vision).getByText(t.hidden)).toBeTruthy();
    expect(within(await result(MSC.opportunity.title)).queryByText(t.hidden)).toBeNull();
  });

  it("reads the hidden list only when the student opens the section", async () => {
    backend([mark(NLP, "2026-12-11T09:00:00Z"), mark(VISION, "2026-12-10T09:00:00Z")]);
    await open();
    expect(requests()).toHaveLength(0);

    fireEvent.click(screen.getByRole("button", { name: t.hiddenTitle }));
    const section = (await screen.findByText(NLP.opportunity.title)).closest("section")!;
    expect(requests().map((url) => url.pathname)).toEqual([HIDDEN_LIST]);
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer " + token);
    // The order is the order of the server: newest first.
    const titles = within(section).getAllByRole("listitem").map((li) => li.textContent ?? "");
    expect(titles[0]).toContain(NLP.opportunity.title);
    expect(titles[1]).toContain(VISION.opportunity.title);
  });

  it("opens the section by itself for a link to #hidden and says when nothing is hidden", async () => {
    backend([]);
    window.location.hash = "#hidden";
    await open();
    expect(await screen.findByText(t.hiddenEmpty)).toBeTruthy();
    expect(requests().map((url) => url.pathname)).toEqual([HIDDEN_LIST]);
  });
});

describe("hide and show again (#139)", () => {
  const HIDDEN_LIST = "/eligibility/hidden-opportunities";
  let marks: Set<string>;
  let writeFails: boolean;

  /** A small server: the search and the list follow the marks; hide and show change them. */
  function backend(initial: string[] = []) {
    marks = new Set(initial);
    writeFails = false;
    const all = [VISION, MSC];
    fetchMock.mockImplementation(async (input: string, init: RequestInit = {}) => {
      const url = new URL(input);
      const action = /^\/eligibility\/opportunities\/([^/]+)\/(hide|show)$/.exec(url.pathname);
      if (action) {
        expect(init.method).toBe("POST");
        expect(new Headers(init.headers).get("Authorization")).toBe("Bearer " + token);
        expect(init.credentials).toBe("omit");
        if (writeFails) return apiError(503, "not_configured");
        if (action[2] === "hide") marks.add(action[1]);
        else marks.delete(action[1]);
        return new Response(null, { status: 204 });
      }
      if (url.pathname === HIDDEN_LIST) {
        const items = all
          .filter((entry) => marks.has(entry.opportunity.id))
          .map((entry) => ({ opportunity: entry.opportunity, hidden_at: "2026-12-10T09:00:00Z" }));
        return json(200, { items });
      }
      const withHidden = url.searchParams.get("include_hidden") === "true";
      const items = all
        .filter((entry) => withHidden || !marks.has(entry.opportunity.id))
        .map((entry) => ({ ...entry, hidden: marks.has(entry.opportunity.id) }));
      return json(200, { items, hint: null });
    });
  }

  const paths = () => requests().map((url) => url.pathname);

  it("moves the focus to the next result after Not interested, and to the heading when none is left", async () => {
    backend();
    await open();
    search();
    const vision = await result(VISION.opportunity.title);

    fireEvent.click(within(vision).getByRole("button", { name: t.notInterested }));
    await waitFor(() => expect(screen.queryByText(VISION.opportunity.title)).toBeNull());
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("link", { name: MSC.opportunity.title })));

    const msc = await result(MSC.opportunity.title);
    fireEvent.click(within(msc).getByRole("button", { name: t.notInterested }));
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1, name: t.title })));
  });

  it("hides a result with Not interested and brings it back with Show again", async () => {
    backend();
    await open();
    search();
    const vision = await result(VISION.opportunity.title);

    fireEvent.click(within(vision).getByRole("button", { name: t.notInterested }));
    await waitFor(() => expect(screen.queryByText(VISION.opportunity.title)).toBeNull());
    expect(screen.getByText(MSC.opportunity.title)).toBeTruthy();
    expect(paths()).toEqual(["/eligibility/opportunities", "/eligibility/opportunities/vision/hide"]);

    fireEvent.click(screen.getByLabelText(t.showHidden));
    const hidden = await result(VISION.opportunity.title);
    expect(within(hidden).getByText(t.hidden)).toBeTruthy();
    fireEvent.click(within(hidden).getByRole("button", { name: t.showAgain }));
    await waitFor(() => expect(within(hidden).queryByText(t.hidden)).toBeNull());
    expect(within(hidden).getByRole("button", { name: t.notInterested })).toBeTruthy();
    expect(paths().at(-1)).toBe("/eligibility/opportunities/vision/show");
    expect(marks.size).toBe(0);
  });

  it("keeps the result and shows an error when the hide request fails", async () => {
    backend();
    await open();
    search();
    const vision = await result(VISION.opportunity.title);
    writeFails = true;

    fireEvent.click(within(vision).getByRole("button", { name: t.notInterested }));
    expect(await screen.findByText(t.hideError)).toBeTruthy();
    expect(screen.getByText(VISION.opportunity.title)).toBeTruthy();
    expect(screen.getByLabelText(t.keywords)).toBeTruthy(); // still logged in
  });

  it("gives no hide button to a student who is not verified", async () => {
    identity = { ...student, verified: false };
    backend();
    await open();
    search();
    const vision = await result(VISION.opportunity.title);
    expect(within(vision).queryByRole("button", { name: t.notInterested })).toBeNull();
  });

  it("brings a shown opportunity back without Show hidden, and drops a late answer of an older search", async () => {
    backend(["vision"]);
    await open();
    search();
    await result(MSC.opportunity.title);
    const vision = () => screen.queryByRole("link", { name: VISION.opportunity.title });
    const searches = () => paths().filter((path) => path === "/eligibility/opportunities").length;
    expect(vision()).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: t.hiddenTitle }));
    const panel = screen.getByRole("region", { name: t.hiddenTitle });

    // "Show again" in the panel sends the last search again, and the opportunity is back.
    fireEvent.click(await within(panel).findByRole("button", { name: t.showAgain }));
    await waitFor(() => expect(vision()).toBeTruthy());
    expect(searches()).toBe(2);

    // Hide it again. From here the answers of the searches wait.
    fireEvent.click(within(vision()!.closest("li")!).getByRole("button", { name: t.notInterested }));
    const showAgain = await within(panel).findByRole("button", { name: t.showAgain });
    const server = fetchMock.getMockImplementation()!;
    const waiting: ((response: Response) => void)[] = [];
    fetchMock.mockImplementation((input: string, init?: RequestInit) =>
      new URL(input).pathname === "/eligibility/opportunities"
        ? new Promise<Response>((resolve) => { waiting.push(resolve); })
        : server(input, init));
    fireEvent.click(showAgain);
    await waitFor(() => expect(waiting).toHaveLength(1));

    // A newer search starts. The answer of the older one comes now and is not shown.
    search({ keywords: "vision" });
    await act(async () => { waiting[0](json(200, { items: [MSC], hint: null })); });
    await waitFor(() => expect(waiting).toHaveLength(2));
    expect(screen.queryByRole("link", { name: MSC.opportunity.title })).toBeNull();
    await act(async () => { waiting[1](json(200, { items: [VISION], hint: null })); });
    await waitFor(() => expect(vision()).toBeTruthy());
    expect(screen.queryByRole("link", { name: MSC.opportunity.title })).toBeNull();
  });

  it("removes an entry from the hidden list with Show again", async () => {
    backend(["vision", "msc"]);
    await open();
    fireEvent.click(screen.getByRole("button", { name: t.hiddenTitle }));
    const entry = (await screen.findByText(VISION.opportunity.title)).closest("li")!;

    fireEvent.click(within(entry).getByRole("button", { name: t.showAgain }));
    await waitFor(() => expect(screen.queryByText(VISION.opportunity.title)).toBeNull());
    expect(screen.getByText(MSC.opportunity.title)).toBeTruthy();
    expect(paths()).toEqual([HIDDEN_LIST, "/eligibility/opportunities/vision/show"]);
  });
});
