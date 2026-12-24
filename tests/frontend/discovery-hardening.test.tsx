// @vitest-environment-options {"url":"https://synapse.example"}

import { decodeDiscoveryResult } from "@/lib/discovery";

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


describe("Discovery hardening: bounded waiting", () => {
  it.each(["success", "failure"])(
    "times out and ignores late %s after an explicit retry",
    async (settlement) => {
      const pending = deferred<unknown>();
      const { capability, request } = transport();

      request.mockReturnValueOnce(pending.promise);

      await setup(capability);
      await screen.findByText(MAIN);

      vi.useFakeTimers({
        toFake: ["setTimeout", "clearTimeout"],
      });

      try {
        search();

        const signal = request.mock.calls[0][1].signal;

        await act(async () => {
          await vi.advanceTimersByTimeAsync(29_999);
        });

        expect(signal?.aborted).toBe(false);

        expect(
          region().getByText(
            "Searching discovery opportunities\u2026",
          ),
        ).toBeTruthy();

        await act(async () => {
          await vi.advanceTimersByTimeAsync(1);
        });

        expect(signal?.aborted).toBe(true);

        expect(
          region().getByRole("alert").textContent,
        ).toContain("Discovery is temporarily unavailable.");

        expect(request).toHaveBeenCalledTimes(1);
        expectOneMainRun();

        await act(async () => {
          fireEvent.click(
            region().getByRole("button", {
              name: "Retry discovery",
            }),
          );
        });

        expect(screen.getByText(DISCOVERY)).toBeTruthy();

        expect(request).toHaveBeenCalledTimes(2);

        expect(request.mock.calls[1][0]).toBe(
          "/discovery/search",
        );

        expect(
          request.mock.calls[1][1].signal,
        ).not.toBe(signal);

        await act(async () => {
          if (settlement === "success") {
            pending.resolve(result({
              items: [
                opportunity(
                  SECOND_ID,
                  "Retired request result",
                ),
              ],
            }));
          } else {
            pending.reject(
              new Error("private late failure marker"),
            );
          }
        });

        expect(
          screen.queryByText("Retired request result"),
        ).toBeNull();

        expect(
          screen.queryByText(/private late failure marker/),
        ).toBeNull();

        expect(screen.getByText(DISCOVERY)).toBeTruthy();
        expect(region().queryByRole("alert")).toBeNull();

        expect(request).toHaveBeenCalledTimes(2);
        expectOneMainRun();
      } finally {
        vi.useRealTimers();
      }
    },
  );
});

describe("Discovery hardening: exact response boundary", () => {
  it.each([
    "2026-02-30T12:00:00Z",
    "1900-02-29T12:00:00Z",
    "2026-12-11T24:00:00Z",
    "0000-01-01T12:00:00Z",
  ])("rejects impossible deadline %s", (deadline) => {
    expect(() =>
      decodeDiscoveryResult(result({
        items: [{
          ...opportunity(),
          deadline,
        }],
      })),
    ).toThrow("Invalid Discovery response.");
  });

  it.each([
    "2028-02-29T12:00:00Z",
    "2026-12-11T12:34:56.123456+03:00",
    "2026-12-11T12:34:56",
  ])("preserves valid deadline %s", (deadline) => {
    const decoded = decodeDiscoveryResult(result({
      items: [{
        ...opportunity(),
        deadline,
      }],
    }));

    expect(decoded.items[0].deadline).toBe(deadline);
  });

  it.each([
    {
      name: "duplicate opportunity IDs",
      input: result({
        items: [
          opportunity(),
          opportunity(ID, "Duplicate title"),
        ],
      }),
    },
    {
      name: "unpublished draft status",
      input: result({
        items: [opportunity(ID, DISCOVERY, "draft")],
      }),
    },
    {
      name: "missing required coverage flag",
      input: result({
        coverage_degraded: undefined,
      }),
    },
    {
      name: "successful result without matching mode",
      input: result({ mode: null }),
    },
    {
      name: "inactive result with degraded coverage",
      input: {
        ...inactive("switch_off"),
        coverage_degraded: true,
      },
    },
    {
      name: "empty result containing items",
      input: result({ outcome: "empty" }),
    },
    {
      name: "mismatched internal opportunity link",
      input: result({
        items: [{
          ...opportunity(),
          link: `/opportunities/${SECOND_ID}`,
        }],
      }),
    },
    {
      name: "nonboolean coverage flag",
      input: result({ coverage_degraded: "false" }),
    },
  ])("rejects $name", ({ input }) => {
    expect(() =>
      decodeDiscoveryResult(input),
    ).toThrow("Invalid Discovery response.");
  });

  it.each(["summary", "interests"])(
    "rejects more than ten returned items for %s",
    async (action) => {
      const { capability, request } = transport();

      const items = Array.from(
        { length: 11 },
        (_, index) => opportunity(
          "00000000-0000-4000-8000-" +
            String(index + 1).padStart(12, "0"),
          `Oversized result ${index + 1}`,
          "open",
        ),
      );

      request.mockResolvedValue(result({ items }));

      await setup(capability);
      await screen.findByText(MAIN);

      if (action === "summary") search();
      else interests();

      await act(async () => {});

      expect(
        region().getByRole("alert").textContent,
      ).toContain("Discovery is temporarily unavailable.");

      expect(
        region().queryByText("Oversized result 1"),
      ).toBeNull();

      expectOneMainRun();
    },
  );
});

