// WBS-5.1 opportunity pages (UC-05, UI-05, UI-06; FR-25, FR-26, FR-73): the owner's list, the
// form (draft or publish, field errors, input kept on failure), status changes with
// confirmation, the owner-only gate and the public page. Texts: i18n/resources/opportunities.ts.
import { act, cleanup, fireEvent, render as renderBase, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ManageOpportunityPage from "@/app/owner/opportunities/[id]/page";
import NewOpportunityPage from "@/app/owner/opportunities/new/page";
import MyOpportunitiesPage from "@/app/owner/opportunities/page";
import OpportunityPage from "@/app/opportunities/[id]/page";
import { DEFAULT_LANGUAGE, LanguageProvider } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/opportunities";
import { ApiRequestError } from "@/lib/api";
import {
  deadlineToApi,
  deadlineToInput,
  emptyRow,
  requirementOf,
  rowOf,
  thresholdOf,
  type Requirement,
} from "@/lib/opportunities";

const t = texts[DEFAULT_LANGUAGE];

const state = vi.hoisted(() => ({
  user: null as null | { id: string; role: string; verified: boolean; suspended: boolean },
  ready: true,
  request: vi.fn(),
  push: vi.fn(),
  params: { id: "opp-1" } as Record<string, string>,
}));

vi.mock("@/components/auth-provider", async (original) => ({
  ...(await original<object>()),
  useAuth: () => ({ user: state.user, ready: state.ready, request: state.request }),
}));

vi.mock("next/navigation", async (importOriginal) => ({
  ...(await importOriginal<typeof import("next/navigation")>()),
  useRouter: () => ({ push: state.push }),
  useParams: () => state.params,
  usePathname: () => "/owner/opportunities",
}));

const OWNER = { id: "owner-1", role: "owner", verified: true, suspended: false };
const ITU = { id: "inst-itu", name: "İTÜ" };

function render(ui: Parameters<typeof renderBase>[0]) {
  return renderBase(ui, { wrapper: LanguageProvider });
}

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function opportunity(fields: Record<string, unknown> = {}) {
  return {
    id: "opp-1",
    owner_id: "owner-1",
    institution_id: ITU.id,
    title: "Vision lab assistant",
    description: "Segmentation models.",
    deadline: "2027-01-31T12:00:00+00:00",
    status: "draft",
    requirements: [
      { id: "r1", rule_type: "skill", threshold: { skill: "Python" }, must_have: true, weight: 1 },
      { id: "r2", rule_type: "language", threshold: { code: "en", min: "B2" }, must_have: false, weight: 2 },
    ],
    published_at: null,
    created_at: "2026-12-16T10:00:00+00:00",
    updated_at: "2026-12-16T10:00:00+00:00",
    ...fields,
  };
}

beforeEach(() => {
  state.user = OWNER;
  state.ready = true;
  state.request = vi.fn();
  state.push = vi.fn();
  state.params = { id: "opp-1" };
  // Public requests (institutions, a visitor's page) go through fetch.
  globalThis.fetch = vi.fn(async (input: RequestInfo | URL) =>
    String(input).endsWith("/institutions") ? json(200, { items: [ITU] }) : json(404, {}),
  ) as typeof fetch;
  Object.defineProperty(HTMLDialogElement.prototype, "showModal", {
    configurable: true,
    value(this: HTMLDialogElement) { this.setAttribute("open", ""); },
  });
  Object.defineProperty(HTMLDialogElement.prototype, "close", {
    configurable: true,
    value(this: HTMLDialogElement) { this.removeAttribute("open"); },
  });
});

afterEach(cleanup);

/** The dialog that is open (each page section has its own ConfirmDialog). */
async function openDialog(): Promise<HTMLElement> {
  return waitFor(() => {
    const open = screen.getAllByRole("dialog", { hidden: true }).find((d) => d.hasAttribute("open"));
    if (!open) throw new Error("no open dialog");
    return open;
  });
}

describe("requirement rows and dates", () => {
  it("builds the threshold each rule type expects", () => {
    const row = emptyRow("skill");
    expect(thresholdOf({ ...row, skill: " Python " })).toEqual({ skill: "Python" });
    expect(thresholdOf({ ...row, rule_type: "language", language: "EN", level: "C1" }))
      .toEqual({ code: "en", min: "C1" });
    expect(thresholdOf({ ...row, rule_type: "field_of_study", fields: "EE, CS,," }))
      .toEqual({ fields: ["EE", "CS"] });
    expect(thresholdOf({ ...row, rule_type: "grade", gradeMin: "3", gradeScale: "4" }))
      .toEqual({ min: 3, scale: 4 });
    expect(thresholdOf({ ...row, rule_type: "degree_level", degree: "master" })).toEqual({ min: "master" });
  });

  it("turns a stored requirement into a row and back", () => {
    const stored: Requirement = {
      id: "r", rule_type: "grade", threshold: { min: 2.5, scale: 4 }, must_have: false, weight: 3,
    };
    expect(requirementOf(rowOf(stored))).toEqual({
      rule_type: "grade", threshold: { min: 2.5, scale: 4 }, must_have: false, weight: 3,
    });
  });

  it("sends the deadline with a time zone and shows it in local time", () => {
    const iso = deadlineToApi("2027-01-31T15:30");
    expect(iso).toMatch(/Z$/);
    expect(deadlineToInput(iso)).toBe("2027-01-31T15:30");
  });
});

describe("owner gate", () => {
  it.each([
    [null, t.loginRequired],
    [{ ...OWNER, role: "student" }, t.ownersOnly],
    [{ ...OWNER, verified: false }, t.notVerified],
    [{ ...OWNER, suspended: true }, t.suspended],
  ])("explains why the page is not available", async (user, message) => {
    state.user = user;
    render(<NewOpportunityPage />);
    expect(await screen.findByText(message)).toBeTruthy();
    expect(screen.queryByLabelText(new RegExp(t.fields.title))).toBeNull();
    expect(state.request).not.toHaveBeenCalled();
  });
});

async function fillForm() {
  fireEvent.change(await screen.findByLabelText(new RegExp(t.fields.title)), {
    target: { value: "Vision lab assistant" },
  });
  fireEvent.change(screen.getByLabelText(new RegExp(t.fields.description)), {
    target: { value: "Segmentation models." },
  });
  fireEvent.change(screen.getByLabelText(new RegExp(t.fields.institution)), { target: { value: ITU.id } });
  fireEvent.change(screen.getByLabelText(new RegExp(t.fields.deadline)), {
    target: { value: "2027-01-31T15:30" },
  });
  fireEvent.click(screen.getByRole("button", { name: t.addRequirement }));
  fireEvent.change(screen.getByLabelText(new RegExp(t.skill)), { target: { value: "Python" } });
}

describe("creating an opportunity (FR-25)", () => {
  it("publishes with the requirements and opens the manage page", async () => {
    state.request.mockResolvedValue(opportunity({ id: "new-1", status: "open" }));
    render(<NewOpportunityPage />);
    await fillForm();
    fireEvent.click(screen.getByRole("button", { name: t.publish }));

    await waitFor(() => expect(state.push).toHaveBeenCalledWith("/owner/opportunities/new-1"));
    // The skill field also asks the catalogue, so the save request is found by its path.
    const [path, options] = state.request.mock.calls.find(([called]) => called === "/opportunities")!;
    expect(options.method).toBe("POST");
    expect(options.body).toMatchObject({
      title: "Vision lab assistant",
      institution_id: ITU.id,
      publish: true,
      requirements: [{ rule_type: "skill", threshold: { skill: "Python" }, must_have: true, weight: 1 }],
    });
    expect(options.body.deadline).toMatch(/Z$/);
  });

  it("saves a draft", async () => {
    state.request.mockResolvedValue(opportunity({ id: "new-2" }));
    render(<NewOpportunityPage />);
    await fillForm();
    fireEvent.click(screen.getByRole("button", { name: t.saveDraft }));
    await waitFor(() => expect(state.request).toHaveBeenCalledWith("/opportunities", expect.anything()));
    const [, options] = state.request.mock.calls.find(([called]) => called === "/opportunities")!;
    expect(options.body.publish).toBe(false);
  });

  /** The catalogue knows React; only its match route knows that "reactjs" is a spelling of it. */
  function withCatalogue(match: () => Promise<unknown>) {
    const react = { name: "React", tr: "React" };
    state.request.mockImplementation(async (path: string) => {
      if (path === "/catalogue/terms/match") return match();
      if (path.includes("&q=")) return { items: [{ ...react, matched: "React.js" }] };
      if (path.startsWith("/catalogue/terms")) return { items: [{ ...react, aliases: ["React.js"] }] };
      return opportunity({ id: "new-3", status: "open" });
    });
  }
  const saves = () => state.request.mock.calls.filter(([path]) => path === "/opportunities");
  const skillField = () => screen.getByRole("combobox", { name: new RegExp(t.skill) }) as HTMLInputElement;

  it("does not save on Enter in the skill field: Enter settles the typed skill", async () => {
    withCatalogue(async () => ({ items: [{ text: "reactjs", name: "React" }] }));
    render(<NewOpportunityPage />);
    await fillForm();
    fireEvent.focus(skillField());
    fireEvent.change(skillField(), { target: { value: "reactjs" } });
    const option = await screen.findByRole("option", { name: "React (React.js)" });
    expect(option.getAttribute("aria-selected")).toBe("false");

    // As a browser does: an Enter that nobody took presses the first submit button of the form.
    if (fireEvent.keyDown(skillField(), { key: "Enter" })) {
      fireEvent.click(screen.getByRole("button", { name: t.publish }));
    }
    await waitFor(() => expect(skillField().value).toBe("React"));
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(saves()).toHaveLength(0);
  });

  it("waits for an open check of the skill before it saves", async () => {
    let answer!: (value: unknown) => void;
    withCatalogue(() => new Promise((resolve) => { answer = resolve; }));
    render(<NewOpportunityPage />);
    await fillForm();
    fireEvent.change(skillField(), { target: { value: "reactjs" } });
    fireEvent.blur(skillField());
    await waitFor(() => expect(answer).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: t.publish }));
    await act(async () => {});
    expect(saves()).toHaveLength(0);
    answer({ items: [{ text: "reactjs", name: "React" }] });
    await waitFor(() => expect(saves()).toHaveLength(1));
    expect(saves()[0][1].body.requirements[0].threshold).toEqual({ skill: "React" });
    // The field's check and the save share one request.
    expect(state.request.mock.calls.filter(([path]) => path === "/catalogue/terms/match")).toHaveLength(1);
  });

  it("marks each invalid field and keeps the input (FR-25.2, FR-25.4)", async () => {
    state.request.mockRejectedValue(
      new ApiRequestError(422, "validation_failed", ["deadline", "requirements.0.threshold"]),
    );
    render(<NewOpportunityPage />);
    await fillForm();
    fireEvent.click(screen.getByRole("button", { name: t.publish }));

    expect(await screen.findByText(t.fieldErrors.deadline)).toBeTruthy();
    expect(screen.getByText(t.requirementError)).toBeTruthy();
    expect(screen.getByText(t.invalid)).toBeTruthy();
    expect((screen.getByLabelText(new RegExp(t.fields.title)) as HTMLInputElement).value)
      .toBe("Vision lab assistant");
    expect((screen.getByLabelText(new RegExp(t.skill)) as HTMLInputElement).value).toBe("Python");
    expect(state.push).not.toHaveBeenCalled();
  });

  it("keeps the input when the server is unavailable", async () => {
    state.request.mockRejectedValue(new ApiRequestError(503, "not_configured"));
    render(<NewOpportunityPage />);
    await fillForm();
    fireEvent.click(screen.getByRole("button", { name: t.publish }));
    expect(await screen.findByText(t.saveError)).toBeTruthy();
    expect((screen.getByLabelText(new RegExp(t.fields.title)) as HTMLInputElement).value)
      .toBe("Vision lab assistant");
  });
});

