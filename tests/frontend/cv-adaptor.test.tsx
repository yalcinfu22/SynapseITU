import { ApiRequestError } from "@/lib/api";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { CvAdaptorPanel } from "@/components/cv-adaptor-panel";
import { LanguageProvider } from "@/i18n/language-provider";
import type { Opportunity } from "@/lib/opportunities";

const auth = vi.hoisted(() => ({
  user: {
    id: "student-1",
    role: "student",
    verified: true,
    suspended: false,
    sessionGeneration: 1,
  },
  request: vi.fn(),
  download: vi.fn(),
}));

vi.mock("@/components/auth-provider", () => ({
  useAuth: () => ({
    ...auth,
    ready: true,
    run: async (operation: (session: {
      downloadCvAdaptation: typeof auth.download;
    }) => Promise<void>) => {
      await operation({ downloadCvAdaptation: auth.download });
    },
    isCurrentIdentity: (id: string, generation: number) =>
      auth.user.id === id && auth.user.sessionGeneration === generation,
  }),
}));

const opportunity: Opportunity = {
  id: "opp-1",
  owner_id: "owner-1",
  institution_id: "itu",
  title: "Research assistant",
  description: "Python development",
  deadline: "2027-01-01",
  status: "open",
  requirements: [{
    id: "python",
    rule_type: "skill",
    threshold: { skill: "Python" },
    must_have: true,
    weight: 1,
  }],
  published_at: "2026-12-01",
  created_at: "2026-12-01",
  updated_at: "2026-12-01",
};

const record = {
  id: "adaptation-1",
  opportunity_id: opportunity.id,
  cv_document_id: "cv-1",
  assessments: [{
    requirement_id: "python",
    status: "met",
    evidence_ids: ["ev-1"],
  }],
  suggestions: [{
    id: 0,
    kind: "highlight",
    evidence_ids: ["ev-1"],
    decision: "pending",
    replacement: null,
  }],
  evidence: { "ev-1": "Skills: Python" },
};

function page(language: "en" | "tr" = "en") {
  return (
    <LanguageProvider initialLanguage={language}>
      <CvAdaptorPanel opportunity={opportunity} />
    </LanguageProvider>
  );
}

beforeEach(() => {
  auth.user = {
    id: "student-1",
    role: "student",
    verified: true,
    suspended: false,
    sessionGeneration: 1,
  };

  auth.request.mockReset();
  auth.download.mockReset();
});

afterEach(cleanup);

async function ordinary() {
  auth.request.mockResolvedValueOnce({
    outcome: "ready_ordinary",
    remaining_runs: 1,
    credit_balance: 0,
    extra_run_cost: null,
  });

  fireEvent.click(screen.getByRole("button", { name: "Check availability" }));
  return screen.findByRole("button", { name: "Generate adaptation" });
}

async function generated() {
  const button = await ordinary();
  auth.request.mockResolvedValueOnce(record);
  fireEvent.click(button);
  await screen.findByText("Requirement assessments");
}

it("does not generate automatically and sends one explicit run", async () => {
  render(page());
  expect(auth.request).not.toHaveBeenCalled();

  await generated();

  expect(auth.request).toHaveBeenCalledTimes(2);

  const preflight = auth.request.mock.calls[0][1].body;
  const run = auth.request.mock.calls[1][1].body;

  expect(run).toEqual(preflight);
  expect(run.opportunity_id).toBe("opp-1");
  expect(run.confirmed_cost).toBeUndefined();
  expect(screen.getAllByText("Skills: Python")).toHaveLength(2);
});

it("requires explicit confirmation of the exact paid price", async () => {
  auth.request.mockResolvedValueOnce({
    outcome: "confirmation_required",
    remaining_runs: 0,
    credit_balance: 20,
    extra_run_cost: 10,
  });

  render(page());
  fireEvent.click(screen.getByRole("button", { name: "Check availability" }));

  const confirm = await screen.findByRole("button", {
    name: "Confirm 10 credits and generate",
  });

  expect(screen.getByText("This extra run costs 10 credits.")).toBeTruthy();
  expect(screen.getByText("Current balance: 20 credits.")).toBeTruthy();
  expect(auth.request).toHaveBeenCalledTimes(1);

  auth.request.mockResolvedValueOnce(record);
  // The authoritative balance can differ from the old quote minus the cost.
  auth.request.mockResolvedValueOnce({ credit_balance: 7 });
  fireEvent.click(confirm);

  await screen.findByText("Balance after the run: 7 credits.");
  expect(screen.getByText("Requirement assessments")).toBeTruthy();
  expect(auth.request.mock.calls[1][1].body.confirmed_cost).toBe(10);
  expect(auth.request.mock.calls[2]).toEqual(["/credits/ai-allowance"]);
  expect(auth.request).toHaveBeenCalledTimes(3);
});