describe("Discovery hardening: session retirement", () => {
  it.each(["withdrawal", "replacement"])(
    "discards completed results on capability %s",
    async (retirement) => {
      const previous = transport("old-generation");
      const next = transport("new-generation");

      const view = await setup(previous.capability);

      search();
      await screen.findByText(DISCOVERY);
      await screen.findByText(MAIN);

      view.rerender(application(
        retirement === "withdrawal"
          ? null
          : next.capability,
      ));

      expect(screen.queryByText(DISCOVERY)).toBeNull();

      expect(previous.request).toHaveBeenCalledTimes(1);
      expect(next.request).not.toHaveBeenCalled();

      if (retirement === "withdrawal") {
        expect(
          screen.queryByRole("region", { name: REGION }),
        ).toBeNull();
      } else {
        expect(
          region().getByRole("button", { name: SEARCH }),
        ).toBeTruthy();
      }

      expectOneMainRun();
    },
  );

  it("does not reveal a disabled section on language changes", async () => {
    const previous = transport("old-generation");
    const next = transport("new-generation");

    previous.request.mockResolvedValue(
      inactive("switch_off"),
    );

    const view = await setup(previous.capability);

    await screen.findByText(MAIN);

    search();

    await waitFor(() => {
      expect(
        screen.queryByRole("region", { name: REGION }),
      ).toBeNull();
    });

    fireEvent.click(
      screen.getByRole("button", { name: "TR" }),
    );

    expect(screen.queryByRole("region")).toBeNull();

    fireEvent.click(
      screen.getByRole("button", { name: "EN" }),
    );

    expect(screen.queryByRole("region")).toBeNull();

    view.rerender(application(next.capability));

    expect(
      region().getByRole("button", { name: SEARCH }),
    ).toBeTruthy();

    expect(previous.request).toHaveBeenCalledTimes(1);
    expect(next.request).not.toHaveBeenCalled();

    expectOneMainRun();
  });

  it("aborts pending work when the page unmounts", async () => {
    const pending = deferred<unknown>();
    const { capability, request } = transport();

    request.mockReturnValue(pending.promise);

    const view = await setup(capability);

    await screen.findByText(MAIN);

    search();

    const signal = request.mock.calls[0][1].signal;

    view.unmount();

    expect(signal?.aborted).toBe(true);

    await act(async () => {
      pending.resolve(result());
    });

    expect(screen.queryByText(DISCOVERY)).toBeNull();
    expect(request).toHaveBeenCalledTimes(1);

    expectOneMainRun();
  });
});