describe("managing an opportunity (FR-26, FR-73)", () => {
  it("offers only the changes of the status and publishes a draft", async () => {
    state.request.mockImplementation(async (path: string) => {
      if (path.endsWith("/applications")) return { items: [] };
      return path.endsWith("/publish") ? opportunity({ status: "open" }) : opportunity();
    });
    render(<ManageOpportunityPage />);
    const publish = await screen.findByRole("button", { name: t.actions.publish });
    expect(screen.getByRole("button", { name: t.actions.archive })).toBeTruthy();
    expect(screen.queryByRole("button", { name: t.actions.reopen })).toBeNull();

    fireEvent.click(publish);
    expect(await screen.findByText(t.actionDone.publish)).toBeTruthy();
    expect(state.request).toHaveBeenCalledWith("/opportunities/opp-1/publish", { method: "POST" });
    expect(screen.getByText(t.status.open)).toBeTruthy();
    expect(screen.getByRole("button", { name: t.actions.close })).toBeTruthy();
  });

  it("asks before archiving and archives only after confirmation", async () => {
    state.request.mockImplementation(async (path: string) => {
      if (path.endsWith("/applications")) return { items: [] };
      return path.endsWith("/archive") ? opportunity({ status: "archived" }) : opportunity({ status: "open" });
    });
    render(<ManageOpportunityPage />);
    fireEvent.click(await screen.findByRole("button", { name: t.actions.archive }));
    const dialog = await openDialog();
    expect(within(dialog).getByText(t.archiveMessage)).toBeTruthy();
    expect(state.request.mock.calls.some(([path]) => String(path).endsWith("/archive"))).toBe(false);

    fireEvent.click(within(dialog).getByRole("button", { name: t.actions.archive, hidden: true }));
    expect(await screen.findByText(t.actionDone.archive)).toBeTruthy();
    expect(screen.getByText(t.archivedNote)).toBeTruthy(); // no edit form any more
  });

  it("explains a refused reopening", async () => {
    state.request.mockImplementation(async (path: string) => {
      if (path.endsWith("/applications")) return { items: [] };
      if (path.endsWith("/reopen")) throw new ApiRequestError(422, "deadline_in_past");
      return opportunity({ status: "closed" });
    });
    render(<ManageOpportunityPage />);
    fireEvent.click(await screen.findByRole("button", { name: t.actions.reopen }));
    expect(await screen.findByText(t.actionErrors.deadline_in_past)).toBeTruthy();
  });

  it("edits with PATCH and the whole requirement list", async () => {
    state.request.mockImplementation(async (path: string, options?: { method?: string }) => {
      if (path.endsWith("/applications")) return { items: [] };
      return options?.method === "PATCH" ? opportunity({ title: "New title" }) : opportunity();
    });
    render(<ManageOpportunityPage />);
    const title = await screen.findByLabelText(new RegExp(t.fields.title));
    fireEvent.change(title, { target: { value: "New title" } });
    fireEvent.click(screen.getByRole("button", { name: t.saveChanges }));

    expect(await screen.findByText(t.saved)).toBeTruthy();
    const [path, options] = state.request.mock.calls.at(-1)!;
    expect(path).toBe("/opportunities/opp-1");
    expect(options.method).toBe("PATCH");
    expect(options.body.title).toBe("New title");
    expect(options.body.requirements).toHaveLength(2);
  });
});

