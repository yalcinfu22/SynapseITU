// WBS-7.1 search page (UC-06, FR-35, FR-36): form, verdict badges, reasons and page states.
// The page is frontend/src/app/search/page.tsx; its texts are in texts.ts (TR and EN).
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import SearchPage from "@/app/search/page";
import { LANG, texts } from "@/app/search/texts";

const t = texts[LANG];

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
const OLD = item("old", "Summer school assistant", "not_eligible", { blockers: ["deadline_passed"] });
const NLP = item("nlp", "Turkish NLP intern", "cannot_check", {
  cannot_check: [
    requirement("r1", "language", { code: "tr", min: "C1" }, "cannot_check", "missing_profile_data"),
  ],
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

/** Makes every request answer with `response` (a new copy for each request). */
function answer(response: () => Response | Promise<Response>) {
  fetchMock.mockImplementation(async () => response());
}

function requests(): URL[] {
  return fetchMock.mock.calls.map(([input]) => new URL(String(input instanceof Request ? input.url : input)));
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
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.test");
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("search form", () => {
  it("has labelled fields and sends no request before the student searches", () => {
    render(<SearchPage />);
    expect(screen.getByLabelText(t.keywords)).toBeTruthy();
    expect(screen.getByLabelText(t.institution)).toBeTruthy();
    expect((screen.getByLabelText(t.eligibleOnly) as HTMLInputElement).type).toBe("checkbox");
    expect(screen.getByRole("button", { name: t.search })).toBeTruthy();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("sends the keywords and the filters to the eligibility endpoint", async () => {
    answer(() => json(200, { items: [VISION], hint: null }));
    render(<SearchPage />);
    search({ keywords: "segmentation", institution: "ITU" });
    await result(VISION.opportunity.title);

    const [url] = requests();
    expect(requests()).toHaveLength(1);
    expect(url.origin + url.pathname).toBe("http://api.test/eligibility/opportunities");
    expect(url.searchParams.get("q")).toBe("segmentation");
    expect(url.searchParams.get("institution")).toBe("ITU");
    expect(url.searchParams.get("eligible_only") ?? "false").toBe("false");
  });

  it("asks the server again when the student switches to eligible only", async () => {
    answer(() => json(200, { items: [VISION, MSC], hint: null }));
    render(<SearchPage />);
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
  beforeEach(() => {
    answer(() => json(200, { items: [VISION, MSC, OLD, NLP], hint: null }));
    render(<SearchPage />);
    search();
  });

  it("shows each result with its institution and one verdict badge", async () => {
    const vision = await result(VISION.opportunity.title);
    expect(within(vision).getByText("ITU", { exact: false })).toBeTruthy();
    expect(within(vision).getByText(t.verdict.eligible)).toBeTruthy();
    expect(within(await result(MSC.opportunity.title)).getByText(t.verdict.not_eligible)).toBeTruthy();
    expect(within(await result(NLP.opportunity.title)).getByText(t.verdict.cannot_check)).toBeTruthy();
  });

  it("shows one reason for each unmet requirement", async () => {
    const msc = await result(MSC.opportunity.title);
    expect(within(msc).getByText(t.reasons.degree_too_low, { exact: false })).toBeTruthy();
    const skill = within(msc).getByText(t.reasons.skill_missing, { exact: false });
    expect(skill.closest("li")?.textContent).toContain("MATLAB");
  });

  it("shows a passed deadline as the reason", async () => {
    const old = await result(OLD.opportunity.title);
    expect(within(old).getByText(t.blockers.deadline_passed, { exact: false })).toBeTruthy();
  });

  it("asks the student to complete the profile when a requirement cannot be checked", async () => {
    const nlp = await result(NLP.opportunity.title);
    expect(within(nlp).getByText(t.reasons.missing_profile_data, { exact: false })).toBeTruthy();
    const link = within(nlp).getByRole("link", { name: t.completeProfile });
    expect(link.getAttribute("href")).toBe("/profile");
  });

  it("shows no reason and no profile link for an eligible result", async () => {
    const vision = await result(VISION.opportunity.title);
    expect(within(vision).queryByRole("link", { name: t.completeProfile })).toBeNull();
    expect(within(vision).queryByText(t.verdict.not_eligible)).toBeNull();
  });
});

describe("page states", () => {
  it("shows a loading text while the request runs", async () => {
    let finish: (response: Response) => void = () => {};
    answer(() => new Promise<Response>((resolve) => (finish = resolve)));
    render(<SearchPage />);
    search();
    expect(await screen.findByText(t.loading)).toBeTruthy();

    finish(json(200, { items: [VISION], hint: null }));
    await result(VISION.opportunity.title);
    expect(screen.queryByText(t.loading)).toBeNull();
  });

  it("shows the hint to relax the filters when there is no result (A1)", async () => {
    answer(() => json(200, { items: [], hint: "relax_filters" }));
    render(<SearchPage />);
    search({ keywords: "astronomy" });
    expect(await screen.findByText(t.empty)).toBeTruthy();
  });

  it.each([
    ["a server error", () => apiError(500, "internal_error")],
    ["a missing configuration", () => apiError(503, "not_configured")],
    ["a network failure", () => Promise.reject(new TypeError("Failed to fetch"))],
  ])("shows the unified error message for %s (E1)", async (_name, response) => {
    answer(response);
    render(<SearchPage />);
    search();
    expect(await screen.findByText(t.error)).toBeTruthy();
    expect(screen.queryByText(/Developer text/)).toBeNull();
  });

  it("asks an anonymous visitor to log in", async () => {
    answer(() => apiError(401, "not_authenticated"));
    render(<SearchPage />);
    search();
    expect(await screen.findByText(t.loginRequired)).toBeTruthy();
    expect(screen.queryByText(t.error)).toBeNull();
  });

  it("sends a student without a profile to the profile page, not to the error text", async () => {
    answer(() => apiError(404, "profile_not_found"));
    render(<SearchPage />);
    search();
    expect(await screen.findByText(t.profileMissing)).toBeTruthy();
    expect(screen.getByRole("link", { name: t.completeProfile }).getAttribute("href")).toBe("/profile");
    expect(screen.queryByText(t.error)).toBeNull();
  });

  it("removes the old results when a new search fails", async () => {
    answer(() => json(200, { items: [VISION], hint: null }));
    render(<SearchPage />);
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

  it("has a text for every verdict, reason code and blocker of the API", () => {
    for (const language of [texts.tr, texts.en]) {
      expect(Object.keys(language.verdict).sort()).toEqual(["cannot_check", "eligible", "not_eligible"]);
      expect(Object.keys(language.blockers).sort()).toEqual(["deadline_passed", "not_open"]);
      expect(Object.keys(language.reasons).sort()).toEqual([
        "degree_too_low",
        "field_not_accepted",
        "grade_scale_differs",
        "grade_too_low",
        "language_too_low",
        "missing_profile_data",
        "skill_missing",
      ]);
    }
  });
});