describe("Discovery hardening: keyboard focus", () => {
  it.each(["switch_off", "401", "403"])(
    "restores main-content focus when %s hides the section",
    async (scenario) => {
      const pending = deferred<unknown>();
      const { capability, request } = transport();

      request.mockReturnValue(pending.promise);

      await setup(capability);
      await screen.findByText(MAIN);

      const button = region().getByRole("button", {
        name: SEARCH,
      });

      button.focus();

      expect(document.activeElement).toBe(button);

      fireEvent.click(button);

      await act(async () => {
        if (scenario === "switch_off") {
          pending.resolve(inactive("switch_off"));
        } else {
          pending.reject(
            new ApiRequestError(
              Number(scenario),
              "synthetic_denial",
            ),
          );
        }
      });

      expect(
        screen.queryByRole("region", { name: REGION }),
      ).toBeNull();

      expect(document.activeElement).toBe(
        document.getElementById("main-content"),
      );

      expectOneMainRun();
    },
  );

  it.each(["withdrawal", "replacement"])(
    "restores focus from a retired result on %s",
    async (retirement) => {
      const previous = transport("old-generation");
      const next = transport("new-generation");

      const view = await setup(previous.capability);

      search();
      await screen.findByText(DISCOVERY);
      await screen.findByText(MAIN);

      const link = region().getByRole("link", {
        name: DISCOVERY,
      });

      link.focus();
      expect(document.activeElement).toBe(link);

      view.rerender(application(
        retirement === "withdrawal"
          ? null
          : next.capability,
      ));

      expect(screen.queryByText(DISCOVERY)).toBeNull();

      expect(document.activeElement).toBe(
        document.getElementById("main-content"),
      );

      expect(next.request).not.toHaveBeenCalled();
      expectOneMainRun();
    },
  );

  it("does not steal focus from outside Discovery", async () => {
    const { capability, request } = transport();

    request.mockResolvedValue(
      inactive("switch_off"),
    );

    await setup(capability);
    await screen.findByText(MAIN);

    const outside = screen.getByRole("button", {
      name: "EN",
    });

    outside.focus();

    search();

    await waitFor(() => {
      expect(
        screen.queryByRole("region", { name: REGION }),
      ).toBeNull();
    });

    expect(document.activeElement).toBe(outside);
    expectOneMainRun();
  });
});

describe("Discovery hardening: independent main-search lifecycle", () => {
  it("preserves the actual main-search session cache", async () => {

    const { capability } = transport();

    await setup(capability);
    await screen.findByText(MAIN);

    const key = "synapseitu.most-fitting.synthetic-student";

    const original = sessionStorage.getItem(key);

    expect(original).not.toBeNull();
    expect(sessionStorage.length).toBe(2);

    search();

    await screen.findByText(DISCOVERY);

    expect(sessionStorage.getItem(key)).toBe(original);
    expect(sessionStorage.length).toBe(2);
    expect(localStorage.length).toBe(1);

    expectOneMainRun();
  });

  it("allows an explicit main rerun during pending Discovery", async () => {
    const pending = deferred<unknown>();
    const { capability, request } = transport();

    request.mockReturnValue(pending.promise);

    await setup(capability);

    await screen.findByText(MAIN);

    search();

    fireEvent.click(
      screen.getByRole("button", { name: "Run again" }),
    );

    await waitFor(() => {
      expect(mainFetch).toHaveBeenCalledTimes(2);
    });

    await screen.findByText(MAIN);

    expect(request).toHaveBeenCalledTimes(1);

    expect(
      request.mock.calls[0][1].signal?.aborted,
    ).toBe(false);

    await act(async () => {
      pending.resolve(result());
    });

    await screen.findByText(DISCOVERY);

    const mainKeys = mainFetch.mock.calls.map(
      ([, init]) => JSON.parse(init.body).key,
    );

    expect(mainKeys[0]).not.toBe(mainKeys[1]);
    expect(mainFetch).toHaveBeenCalledTimes(2);
    expect(request).toHaveBeenCalledTimes(1);
  });

  it("localizes a network failure without retrying", async () => {
    const { capability, request } = transport();

    request.mockRejectedValue(
      new TypeError("private network failure marker"),
    );

    await setup(capability);

    await screen.findByText(MAIN);

    search();

    await screen.findByText(
      "Discovery is temporarily unavailable.",
    );

    fireEvent.click(
      screen.getByRole("button", { name: "TR" }),
    );

    expect(
      screen.getByText(
        "Ke\u015fif ge\u00e7ici olarak kullan\u0131lam\u0131yor.",
      ),
    ).toBeTruthy();

    expect(
      screen.queryByText(/private network failure marker/),
    ).toBeNull();

    expect(request).toHaveBeenCalledTimes(1);
    expectOneMainRun();
  });
});