describe("the owner's list", () => {
  it("shows each opportunity with its status and a manage link", async () => {
    state.request.mockResolvedValue({ items: [opportunity(), opportunity({ id: "opp-2", status: "open", title: "NLP intern" })] });
    render(<MyOpportunitiesPage />);
    expect(await screen.findByText("NLP intern")).toBeTruthy();
    expect(screen.getByText(t.status.draft)).toBeTruthy();
    const links = screen.getAllByRole("link", { name: t.manage });
    expect(links.map((l) => l.getAttribute("href"))).toEqual([
      "/owner/opportunities/opp-1",
      "/owner/opportunities/opp-2",
    ]);
  });

  it("invites to create the first opportunity", async () => {
    state.request.mockResolvedValue({ items: [] });
    render(<MyOpportunitiesPage />);
    expect(await screen.findByText(t.empty)).toBeTruthy();
  });
});

describe("the public page (UI-05)", () => {
  it("lets a visitor read a published opportunity without an account", async () => {
    state.user = null;
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) =>
      String(input).endsWith("/institutions")
        ? json(200, { items: [ITU] })
        : json(200, opportunity({ status: "open" })),
    ) as typeof fetch;
    render(<OpportunityPage />);
    expect(await screen.findByRole("heading", { name: "Vision lab assistant" })).toBeTruthy();
    expect(screen.getByText("Python")).toBeTruthy();
    expect(screen.getByText("EN ≥ B2")).toBeTruthy();
    expect(await screen.findByText(new RegExp(ITU.name))).toBeTruthy();
    expect(state.request).not.toHaveBeenCalled();
    expect(screen.queryByRole("link", { name: t.manage })).toBeNull();
  });

  it("says when the opportunity does not exist or is not published", async () => {
    state.user = null;
    render(<OpportunityPage />);
    expect(await screen.findByText(t.notFound)).toBeTruthy();
  });
});

