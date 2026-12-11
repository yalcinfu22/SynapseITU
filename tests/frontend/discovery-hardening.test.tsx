import { decodeDiscoveryResult } from "@/lib/discovery";

const identity = vi.hoisted(() => ({
  userId: null as string | null,
}));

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
import {
  LanguageProvider,
  useLanguage,
} from "@/i18n/language-provider";
import {
  DiscoveryTransportProvider,
  type DiscoveryCapability,
} from "@/lib/discovery-transport";
import { ApiRequestError } from "@/lib/api";

vi.mock("@/lib/current-user", () => ({
  getCurrentUserId: () => identity.userId,
}));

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
      <DiscoveryTransportProvider capability={capability}>
        <LanguageControl />
        <MostFittingPage />
      </DiscoveryTransportProvider>
    </LanguageProvider>
  );
}

function setup(
  capability: DiscoveryCapability | null,
  strict = false,
) {
  const ui = application(capability);

  const view = render(
    strict ? <StrictMode>{ui}</StrictMode> : ui,
  );

  fireEvent.click(screen.getByRole("button", { name: "EN" }));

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
    "http://api.test/ai-search/runs",
  );
}

beforeEach(() => {
  mainFetch = vi.fn().mockImplementation(
    async () => json(mainResult),
  );

  vi.stubGlobal("fetch", mainFetch);
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.test");

  sessionStorage.clear();
  localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  sessionStorage.clear();
  localStorage.clear();
});


beforeEach(() => {
  identity.userId = null;
});

describe("Discovery hardening: bounded waiting", () => {
  it.each(["success", "failure"])(
    "times out and ignores late %s after an explicit retry",
    async (settlement) => {
      const pending = deferred<unknown>();
      const { capability, request } = transport();

      request.mockReturnValueOnce(pending.promise);

      setup(capability);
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
      name: "unexpected personal response field",
      input: result({
        student_id: "synthetic-private-owner",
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

      setup(capability);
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

      const view = setup(previous.capability);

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

    const view = setup(previous.capability);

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

    const view = setup(capability);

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

      setup(capability);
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

      const view = setup(previous.capability);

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

    setup(capability);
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
    identity.userId = "synthetic-student";

    const { capability } = transport();

    setup(capability);
    await screen.findByText(MAIN);

    const key = "synapseitu.most-fitting.synthetic-student";

    const original = sessionStorage.getItem(key);

    expect(original).not.toBeNull();
    expect(sessionStorage.length).toBe(1);

    search();

    await screen.findByText(DISCOVERY);

    expect(sessionStorage.getItem(key)).toBe(original);
    expect(sessionStorage.length).toBe(1);
    expect(localStorage.length).toBe(0);

    expectOneMainRun();
  });

  it("allows an explicit main rerun during pending Discovery", async () => {
    const pending = deferred<unknown>();
    const { capability, request } = transport();

    request.mockReturnValue(pending.promise);

    setup(capability);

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

    setup(capability);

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
