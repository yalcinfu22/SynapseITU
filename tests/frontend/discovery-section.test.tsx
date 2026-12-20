// @vitest-environment-options {"url":"https://synapse.example"}

import { StrictMode } from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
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

import MostFittingPage from "@/app/most-fitting/page";
import { AuthProvider } from "@/components/auth-provider";
import {
  LanguageProvider,
  useLanguage,
} from "@/i18n/language-provider";
import {
  DiscoveryTransportProvider,
  type DiscoveryCapability,
} from "@/lib/discovery-transport";
import { ApiRequestError } from "@/lib/api";


const ID = "00000000-0000-4000-8000-000000000001";
const SECOND_ID = "00000000-0000-4000-8000-000000000002";
const MAIN = "Synthetic main opportunity";
const DISCOVERY = "Synthetic discovery opportunity";
const REGION = "Also interesting";
const SEARCH = "Search with CV summary";
const INTERESTS = "Discover by interests";

const mainResult = {
  outcome: "ok",
  mode: "llm",
  items: [
    {
      opportunity: {
        id: "main-1",
        title: MAIN,
        institution: "Synthetic University",
        description: "Synthetic main result",
        deadline: null,
      },
      reason: "Synthetic ranking reason",
      missing_plus: [],
    },
  ],
};

function opportunity(
  id = ID,
  title = DISCOVERY,
  status = "closed",
) {
  return {
    opportunity_id: id,
    title,
    institution: "Synthetic University",
    status,
    deadline: null,
    link: `/opportunities/${id}`,
  };
}

function result(
  overrides: Record<string, unknown> = {},
) {
  return {
    outcome: "ok",
    mode: "similarity",
    coverage_degraded: false,
    items: [opportunity()],
    ...overrides,
  };
}

function inactive(outcome: string) {
  return result({
    outcome,
    mode: null,
    items: [],
  });
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;

  const promise = new Promise<T>((yes, no) => {
    resolve = yes;
    reject = no;
  });

  return { promise, resolve, reject };
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json",
    },
  });
}

function LanguageControl() {
  const { setLanguage } = useLanguage();

  return (
    <>
      <button type="button" onClick={() => setLanguage("en")}>
        EN
      </button>
      <button type="button" onClick={() => setLanguage("tr")}>
        TR
      </button>
    </>
  );
}

function application(
  capability: DiscoveryCapability | null,
) {
  return (
    <LanguageProvider>
      <AuthProvider>
        <DiscoveryTransportProvider capability={capability}>
          <LanguageControl />
          <MostFittingPage />
        </DiscoveryTransportProvider>
      </AuthProvider>
    </LanguageProvider>
  );
}

async function setup(
  capability: DiscoveryCapability | null,
  strict = false,
) {
  const ui = application(capability);

  const view = render(
    strict ? <StrictMode>{ui}</StrictMode> : ui,
  );

  fireEvent.click(screen.getByRole("button", { name: "EN" }));

  await waitFor(() => {
    expect(mainFetch).toHaveBeenCalledTimes(1);
  });

  return view;
}

function region() {
  return within(
    screen.getByRole("region", { name: REGION }),
  );
}

function search() {
  fireEvent.click(
    region().getByRole("button", { name: SEARCH }),
  );
}

function interests() {
  fireEvent.click(
    region().getByRole("button", { name: INTERESTS }),
  );
}

let mainFetch: ReturnType<typeof vi.fn>;
let allowanceFetch: ReturnType<typeof vi.fn>;

const authStorageKey = "synapseitu.browser-session.v1";
const authSessionId = "a0000000-0000-4000-8000-000000000001";
const student = {
  id: "synthetic-student",
  role: "student",
  verified: true,
  suspended: false,
};

let currentIdentity = { ...student };

function transport(sessionKey = "synthetic-session-a") {
  const request = vi
    .fn<DiscoveryCapability["request"]>()
    .mockResolvedValue(result());

  return {
    capability: { sessionKey, request },
    request,
  };
}

function expectOneMainRun() {
  expect(mainFetch).toHaveBeenCalledTimes(1);
  expect(String(mainFetch.mock.calls[0][0])).toBe(
    "https://synapse.example/ai-search/runs",
  );
}