describe("logging out or switching accounts (review of #166)", () => {
  const never = () => new Promise<never>(() => {});

  it("removes the owner's draft from the public page at once", async () => {
    state.request.mockResolvedValue(opportunity());
    const view = render(<OpportunityPage />);
    expect(await screen.findByText("Segmentation models.")).toBeTruthy();

    globalThis.fetch = vi.fn(never) as typeof fetch; // the visitor's request has not answered yet
    state.user = null;
    view.rerender(<OpportunityPage />);
    expect(screen.queryByText("Segmentation models.")).toBeNull();
    expect(screen.queryByRole("link", { name: t.manage })).toBeNull();
  });

  it("does not show one owner's opportunities to the next", async () => {
    state.request.mockResolvedValue({ items: [opportunity()] });
    const view = render(<MyOpportunitiesPage />);
    expect(await screen.findByText("Vision lab assistant")).toBeTruthy();

    state.request.mockImplementation(never);
    state.user = { ...OWNER, id: "owner-2" };
    view.rerender(<MyOpportunitiesPage />);
    expect(screen.queryByText("Vision lab assistant")).toBeNull();
  });

  it("keeps unsaved input when the same account's session is renewed", async () => {
    const view = render(<NewOpportunityPage />);
    const title = await screen.findByLabelText(new RegExp(t.fields.title));
    fireEvent.change(title, { target: { value: "Half-written" } });
    state.user = { ...OWNER }; // the provider sets a new object on every renewal
    view.rerender(<NewOpportunityPage />);
    expect((screen.getByLabelText(new RegExp(t.fields.title)) as HTMLInputElement).value).toBe("Half-written");
  });
});

describe("moving to another opportunity inside the app (review of #169)", () => {
  const never = () => new Promise<never>(() => {});

  it("does not show the previous opportunity while the next one loads", async () => {
    state.request.mockResolvedValue(opportunity());
    const view = render(<OpportunityPage />);
    expect(await screen.findByText("Segmentation models.")).toBeTruthy();

    state.request.mockImplementation(never);
    state.params = { id: "opp-2" };
    view.rerender(<OpportunityPage />);
    expect(screen.queryByText("Segmentation models.")).toBeNull();
    expect(screen.getByText(t.loading)).toBeTruthy();
  });

  it("offers no status change for the previous opportunity while the next one loads", async () => {
    state.request.mockImplementation(async (path: string) =>
      path.endsWith("/applications") ? { items: [] } : opportunity(),
    );
    const view = render(<ManageOpportunityPage />);
    expect(await screen.findByRole("button", { name: t.actions.publish })).toBeTruthy();

    state.request.mockImplementation(never);
    state.params = { id: "opp-2" };
    view.rerender(<ManageOpportunityPage />);
    expect(screen.queryByRole("button", { name: t.actions.publish })).toBeNull();
    expect(screen.queryByLabelText(new RegExp(t.fields.title))).toBeNull();
  });
});
