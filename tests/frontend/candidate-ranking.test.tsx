// WBS-8.4 candidate ranking panel (UC-11, UI-06, FR-43, NFR-25): the owner asks for the ranking
// of one opportunity and reads, for each candidate, the score and the evidence phrases next to
// the requirements. The panel decides nothing. Texts: i18n/resources/candidate-ranking.ts.
import { cleanup, fireEvent, render as renderBase, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CandidateRanking } from "@/components/candidate-ranking";
import { DEFAULT_LANGUAGE, LanguageProvider, useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/candidate-ranking";
import { apiFetch } from "@/lib/api";

// The panel calls through the signed-in session; here it goes straight to fetch, so the tests
// see the request. The options of the session (the time limit) are checked separately.
const sessionCalls: Array<[string, unknown]> = [];
vi.mock("@/components/auth-provider", async (original) => ({
  ...(await original<object>()),
  useAuth: () => ({
    request: (path: string, options?: { method?: string }) => {
      sessionCalls.push([path, options]);
      return apiFetch(path, { method: options?.method });
    },
  }),
}));

const t = texts[DEFAULT_LANGUAGE];

const REQUIREMENTS = [
  { id: "req-python", label: "Python" },
  { id: "req-english", label: "English B2" },
];
const NAMES = { "app-1": "Elif K.", "app-2": "Can T.", "app-3": "Deniz A." };

type Json = Record<string, unknown>;

function candidate(id: string, fields: Json = {}): Json {
  return {
    application_id: id,
    score: null,
    evidence: [],
    with_evidence: [],
    without_evidence: [],
    not_ranked: null,
    ...fields,
  };
}

const RANKED: Json = {
  outcome: "ok",
  mode: "llm",
  candidates: [
    candidate("app-2", {
      score: 90,
      evidence: [
        { requirement_id: "req-python", phrase: "Python, PyTorch" },
        { requirement_id: "general", phrase: "medical imaging" },
      ],
      with_evidence: ["req-python"],
      without_evidence: ["req-english"],
    }),
    candidate("app-1", { score: 40, evidence: [{ requirement_id: "general", phrase: "Java" }] }),
    candidate("app-3", { not_ranked: "no_summary" }),
  ],
};

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function apiError(status: number, code: string): Response {
  return json(status, { error: { code, message: "Developer text that the page must not show." } });
}

let fetchMock: ReturnType<typeof vi.fn>;

function answers(...responses: Array<() => Response | Promise<Response>>) {
  for (const response of responses) fetchMock.mockImplementationOnce(async () => response());
}

function render(ui: Parameters<typeof renderBase>[0]) {
  return renderBase(ui, { wrapper: LanguageProvider });
}

function panel() {
  return render(
    <CandidateRanking opportunityId="opp 1" requirements={REQUIREMENTS} applicantNames={NAMES} />,
  );
}

function rank() {
  fireEvent.click(screen.getByRole("button", { name: t.rank }));
}

beforeEach(() => {
  sessionCalls.length = 0;
  fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.test");
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("the ranking (US-26, FR-43)", () => {
  it("ranks only when the owner asks, and says that the owner decides", async () => {
    answers(() => json(200, RANKED));
    panel();
    expect(screen.getByText(t.advisory)).toBeTruthy();
    expect(fetchMock).not.toHaveBeenCalled();

    rank();
    await screen.findByText("Can T.");
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("http://api.test/opportunities/opp%201/candidate-ranking");
    expect((init as RequestInit).method).toBe("POST");
    // The signed-in session sends it, with the long time limit of the AI requests.
    expect(sessionCalls).toEqual([
      ["/opportunities/opp%201/candidate-ranking", { method: "POST", timeoutMs: 150_000 }],
    ]);
  });

  it("shows the candidates in the order of the server with score and evidence", async () => {
    answers(() => json(200, RANKED));
    panel();
    rank();
    const items = await screen.findAllByRole("listitem", { name: /Elif K\.|Can T\./ });
    expect(items.map((item) => item.getAttribute("aria-label"))).toEqual(["Can T.", "Elif K."]);

    const first = within(items[0]);
    expect(first.getByText("90")).toBeTruthy();
    expect(first.getByText(/Python, PyTorch/)).toBeTruthy();
    // The evidence is shown next to its requirement; "general" is another strength.
    expect(first.getByText("Python:")).toBeTruthy();
    expect(first.getByText(`${t.other}:`)).toBeTruthy();
    expect(first.getByText(t.noEvidence)).toBeTruthy();
    expect(first.getByText("English B2")).toBeTruthy();
  });

  it("lists the applications that are not ranked with their reason", async () => {
    answers(() => json(200, RANKED));
    panel();
    rank();
    const section = await screen.findByRole("region", { name: t.notRankedTitle });
    expect(within(section).getByText("Deniz A.")).toBeTruthy();
    expect(within(section).getByText(t.notRanked.no_summary)).toBeTruthy();
  });

  it("shows an application id when the page gives no name", async () => {
    answers(() => json(200, RANKED));
    render(<CandidateRanking opportunityId="opp-1" requirements={REQUIREMENTS} />);
    rank();
    expect(await screen.findByText("app-2")).toBeTruthy();
  });

  it("ranks again on request", async () => {
    answers(
      () => json(200, RANKED),
      () => json(200, RANKED),
    );
    panel();
    rank();
    await screen.findByText("Can T.");
    fireEvent.click(screen.getByRole("button", { name: t.rankAgain }));
    await screen.findByText("Can T.");
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("shows that it is working while it waits", async () => {
    let finish: (response: Response) => void = () => {};
    answers(() => new Promise<Response>((resolve) => (finish = resolve)));
    panel();
    rank();
    expect(await screen.findByText(t.loading)).toBeTruthy();
    finish(json(200, RANKED));
    await screen.findByText("Can T.");
    expect(screen.queryByText(t.loading)).toBeNull();
  });
});

describe("no AI ranking (UC-11 A1, E1)", () => {
  it("explains an unranked list after an AI failure and keeps the application order", async () => {
    answers(() =>
      json(200, {
        outcome: "ok",
        mode: "unranked",
        candidates: [
          candidate("app-1", { not_ranked: "ai_unavailable" }),
          candidate("app-3", { not_ranked: "no_summary" }),
          candidate("app-2", { not_ranked: "ai_unavailable" }),
        ],
      }),
    );
    panel();
    rank();
    expect(await screen.findByText(t.unrankedNote)).toBeTruthy();
    const names = screen.getAllByRole("listitem").map((item) => item.getAttribute("aria-label"));
    expect(names).toEqual(["Elif K.", "Deniz A.", "Can T."]);
    expect(screen.queryByText(t.score)).toBeNull();
  });

  it("explains a list without any CV summary", async () => {
    answers(() =>
      json(200, {
        outcome: "ok",
        mode: "nothing_to_rank",
        candidates: [candidate("app-1", { not_ranked: "no_summary" })],
      }),
    );
    panel();
    rank();
    expect(await screen.findByText(t.nothingToRank)).toBeTruthy();
  });

  it("says when there is no open application", async () => {
    answers(() => json(200, { outcome: "ok", mode: "nothing_to_rank", candidates: [] }));
    panel();
    rank();
    expect(await screen.findByText(t.noApplications)).toBeTruthy();
  });

  it("says when the feature is switched off", async () => {
    answers(() => json(200, { outcome: "switch_off", mode: null, candidates: [] }));
    panel();
    rank();
    expect(await screen.findByText(t.switchOff)).toBeTruthy();
  });
});

describe("errors", () => {
  it.each([
    [403, "not_owner", "notOwner"],
    [404, "opportunity_not_found", "notFound"],
    [403, "not_verified", "notVerified"],
    [401, "not_authenticated", "loginRequired"],
    [503, "not_configured", "notConfigured"],
    [500, "internal_error", "general"],
  ] as const)("shows the text for HTTP %i %s", async (status, code, key) => {
    answers(() => apiError(status, code));
    panel();
    rank();
    expect(await screen.findByText(t.errors[key])).toBeTruthy();
    expect(screen.queryByText("Developer text that the page must not show.")).toBeNull();
  });
});

describe("runtime language switching (NFR-16)", () => {
  it("shows the result in English after the switch without a new request", async () => {
    function English() {
      const { setLanguage } = useLanguage();
      return (
        <button type="button" onClick={() => setLanguage("en")}>
          EN
        </button>
      );
    }
    answers(() => json(200, RANKED));
    render(
      <>
        <English />
        <CandidateRanking opportunityId="opp-1" requirements={REQUIREMENTS} applicantNames={NAMES} />
      </>,
    );
    rank();
    await screen.findByText(texts.tr.notRankedTitle);
    fireEvent.click(screen.getByRole("button", { name: "EN" }));
    expect(screen.getByText(texts.en.notRankedTitle)).toBeTruthy();
    expect(screen.getByText(texts.en.advisory)).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
