// WBS-5.1 opportunity pages (UC-05, UI-05, UI-06; FR-25, FR-26, FR-73): the owner's list, the
// form (draft or publish, field errors, input kept on failure), status changes with
// confirmation, the owner-only gate and the public page. Texts: i18n/resources/opportunities.ts.
import { cleanup, fireEvent, render as renderBase, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ManageOpportunityPage from "@/app/owner/opportunities/[id]/page";
import NewOpportunityPage from "@/app/owner/opportunities/new/page";
import MyOpportunitiesPage from "@/app/owner/opportunities/page";
import AdminInstitutionsPage from "@/app/administration/institutions/page";
import OpportunityPage from "@/app/opportunities/[id]/page";
import { DEFAULT_LANGUAGE, LanguageProvider } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/opportunities";
import { ApiRequestError } from "@/lib/api";
import { detailsDraftOf, detailsInput, tagsOf } from "@/components/opportunity-details-fields";
import {
  deadlineToApi,
  deadlineToInput,
  emptyRow,
  importanceOf,
  requirementOf,
  rowOf,
  thresholdOf,
  withImportance,
  type Requirement,
} from "@/lib/opportunities";
import { languageLabel, languageOptions, LANGUAGE_CODES } from "@/lib/languages";
import { lastListItem } from "@/lib/suggestions";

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

  it("stores each importance level as must_have and weight, and reads it back", () => {
    const row = emptyRow("skill");
    expect(row.importance).toBe("required");
    expect(requirementOf({ ...row, skill: "Python" })).toMatchObject({ must_have: true, weight: 1 });
    expect(requirementOf(withImportance(row, "preferred"))).toMatchObject({ must_have: false, weight: 2 });
    expect(requirementOf(withImportance(row, "optional"))).toMatchObject({ must_have: false, weight: 1 });
    expect(importanceOf({ must_have: true, weight: 0 })).toBe("required");
    expect(importanceOf({ must_have: false, weight: 2 })).toBe("preferred");
    expect(importanceOf({ must_have: false, weight: 7.5 })).toBe("preferred");
    expect(importanceOf({ must_have: false, weight: 1 })).toBe("optional");
  });

  it("keeps a stored weight until the owner chooses another level", () => {
    const stored: Requirement = {
      id: "r", rule_type: "skill", threshold: { skill: "Go" }, must_have: false, weight: 40,
    };
    const row = rowOf(stored);
    expect(row.importance).toBe("preferred");
    expect(requirementOf(row)).toMatchObject({ must_have: false, weight: 40 });
    expect(requirementOf(withImportance(row, "optional"))).toMatchObject({ weight: 1 });
  });

  it("names every language next to its code, in the page language", () => {
    expect(LANGUAGE_CODES).toHaveLength(183);
    expect(languageLabel("en", "en")).toBe("en — English");
    expect(languageLabel("EN", "tr")).toBe("en — İngilizce");
    // A code without a name (old data) is shown as it is.
    expect(languageLabel("e1", "en")).toBe("e1");
    const { common, others } = languageOptions("en");
    expect(common.slice(0, 2).map((o) => o.code)).toEqual(["tr", "en"]);
    expect(others.some((o) => o.code === "tr")).toBe(false);
    expect(common.length + others.length).toBe(183);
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
    const [path, options] = state.request.mock.calls[0];
    expect(path).toBe("/opportunities");
    expect(options.method).toBe("POST");
    expect(options.body).toMatchObject({
      title: "Vision lab assistant",
      institution_id: ITU.id,
      publish: true,
      requirements: [{ rule_type: "skill", threshold: { skill: "Python" }, must_have: true, weight: 1 }],
    });
    expect(options.body.deadline).toMatch(/Z$/);
  });

  it("offers the importance levels with a hint and sends the chosen one", async () => {
    state.request.mockResolvedValue(opportunity({ id: "new-1", status: "open" }));
    render(<NewOpportunityPage />);
    await fillForm();
    const importance = screen.getByLabelText(t.importance) as HTMLSelectElement;
    expect([...importance.options].map((o) => o.textContent)).toEqual([
      t.importances.required, t.importances.preferred, t.importances.optional,
    ]);
    expect(screen.getByText(t.importanceHints.required)).toBeTruthy();
    fireEvent.change(importance, { target: { value: "preferred" } });
    expect(screen.getByText(t.importanceHints.preferred)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: t.publish }));

    await waitFor(() => expect(state.request).toHaveBeenCalled());
    expect(state.request.mock.calls[0][1].body.requirements).toEqual([
      { rule_type: "skill", threshold: { skill: "Python" }, must_have: false, weight: 2 },
    ]);
  });

  it("chooses a language by its name and sends its code", async () => {
    state.request.mockResolvedValue(opportunity({ id: "new-1", status: "open" }));
    render(<NewOpportunityPage />);
    await fillForm();
    fireEvent.change(screen.getByLabelText(t.ruleType), { target: { value: "language" } });
    const select = screen.getByLabelText(new RegExp(`^${t.language}`)) as HTMLSelectElement;
    expect(within(select).getByRole("option", { name: "en — İngilizce" })).toBeTruthy();
    fireEvent.change(select, { target: { value: "en" } });
    fireEvent.change(screen.getByLabelText(t.level), { target: { value: "C1" } });
    fireEvent.click(screen.getByRole("button", { name: t.publish }));

    await waitFor(() => expect(state.request).toHaveBeenCalled());
    expect(state.request.mock.calls[0][1].body.requirements[0]).toMatchObject({
      rule_type: "language", threshold: { code: "en", min: "C1" },
    });
  });

  it("suggests known skills and keeps a skill of the owner's own", async () => {
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input));
      if (url.pathname.endsWith("/institutions")) return json(200, { items: [ITU] });
      if (url.pathname.endsWith("/suggestions")) {
        expect(url.searchParams.get("kind")).toBe("skill");
        expect(url.searchParams.get("lang")).toBe("tr");
        return json(200, { items: [{ value: "Python", label: "Python" }, { value: "PyTorch", label: "PyTorch" }] });
      }
      return json(404, {});
    }) as typeof fetch;
    state.request.mockResolvedValue(opportunity({ id: "new-1", status: "open" }));
    render(<NewOpportunityPage />);
    await fillForm();
    const skill = screen.getByLabelText(new RegExp(t.skill));
    fireEvent.change(skill, { target: { value: "Py" } });

    const list = document.getElementById(skill.getAttribute("list")!)!;
    await waitFor(() =>
      expect([...list.querySelectorAll("option")].map((o) => o.value)).toEqual(["Python", "PyTorch"]),
    );
    // Not a closed list: a skill that is not suggested is saved as typed.
    fireEvent.change(skill, { target: { value: "Pyomo modelling" } });
    fireEvent.click(screen.getByRole("button", { name: t.publish }));
    await waitFor(() => expect(state.request).toHaveBeenCalled());
    expect(state.request.mock.calls[0][1].body.requirements[0].threshold).toEqual({ skill: "Pyomo modelling" });
  });

  it("suggests the next field of a comma-separated list without losing the earlier ones", async () => {
    expect(lastListItem("EE, Comp")).toEqual(["EE, ", "Comp"]);
    expect(lastListItem("Comp")).toEqual(["", "Comp"]);
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input));
      if (url.pathname.endsWith("/institutions")) return json(200, { items: [ITU] });
      if (url.pathname.endsWith("/suggestions")) {
        expect(url.searchParams.get("q")).toBe("Comp");
        return json(200, { items: [{ value: "Computer Engineering", label: "Computer Engineering" }] });
      }
      return json(404, {});
    }) as typeof fetch;
    render(<NewOpportunityPage />);
    await fillForm();
    fireEvent.change(screen.getByLabelText(t.ruleType), { target: { value: "field_of_study" } });
    const fields = screen.getByLabelText(new RegExp(t.studyFields));
    fireEvent.change(fields, { target: { value: "EE, Comp" } });

    const list = document.getElementById(fields.getAttribute("list")!)!;
    await waitFor(() =>
      expect([...list.querySelectorAll("option")].map((o) => o.value)).toEqual(["EE, Computer Engineering"]),
    );
  });

  it("shows no suggestions, and keeps the form, when the answer has another shape", async () => {
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input));
      if (url.pathname.endsWith("/institutions")) return json(200, { items: [ITU] });
      if (url.pathname.endsWith("/suggestions")) return json(200, { unexpected: true });
      return json(404, {});
    }) as typeof fetch;
    render(<NewOpportunityPage />);
    await fillForm();
    const skill = screen.getByLabelText(new RegExp(t.skill));
    fireEvent.change(skill, { target: { value: "Py" } });

    await waitFor(() =>
      expect(vi.mocked(globalThis.fetch).mock.calls.some(([u]) => String(u).includes("/suggestions")))
        .toBe(true),
    );
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(document.getElementById(skill.getAttribute("list")!)!.children).toHaveLength(0);
    expect(screen.getByRole("button", { name: t.publish })).toBeTruthy();
  });

  it("saves a draft", async () => {
    state.request.mockResolvedValue(opportunity({ id: "new-2" }));
    render(<NewOpportunityPage />);
    await fillForm();
    fireEvent.click(screen.getByRole("button", { name: t.saveDraft }));
    await waitFor(() => expect(state.request).toHaveBeenCalled());
    expect(state.request.mock.calls[0][1].body.publish).toBe(false);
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

describe("the details of an opportunity", () => {
  const d = t.details;

  it("turns topics into a list with each topic once", () => {
    expect(tagsOf(" computer vision, MRI ,, Computer Vision ,sağlık")).toEqual(["computer vision", "MRI", "sağlık"]);
    expect(tagsOf(Array.from({ length: 12 }, (_, i) => `t${i}`).join(","))).toHaveLength(10);
  });

  it("sends every detail, null for an empty one, and no city when remote", () => {
    const draft = detailsDraftOf();
    expect(detailsInput(draft)).toEqual({
      work_time: null, location_type: null, city: null, project_status: null, tags: [], contact: null,
    });
    expect(detailsInput({ ...draft, location_type: "remote", city: "Ankara", contact: { ...draft.contact, email: " a@b.co " } }))
      .toMatchObject({ location_type: "remote", city: null, contact: { email: "a@b.co" } });
  });

  it("publishes with the details the owner entered", async () => {
    state.request.mockResolvedValue(opportunity({ id: "new-1", status: "open" }));
    render(<NewOpportunityPage />);
    await fillForm();
    fireEvent.change(screen.getByLabelText(d.workTime), { target: { value: "part_time" } });
    fireEvent.change(screen.getByLabelText(d.locationType), { target: { value: "hybrid" } });
    fireEvent.change(screen.getByLabelText(d.city), { target: { value: "İstanbul" } });
    fireEvent.change(screen.getByLabelText(d.projectStatus), { target: { value: "ongoing" } });
    fireEvent.change(screen.getByLabelText(d.tags), { target: { value: "NLP, Türkçe" } });
    fireEvent.change(screen.getByLabelText(d.contactEmail), { target: { value: "lab@itu.edu.tr" } });
    fireEvent.click(screen.getByRole("button", { name: t.publish }));
    await waitFor(() => expect(state.push).toHaveBeenCalled());
    expect(state.request.mock.calls[0][1].body).toMatchObject({
      work_time: "part_time", location_type: "hybrid", city: "İstanbul", project_status: "ongoing",
      tags: ["NLP", "Türkçe"], contact: { email: "lab@itu.edu.tr" },
    });
  });

  it("hides the city for a remote opportunity", async () => {
    render(<NewOpportunityPage />);
    fireEvent.change(await screen.findByLabelText(d.locationType), { target: { value: "remote" } });
    expect(screen.queryByLabelText(d.city)).toBeNull();
  });

  it("shows the details and the contact on the public page", async () => {
    state.user = null;
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) =>
      String(input).endsWith("/institutions")
        ? json(200, { items: [ITU] })
        : String(input).endsWith("/members") ? json(200, { count: 0, members: null })
        : json(200, opportunity({
          status: "open", work_time: "full_time", location_type: "on_site", city: "Ankara",
          project_status: "planned", tags: ["NLP"],
          contact: { name: "Dr. Kaya", email: "lab@itu.edu.tr", url: "https://lab.example.test" },
        })),
    ) as typeof fetch;
    render(<OpportunityPage />);
    const details = await screen.findByRole("region", { name: d.title });
    expect(within(details).getByText(d.workTimes.full_time)).toBeTruthy();
    expect(within(details).getByText(`${d.locationTypes.on_site} · Ankara`)).toBeTruthy();
    expect(within(details).getByText(d.projectStatuses.planned)).toBeTruthy();
    expect(within(details).getByText("NLP")).toBeTruthy();
    expect(within(details).getByText("Dr. Kaya")).toBeTruthy();
    expect(within(details).getByRole("link", { name: "lab@itu.edu.tr" }).getAttribute("href")).toBe("mailto:lab@itu.edu.tr");
    expect(within(details).getByRole("link", { name: "https://lab.example.test" }).getAttribute("rel")).toContain("noopener");
  });

  it("shows no details section without details", async () => {
    state.user = null;
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) =>
      String(input).endsWith("/institutions") ? json(200, { items: [ITU] }) : json(200, opportunity({ status: "open" })),
    ) as typeof fetch;
    render(<OpportunityPage />);
    expect(await screen.findByRole("heading", { name: "Vision lab assistant" })).toBeTruthy();
    expect(screen.queryByRole("region", { name: d.title })).toBeNull();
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

describe("an administrator's institutions (#269)", () => {
  const it_ = t.institution;
  const ADMIN = { id: "admin-1", role: "admin", verified: true, suspended: false };
  const BOUN = { id: "inst-boun", name: "Boğaziçi" };

  it("lets a verified admin with no linked institution choose and describe any institution", async () => {
    state.user = ADMIN;
    globalThis.fetch = vi.fn(async () => json(200, { items: [ITU, BOUN] })) as typeof fetch;
    state.request.mockImplementation(async (path: string, options?: { body?: object }) => {
      if (path === `/institutions/${BOUN.id}`) return { ...BOUN, ...options?.body };
      throw new Error(`unexpected ${path}`);
    });
    render(<AdminInstitutionsPage />);
    fireEvent.change(await screen.findByLabelText(it_.choose), { target: { value: BOUN.id } });
    const form = await screen.findByRole("region", { name: BOUN.name });
    fireEvent.change(within(form).getByLabelText(it_.kind), { target: { value: "research_center" } });
    fireEvent.click(within(form).getByRole("button", { name: it_.save }));
    expect(await within(form).findByText(it_.saved)).toBeTruthy();
    expect(state.request).toHaveBeenCalledWith(`/institutions/${BOUN.id}`, {
      method: "PATCH",
      body: { kind: "research_center", city: null, website: null, about: null },
    });
    expect(state.request).not.toHaveBeenCalledWith("/institutions/mine");

    // Choosing it again after another one shows what was saved.
    fireEvent.change(screen.getByLabelText(it_.choose), { target: { value: ITU.id } });
    fireEvent.change(screen.getByLabelText(it_.choose), { target: { value: BOUN.id } });
    const again = await screen.findByRole("region", { name: BOUN.name });
    expect((within(again).getByLabelText(it_.kind) as HTMLSelectElement).value).toBe("research_center");
  });

  it("keeps My opportunities for owners only, also for an admin", async () => {
    state.user = ADMIN;
    state.request.mockResolvedValue(ITU);
    render(<MyOpportunitiesPage />);
    expect(await screen.findByText(t.ownersOnly)).toBeTruthy();
    expect(screen.queryByRole("button", { name: it_.save })).toBeNull();
  });
});

describe("the owner's institution", () => {
  const it_ = t.institution;
  const INFO = { kind: "hospital", city: "Ankara", website: "https://hastane.example.test", about: "A research hospital." };

  function serve(mine: unknown, saved?: unknown) {
    state.request.mockImplementation(async (path: string, options?: { method?: string }) => {
      if (path === "/institutions/mine") return mine;
      if (path === `/institutions/${ITU.id}` && options?.method === "PATCH") {
        if (saved instanceof Error) throw saved;
        return saved;
      }
      return { items: [] };
    });
  }

  it("lets the owner describe the institution that verified them", async () => {
    serve(ITU, { ...ITU, ...INFO });
    render(<MyOpportunitiesPage />);
    const editor = await screen.findByRole("region", { name: `${it_.editTitle}: ${ITU.name}` });
    fireEvent.change(within(editor).getByLabelText(it_.kind), { target: { value: "hospital" } });
    fireEvent.change(within(editor).getByLabelText(it_.city), { target: { value: " Ankara " } });
    fireEvent.change(within(editor).getByLabelText(it_.website), { target: { value: INFO.website } });
    fireEvent.change(within(editor).getByLabelText(it_.about), { target: { value: INFO.about } });
    fireEvent.click(within(editor).getByRole("button", { name: it_.save }));
    expect(await within(editor).findByText(it_.saved)).toBeTruthy();
    expect(state.request).toHaveBeenCalledWith(`/institutions/${ITU.id}`, {
      method: "PATCH",
      body: { kind: "hospital", city: "Ankara", website: INFO.website, about: INFO.about },
    });
  });

  it("says when the institution could not be saved", async () => {
    serve({ ...ITU, ...INFO }, new Error("422"));
    render(<MyOpportunitiesPage />);
    const editor = await screen.findByRole("region", { name: `${it_.editTitle}: ${ITU.name}` });
    expect((within(editor).getByLabelText(it_.city) as HTMLInputElement).value).toBe("Ankara");
    fireEvent.change(within(editor).getByLabelText(it_.city), { target: { value: "" } });
    fireEvent.click(within(editor).getByRole("button", { name: it_.save }));
    expect(await within(editor).findByText(it_.saveError)).toBeTruthy();
    expect(state.request.mock.calls.at(-1)?.[1].body.city).toBeNull();
  });

  it("is hidden for an account without an institution", async () => {
    serve(null);
    render(<MyOpportunitiesPage />);
    expect(await screen.findByText(t.empty)).toBeTruthy();
    expect(screen.queryByRole("button", { name: it_.save })).toBeNull();
  });

  it("is shown to students on every opportunity of the institution", async () => {
    state.user = null;
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) =>
      String(input).endsWith("/institutions")
        ? json(200, { items: [{ ...ITU, ...INFO }] })
        : json(200, opportunity({ status: "open" })),
    ) as typeof fetch;
    render(<OpportunityPage />);
    const about = await screen.findByRole("region", { name: it_.aboutTitle(ITU.name) });
    expect(within(about).getByText(`${it_.kinds.hospital} · Ankara`)).toBeTruthy();
    expect(within(about).getByText(INFO.about)).toBeTruthy();
    expect(within(about).getByRole("link", { name: INFO.website }).getAttribute("rel")).toContain("noopener");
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
    expect(screen.getByText("İngilizce (EN) ≥ B2")).toBeTruthy();
    // One badge per level: r1 is required, r2 (a plus with weight 2) preferred.
    expect(screen.getByText(t.importanceBadges.required)).toBeTruthy();
    expect(screen.getByText(t.importanceBadges.preferred)).toBeTruthy();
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