it.each([
  ["en", "Check availability", "This extra run costs 10 credits.", "Current balance: 4 credits.", "Confirm 10 credits and generate"],
  ["tr", "Uygunluğu kontrol et", "Bu ek kullanım 10 kredi tutar.", "Mevcut bakiye: 4 kredi.", "10 krediyi onayla ve oluştur"],
] as const)("shows cost and balance with insufficient credits in %s without a generation action", async (language, check, cost, balance, confirm) => {
  auth.request.mockResolvedValueOnce({
    outcome: "insufficient_credits",
    remaining_runs: 0,
    credit_balance: 4,
    extra_run_cost: 10,
  });

  render(page(language));
  fireEvent.click(screen.getByRole("button", { name: check }));
  await screen.findByText(cost);
  expect(screen.getByText(balance)).toBeTruthy();
  expect(screen.queryByRole("button", { name: confirm })).toBeNull();
  expect(auth.request).toHaveBeenCalledTimes(1);
});

it("keeps a successful adaptation if the balance refresh fails without replaying the paid run", async () => {
  auth.request.mockResolvedValueOnce({
    outcome: "confirmation_required",
    remaining_runs: 0,
    credit_balance: 20,
    extra_run_cost: 10,
  });
  render(page());
  fireEvent.click(screen.getByRole("button", { name: "Check availability" }));
  const confirm = await screen.findByRole("button", { name: "Confirm 10 credits and generate" });
  auth.request.mockResolvedValueOnce(record);
  auth.request.mockRejectedValueOnce(new TypeError("Network connection lost"));
  fireEvent.click(confirm);

  await screen.findByText("The adaptation is ready, but the balance could not be refreshed. Check availability again for the current balance.");
  expect(screen.getByText("Requirement assessments")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Retry the same request" })).toBeNull();
  expect(auth.request.mock.calls[2]).toEqual(["/credits/ai-allowance"]);
  expect(auth.request).toHaveBeenCalledTimes(3);
});

it("does not generate when the student has no CV", async () => {
  auth.request.mockResolvedValueOnce({
    outcome: "no_cv",
    remaining_runs: null,
    credit_balance: null,
    extra_run_cost: null,
  });

  render(page());
  fireEvent.click(screen.getByRole("button", { name: "Check availability" }));

  await screen.findByText("Upload a CV before continuing.");
  expect(screen.queryByRole("button", { name: "Generate adaptation" })).toBeNull();
  expect(auth.request).toHaveBeenCalledTimes(1);
});

it("retries an uncertain run using the same idempotency key", async () => {
  render(page());

  const button = await ordinary();
  auth.request.mockRejectedValueOnce(new TypeError("Network connection lost"));
  fireEvent.click(button);

  const retry = await screen.findByRole("button", {
    name: "Retry the same request",
  });

  auth.request.mockResolvedValueOnce(record);
  fireEvent.click(retry);

  await screen.findByText("Requirement assessments");

  expect(auth.request.mock.calls[1][1].body)
    .toEqual(auth.request.mock.calls[2][1].body);
});

it("updates a decision and reloads the authoritative record", async () => {
  render(page());
  await generated();

  auth.request.mockResolvedValueOnce({});
  auth.request.mockResolvedValueOnce({
    ...record,
    suggestions: [{ ...record.suggestions[0], decision: "accepted" }],
  });

  fireEvent.click(screen.getByRole("button", { name: "Accept" }));

  await screen.findByText("Accepted");

  expect(auth.request.mock.calls[2]).toEqual([
    "/cv-adaptations/adaptation-1/suggestions/0",
    { method: "PATCH", body: { decision: "accepted" } },
  ]);

  expect(auth.request.mock.calls[3]).toEqual([
    "/cv-adaptations/adaptation-1",
  ]);
});

it("does not replay an uncertain suggestion mutation", async () => {
  render(page());
  await generated();

  auth.request.mockRejectedValueOnce(new TypeError("Network connection lost"));

  fireEvent.click(screen.getByRole("button", { name: "Accept" }));

  const reload = await screen.findByRole("button", {
    name: "Reload adaptation",
  });

  expect(screen.queryByRole("button", { name: "Accept" })).toBeNull();

  auth.request.mockResolvedValueOnce(record);
  fireEvent.click(reload);

  await screen.findByRole("button", { name: "Accept" });

  expect(auth.request.mock.calls[3]).toEqual([
    "/cv-adaptations/adaptation-1",
  ]);
});

it("does not expose the panel to owners", () => {
  auth.user.role = "owner";

  render(page());

  expect(screen.queryByText("Adapt my CV")).toBeNull();
  expect(auth.request).not.toHaveBeenCalled();
});

it("drops a delayed result after an account change", async () => {
  const view = render(page());
  const button = await ordinary();

  let deliver!: (value: unknown) => void;

  auth.request.mockImplementationOnce(() => new Promise((resolve) => {
    deliver = resolve;
  }));

  fireEvent.click(button);
  await waitFor(() => expect(auth.request).toHaveBeenCalledTimes(2));

  auth.user = {
    ...auth.user,
    id: "student-2",
    sessionGeneration: 2,
  };

  view.rerender(page());

  await act(async () => { deliver(record); });

  expect(screen.queryByText("Skills: Python")).toBeNull();
  expect(screen.getByRole("button", { name: "Check availability" })).toBeTruthy();
});

it("downloads the current adaptation without navigating to a public URL", async () => {
  render(page());
  await generated();

  const blob = new Blob(["synthetic CV"]);
  const createObjectURL = vi.fn(() => "blob:synthetic-cv");
  const revokeObjectURL = vi.fn();

  const OriginalURL = URL;

  vi.stubGlobal("URL", class extends OriginalURL {
    static createObjectURL = createObjectURL;
    static revokeObjectURL = revokeObjectURL;
  });

  const click = vi.spyOn(
    HTMLAnchorElement.prototype, "click"
  ).mockImplementation(() => {});

  auth.download.mockResolvedValueOnce({
    blob,
    filename: "adapted-cv.html",
  });

  try {
    fireEvent.click(screen.getByRole("button", { name: "Download CV" }));

    await waitFor(() => expect(click).toHaveBeenCalledOnce());

    expect(auth.download).toHaveBeenCalledWith("adaptation-1");
    expect(createObjectURL).toHaveBeenCalledWith(blob);

    await waitFor(() =>
      expect(revokeObjectURL).toHaveBeenCalledWith("blob:synthetic-cv")
    );
  } finally {
    click.mockRestore();
    vi.unstubAllGlobals();
  }
});

it.each(["adaptation_context_changed", "adaptation_not_found"])(
  "allows a fresh preflight after a definitive %s response",
  async (code) => {
    render(page());

    const button = await ordinary();

    auth.request.mockRejectedValueOnce(new ApiRequestError(409, code));
    fireEvent.click(button);

    const check = await screen.findByRole("button", {
      name: "Check availability",
    });

    expect(screen.queryByRole("button", {
      name: "Retry the same request",
    })).toBeNull();

    expect(auth.request).toHaveBeenCalledTimes(2);

    auth.request.mockResolvedValueOnce({
      outcome: "ready_ordinary",
      remaining_runs: 1,
      credit_balance: 0,
      extra_run_cost: null,
    });

    fireEvent.click(check);

    await screen.findByRole("button", {
      name: "Generate adaptation",
    });

    expect(auth.request.mock.calls[2][1].body.key)
      .not.toBe(auth.request.mock.calls[1][1].body.key);
  },
);

it("retains the same key while an adaptation is in progress", async () => {
  render(page());

  const button = await ordinary();

  auth.request.mockRejectedValueOnce(
    new ApiRequestError(409, "adaptation_in_progress"),
  );

  fireEvent.click(button);

  const retry = await screen.findByRole("button", {
    name: "Retry the same request",
  });

  auth.request.mockResolvedValueOnce(record);
  fireEvent.click(retry);

  await screen.findByText("Requirement assessments");

  expect(auth.request.mock.calls[2][1].body)
    .toEqual(auth.request.mock.calls[1][1].body);
});