describe("review136: forward-compatible response projection", () => {
  it("review136 discards additive root and item fields", () => {
    const decoded = decodeDiscoveryResult(result({
      future_version: 2,
      student_id: "synthetic-private-marker",
      items: [{
        ...opportunity(),
        score: 0.95,
        provider_metadata: {
          debug: "synthetic-private-marker",
        },
      }],
    }));

    expect(decoded).toEqual(result());
    expect(JSON.stringify(decoded)).not.toContain(
      "synthetic-private-marker",
    );
    expect(Object.hasOwn(decoded.items[0], "score")).toBe(false);
  });

  it("review136 still requires all recognized response fields", () => {
    const input = result();
    Reflect.deleteProperty(input, "coverage_degraded");

    expect(() => decodeDiscoveryResult(input)).toThrow(
      "Invalid Discovery response.",
    );
  });

  it("review136 renders only known fields without failing", async () => {
    const { capability, request } = transport();

    request.mockResolvedValue(result({
      future_metadata: "synthetic-private-marker",
      items: [{
        ...opportunity(),
        similarity_score: 0.98,
      }],
    }));

    await setup(capability);
    await screen.findByText(MAIN);

    search();

    await screen.findByText(DISCOVERY);

    expect(region().queryByRole("alert")).toBeNull();
    expect(screen.queryByText("synthetic-private-marker")).toBeNull();
    expect(request).toHaveBeenCalledTimes(1);
    expectOneMainRun();
  });
});


describe("review136: shared authorization lifecycle", () => {
  it("review136 retires Discovery after browser_session_changed", async () => {
    const { capability, request } = transport();

    await setup(capability);
    await screen.findByText(MAIN);

    search();
    await screen.findByText(DISCOVERY);

    request.mockRejectedValue(
      new ApiRequestError(409, "browser_session_changed"),
    );

    const button = region().getByRole("button", {
      name: INTERESTS,
    });

    button.focus();
    fireEvent.click(button);

    await waitFor(() => {
      expect(
        screen.queryByRole("region", { name: REGION }),
      ).toBeNull();
    });

    expect(screen.queryByText(DISCOVERY)).toBeNull();
    expect(screen.queryByText("Retry discovery")).toBeNull();

    expect(document.activeElement).toBe(
      document.getElementById("main-content"),
    );

    expect(request).toHaveBeenCalledTimes(2);
    expectOneMainRun();
  });

  it("review136 retires pending work on actual browser-session replacement", async () => {
    const pending = deferred<unknown>();
    const { capability, request } = transport();

    request.mockReturnValue(pending.promise);

    await setup(capability);
    await screen.findByText(MAIN);

    search();

    const signal = request.mock.calls[0][1].signal;

    await act(async () => {
      localStorage.setItem(
        authStorageKey,
        "b0000000-0000-4000-8000-000000000002:replacement",
      );
      window.dispatchEvent(new Event("storage"));
    });

    await screen.findByText("Log in to see this page.");

    expect(signal?.aborted).toBe(true);

    await act(async () => {
      pending.resolve(result());
    });

    expect(screen.queryByText(DISCOVERY)).toBeNull();
    expect(screen.queryByRole("region", { name: REGION })).toBeNull();
    expect(request).toHaveBeenCalledTimes(1);
    expectOneMainRun();
  });

  it.each([
    {
      name: "owner",
      changes: { role: "owner" },
      message: "This page is for students only.",
    },
    {
      name: "unverified student",
      changes: { verified: false },
      message: "Verify your e-mail address to use the AI search.",
    },
    {
      name: "suspended student",
      changes: { suspended: true },
      message: "This page is for students only.",
    },
  ])("review136 refuses $name even with a synthetic capability", async ({
    changes,
    message,
  }) => {
    currentIdentity = { ...student, ...changes };

    const { capability, request } = transport();

    render(application(capability));
    fireEvent.click(screen.getByRole("button", { name: "EN" }));

    await screen.findByText(message);

    expect(screen.queryByRole("region", { name: REGION })).toBeNull();
    expect(request).not.toHaveBeenCalled();
    expect(mainFetch).not.toHaveBeenCalled();
  });

  it("review136 refuses an anonymous visitor with a capability", async () => {
    sessionStorage.clear();
    localStorage.clear();

    const { capability, request } = transport();

    render(application(capability));
    fireEvent.click(screen.getByRole("button", { name: "EN" }));

    await screen.findByText("Log in to see this page.");

    expect(screen.queryByRole("region", { name: REGION })).toBeNull();
    expect(request).not.toHaveBeenCalled();
    expect(mainFetch).not.toHaveBeenCalled();
  });
});