beforeEach(() => {
  mainFetch = vi.fn().mockImplementation(
    async () => json(mainResult),
  );
  allowanceFetch = vi.fn().mockImplementation(
    async () => json({
      remaining_runs: 2,
      credit_balance: 10,
      extra_cv_adaptor_run_cost: 5,
    }),
  );

  currentIdentity = { ...student };

  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "https://synapse.example");
  vi.stubEnv("NEXT_PUBLIC_AUTH_LOCAL_DEVELOPMENT", "false");
  vi.stubEnv("NEXT_PUBLIC_AUTH_LOCAL_DEMO", "false");

  Object.defineProperty(window, "isSecureContext", {
    configurable: true,
    value: true,
  });

  let last: Promise<unknown> = Promise.resolve();

  Object.defineProperty(navigator, "locks", {
    configurable: true,
    value: {
      request: (_name: string, work: () => Promise<unknown>) => {
        const result = last.then(work);
        last = result.catch(() => {});
        return result;
      },
    },
  });

  sessionStorage.clear();
  localStorage.clear();

  sessionStorage.setItem(authStorageKey, authSessionId);
  localStorage.setItem(authStorageKey, authSessionId + ":synthetic");

  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const path = new URL(url).pathname;

    if (path === "/auth/sessions/refresh") {
      return json({
        token_type: "Bearer",
        access_token: "synthetic.header.signature",
        session_id: authSessionId,
      });
    }

    if (path === "/auth/sessions/me") {
      return json(currentIdentity);
    }

    if (path === "/auth/sessions/current") {
      return new Response(null, { status: 204 });
    }

    if (path === "/credits/ai-allowance") {
      expect(init?.method ?? "GET").toBe("GET");
      return allowanceFetch(url, init);
    }

    if (path === "/profiles/me") {
      expect(init?.method ?? "GET").toBe("GET");
      return json({ completeness: { percentage: 50, completed_sections: 2, total_sections: 4 } });
    }

    if (path === "/ai-search/runs") {
      expect(init?.method).toBe("POST");
      return mainFetch(url, init);
    }

    throw new Error(`Unexpected API request: ${url}`);
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  sessionStorage.clear();
  localStorage.clear();
});

describe("WBS-8.3 independent Discovery section", () => {
  it("keeps allowance reads separate from paid search runs and Discovery", async () => {
    const { capability, request } = transport();

    await setup(capability);
    await screen.findByText(MAIN);
    await screen.findByTestId("ai-allowance");

    expectOneMainRun();
    expect(allowanceFetch).toHaveBeenCalledTimes(1);

    search();
    await screen.findByText(DISCOVERY);

    expectOneMainRun();
    expect(allowanceFetch).toHaveBeenCalledTimes(1);
    expect(request).toHaveBeenCalledTimes(1);
  });

  it("is hidden without an authorized transport", async () => {
    await setup(null);

    await screen.findByText(MAIN);

    expect(
      screen.queryByRole("region", { name: REGION }),
    ).toBeNull();

    expectOneMainRun();
  });

  it("does not automatically start Discovery under StrictMode", async () => {
    const { capability, request } = transport();

    await setup(capability, true);

    await screen.findByText(MAIN);

    expect(region().getByRole("button", { name: SEARCH }))
      .toBeTruthy();

    expect(region().getByRole("button", { name: INTERESTS }))
      .toBeTruthy();

    expect(request).not.toHaveBeenCalled();
    expectOneMainRun();
  });

  it("uses the exact CV-summary request contract", async () => {
    const { capability, request } = transport();
    await setup(capability);

    search();

    await screen.findByText(DISCOVERY);

    expect(request).toHaveBeenCalledTimes(1);

    const [path, init] = request.mock.calls[0];

    expect(path).toBe("/discovery/search");
    expect(init.method).toBe("POST");
    expect(init.cache).toBe("no-store");

    expect(
      new Headers(init.headers).get("Content-Type"),
    ).toContain("application/json");

    expect(JSON.parse(String(init.body))).toEqual({ limit: 10 });
    expect(init.signal).toBeInstanceOf(AbortSignal);

    expectOneMainRun();
  });

  it("uses the interests endpoint without sending a body", async () => {
    const { capability, request } = transport();
    await setup(capability);

    interests();

    await screen.findByText(DISCOVERY);

    expect(request).toHaveBeenCalledTimes(1);

    const [path, init] = request.mock.calls[0];

    expect(path).toBe("/discovery/interests");
    expect(init.method).toBe("POST");
    expect(init.cache).toBe("no-store");
    expect(init.body).toBeUndefined();

    expectOneMainRun();
  });

  it("can finish Discovery while the main search is still pending", async () => {
    const main = deferred<Response>();
    mainFetch.mockReturnValue(main.promise);

    const { capability } = transport();
    await setup(capability);

    search();
    await screen.findByText(DISCOVERY);

    expect(
      screen.getByText("Ranking your opportunities...".replace("...", "\u2026")),
    ).toBeTruthy();

    await act(async () => {
      main.resolve(json(mainResult));
    });

    await screen.findByText(MAIN);
    expect(screen.getByText(DISCOVERY)).toBeTruthy();
    expectOneMainRun();
  });

  it("remains usable when the main search fails", async () => {
    mainFetch.mockImplementation(async () =>
      json({
        error: {
          code: "not_configured",
          message: "Synthetic failure",
        },
      }, 503),
    );

    const { capability } = transport();
    await setup(capability);

    await screen.findByText(
      "Something went wrong. Please try again.",
    );

    interests();

    await screen.findByText(DISCOVERY);
    expectOneMainRun();
  });

  it("renders closed and archived opportunities with internal source links", async () => {
    const { capability, request } = transport();

    request.mockResolvedValue(result({
      mode: "full_text",
      items: [
        opportunity(ID, "Closed opportunity", "closed"),
        opportunity(SECOND_ID, "Archived opportunity", "archived"),
      ],
    }));

    await setup(capability);
    search();

    await screen.findByText("Closed opportunity");

    expect(region().getByText("Closed", { exact: true }))
      .toBeTruthy();

    expect(region().getByText("Archived", { exact: true }))
      .toBeTruthy();

    expect(region().getByText("Keyword matching"))
      .toBeTruthy();

    expect(
      region().getByRole("link", { name: "Closed opportunity" })
        .getAttribute("href"),
    ).toBe(`/opportunities/${ID}`);

    expect(
      region().getByRole("link", { name: "Archived opportunity" })
        .getAttribute("href"),
    ).toBe(`/opportunities/${SECOND_ID}`);

    expectOneMainRun();
  });

  it.each([
    [
      "no_cv_summary",
      "No ready CV summary is available.",
    ],
    [
      "no_interests",
      "Add interests to your profile first.",
    ],
  ])("explains %s and links to the profile", async (outcome, message) => {
    const { capability, request } = transport();

    request.mockResolvedValue(inactive(outcome));

    await setup(capability);

    if (outcome === "no_interests") interests();
    else search();

    await screen.findByText(message);

    expect(
      region().getByRole("link", { name: "Open profile" })
        .getAttribute("href"),
    ).toBe("/profile");

    expectOneMainRun();
  });

  it("distinguishes no matches from unavailable service", async () => {
    const { capability, request } = transport();

    request.mockResolvedValue(result({
      outcome: "empty",
      items: [],
      mode: "full_text",
    }));

    await setup(capability);
    interests();

    await screen.findByText("No matching opportunities found.");

    expect(
      region().queryByRole("alert"),
    ).toBeNull();

    expect(region().getByText("Keyword matching")).toBeTruthy();
    expectOneMainRun();
  });

  it.each(["ok", "empty"])(
    "discloses degraded catalogue coverage for %s",
    async (outcome) => {
      const { capability, request } = transport();

      request.mockResolvedValue(result({
        outcome,
        coverage_degraded: true,
        items: outcome === "ok" ? [opportunity()] : [],
      }));

      await setup(capability);
      search();

      await screen.findByText(
        "Some opportunities could not be searched safely.",
      );

      expectOneMainRun();
    },
  );

  it("hides the section and clears old results on switch_off", async () => {
    const { capability, request } = transport();

    await setup(capability);
    search();
    await screen.findByText(DISCOVERY);

    request.mockResolvedValue(inactive("switch_off"));

    interests();

    await waitFor(() => {
      expect(
        screen.queryByRole("region", { name: REGION }),
      ).toBeNull();
    });

    expect(screen.queryByText(DISCOVERY)).toBeNull();
    expect(screen.getByText(MAIN)).toBeTruthy();
    expectOneMainRun();
  });

  it("sanitizes failures and retries only Discovery", async () => {
    const { capability, request } = transport();

    request.mockRejectedValueOnce(
      new ApiRequestError(
        503,
        "synthetic_private_internal_detail",
      ),
    );

    await setup(capability);
    search();

    await screen.findByText(
      "Discovery is temporarily unavailable.",
    );

    expect(
      screen.queryByText(/synthetic_private_internal_detail/),
    ).toBeNull();

    expect(screen.getByText(MAIN)).toBeTruthy();

    fireEvent.click(
      region().getByRole("button", { name: "Retry discovery" }),
    );

    await screen.findByText(DISCOVERY);

    expect(request).toHaveBeenCalledTimes(2);
    expect(request.mock.calls[1][0]).toBe("/discovery/search");
    expectOneMainRun();
  });

  it.each([401, 403])(
    "withdraws controls and results after HTTP %s",
    async (status) => {
      const { capability, request } = transport();

      await setup(capability);
      search();
      await screen.findByText(DISCOVERY);

      request.mockRejectedValue(
        new ApiRequestError(status, "forbidden"),
      );

      interests();

      await waitFor(() => {
        expect(
          screen.queryByRole("region", { name: REGION }),
        ).toBeNull();
      });

      expect(screen.queryByText(DISCOVERY)).toBeNull();
      expectOneMainRun();
    },
  );

  it("prevents duplicate and overlapping Discovery requests", async () => {
    const pending = deferred<unknown>();
    const { capability, request } = transport();

    request.mockReturnValue(pending.promise);

    await setup(capability);

    const button = region().getByRole("button", { name: SEARCH });

    fireEvent.click(button);
    fireEvent.click(button);

    expect(
      (button as HTMLButtonElement).disabled,
    ).toBe(true);

    expect(
      (
        region().getByRole("button", {
          name: INTERESTS,
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);

    expect(request).toHaveBeenCalledTimes(1);

    await act(async () => {
      pending.resolve(result());
    });

    await screen.findByText(DISCOVERY);
    expectOneMainRun();
  });

  it("ignores retired-session responses after capability replacement", async () => {
    const pending = deferred<unknown>();

    const old = transport("synthetic-session-a");
    const next = transport("synthetic-session-b");

    old.request.mockReturnValue(pending.promise);

    const view = await setup(old.capability);

    search();

    const signal = old.request.mock.calls[0][1].signal;

    view.rerender(application(next.capability));

    expect(signal?.aborted).toBe(true);

    await act(async () => {
      pending.resolve(result());
    });

    expect(screen.queryByText(DISCOVERY)).toBeNull();
    expect(next.request).not.toHaveBeenCalled();

    next.request.mockResolvedValue(result({
      items: [opportunity(SECOND_ID, "New session result")],
    }));

    interests();

    await screen.findByText("New session result");

    expect(screen.queryByText(DISCOVERY)).toBeNull();
    expectOneMainRun();
  });

  it("aborts pending Discovery when authorization is withdrawn", async () => {
    const pending = deferred<unknown>();
    const { capability, request } = transport();

    request.mockReturnValue(pending.promise);

    const view = await setup(capability);

    search();

    const signal = request.mock.calls[0][1].signal;

    view.rerender(application(null));

    expect(signal?.aborted).toBe(true);

    await act(async () => {
      pending.resolve(result());
    });

    expect(
      screen.queryByRole("region", { name: REGION }),
    ).toBeNull();

    expect(screen.queryByText(DISCOVERY)).toBeNull();
    expectOneMainRun();
  });

  it("translates existing Discovery results without new requests", async () => {
    const { capability, request } = transport();

    await setup(capability);
    search();

    await screen.findByText(DISCOVERY);

    expect(region().getByText("Semantic matching")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "TR" }));

    const translated = within(
      screen.getByRole("region", {
        name: "\u0130lginizi \u00e7ekebilecek di\u011fer f\u0131rsatlar",
      }),
    );

    expect(
      translated.getByText("Anlamsal e\u015fle\u015ftirme"),
    ).toBeTruthy();

    expect(
      translated.getByText("Kapal\u0131", { exact: true }),
    ).toBeTruthy();

    expect(translated.getByText(DISCOVERY)).toBeTruthy();

    expect(request).toHaveBeenCalledTimes(1);
    expectOneMainRun();
  });

  it("does not persist Discovery results in browser storage", async () => {
    const { capability } = transport();

    await setup(capability);
    await screen.findByText(MAIN);

    const beforeSession = { ...sessionStorage };
    const beforeLocal = { ...localStorage };

    search();

    await screen.findByText(DISCOVERY);

    expect({ ...sessionStorage }).toEqual(beforeSession);
    expect({ ...localStorage }).toEqual(beforeLocal);
    expect(JSON.stringify(beforeSession)).not.toContain(DISCOVERY);
    expect(JSON.stringify(beforeLocal)).not.toContain(DISCOVERY);
    expectOneMainRun();
  });

  it("rejects malformed successful responses", async () => {
    const { capability, request } = transport();

    request.mockResolvedValue(result({ items: [] }));

    await setup(capability);
    search();

    await screen.findByText(
      "Discovery is temporarily unavailable.",
    );

    expect(
      region().queryByText("No matching opportunities found."),
    ).toBeNull();

    expectOneMainRun();
  });

  it("rejects an unsafe or mismatched opportunity link", async () => {
    const { capability, request } = transport();

    request.mockResolvedValue(result({
      items: [{
        ...opportunity(),
        link: "https://unapproved.example.test",
      }],
    }));

    await setup(capability);
    search();

    await screen.findByText(
      "Discovery is temporarily unavailable.",
    );

    expect(region().queryByText(DISCOVERY)).toBeNull();
    expectOneMainRun();
  });
});
