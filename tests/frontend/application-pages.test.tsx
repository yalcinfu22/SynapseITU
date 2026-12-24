// WBS-6.1 application and interest request pages (UC-09, UC-10, UI-05, UI-06, UI-09;
// FR-30 to FR-33): applying from the opportunity page with the server's eligibility answer,
// the student's applications and withdrawal, the owner's applicants and decisions, and
// interest requests. Texts: i18n/resources/applications.ts.
import { cleanup, fireEvent, render as renderBase, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ApplicationsPage from "@/app/applications/page";
import InterestRequestsPage from "@/app/interest-requests/page";
import OpportunityPage from "@/app/opportunities/[id]/page";
import ManageOpportunityPage from "@/app/owner/opportunities/[id]/page";
import { DEFAULT_LANGUAGE, LanguageProvider } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/applications";
import { texts as rankingTexts } from "@/i18n/resources/candidate-ranking";
import { ApiRequestError } from "@/lib/api";
import { eligibilityProblems, interestSide, shortId, type InterestRequest } from "@/lib/applications";

const t = texts[DEFAULT_LANGUAGE];

const state = vi.hoisted(() => ({
  user: null as null | { id: string; role: string; verified: boolean; suspended: boolean },
  request: vi.fn(),
  params: { id: "opp-1" } as Record<string, string>,
}));

vi.mock("@/components/auth-provider", async (original) => ({
  ...(await original<object>()),
  useAuth: () => ({ user: state.user, ready: true, request: state.request }),
}));

vi.mock("next/navigation", async (importOriginal) => ({
  ...(await importOriginal<typeof import("next/navigation")>()),
  useRouter: () => ({ push: vi.fn() }),
  useParams: () => state.params,
  usePathname: () => "/",
}));

const STUDENT = { id: "student-1", role: "student", verified: true, suspended: false };
const OWNER = { id: "owner-1", role: "owner", verified: true, suspended: false };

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
    institution_id: "inst",
    title: "Vision lab assistant",
    description: "Segmentation models.",
    deadline: "2027-01-31T12:00:00+00:00",
    status: "open",
    requirements: [
      { id: "req-python", rule_type: "skill", threshold: { skill: "Python" }, must_have: true, weight: 1 },
      { id: "req-english", rule_type: "language", threshold: { code: "en", min: "C1" }, must_have: true, weight: 1 },
    ],
    published_at: "2026-12-10T10:00:00+00:00",
    created_at: "2026-12-10T10:00:00+00:00",
    updated_at: "2026-12-10T10:00:00+00:00",
    ...fields,
  };
}

function application(fields: Record<string, unknown> = {}) {
  return {
    id: "app-1",
    opportunity_id: "opp-1",
    student_id: "5f0c1e2a-0000-4000-8000-000000000001",
    status: "submitted",
    created_at: "2026-12-16T10:00:00+00:00",
    updated_at: "2026-12-16T10:00:00+00:00",
    history: [{ previous_status: null, new_status: "submitted", actor_id: "student-1", occurred_at: "2026-12-16T10:00:00+00:00" }],
    ...fields,
  };
}

function interest(fields: Partial<InterestRequest> = {}): InterestRequest {
  return {
    id: "ir-1",
    opportunity_id: "opp-1",
    student_id: "student-1",
    owner_id: "owner-1",
    initiator: "owner",
    message: "Would you like to join?",
    status: "pending",
    created_at: "2026-12-16T10:00:00+00:00",
    updated_at: "2026-12-16T10:00:00+00:00",
    decided_at: null,
    ...fields,
  };
}

/** Answers by path; `extra` overrides or adds routes. */
function routes(extra: Record<string, (options?: { method?: string; body?: Record<string, unknown> }) => unknown> = {}) {
  state.request.mockImplementation(async (path: string, options?: { method?: string; body?: Record<string, unknown> }) => {
    for (const [suffix, answer] of Object.entries(extra)) {
      if (!path.endsWith(suffix)) continue;
      const value = answer(options); // undefined: not this request (e.g. a GET of a POST route)
      if (value instanceof Error) throw value;
      if (value !== undefined) return value;
    }
    if (path === "/opportunities/opp-1") return opportunity();
    throw new ApiRequestError(404, "not_found");
  });
}

async function openDialog(): Promise<HTMLElement> {
  return waitFor(() => {
    const open = screen.getAllByRole("dialog", { hidden: true }).find((d) => d.hasAttribute("open"));
    if (!open) throw new Error("no open dialog");
    return open;
  });
}

beforeEach(() => {
  state.user = STUDENT;
  state.request = vi.fn();
  state.params = { id: "opp-1" };
  globalThis.fetch = vi.fn(async (input: RequestInfo | URL) =>
    String(input).endsWith("/institutions") ? json(200, { items: [] }) : json(200, opportunity()),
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

describe("helpers", () => {
  it("reads the requirements a not_eligible answer names", () => {
    expect(eligibilityProblems(["requirements.req-python", "requirements.x"])).toEqual({
      requirements: ["req-python", "x"], profile: false,
    });
    expect(eligibilityProblems(["profile"]).profile).toBe(true);
  });

  it("tells the sender from the receiver", () => {
    expect(interestSide(interest(), "owner-1")).toBe("sender");
    expect(interestSide(interest(), "student-1")).toBe("receiver");
    expect(interestSide(interest({ initiator: "student" }), "student-1")).toBe("sender");
    expect(interestSide(interest(), "someone")).toBeNull();
  });
});

describe("applying on the opportunity page (FR-30)", () => {
  it("applies and shows the application with a link to My applications", async () => {
    routes({ "/opportunities/opp-1/applications": (o) => (o?.method === "POST" ? application() : undefined) });
    render(<OpportunityPage />);
    fireEvent.click(await screen.findByRole("button", { name: t.apply }));
    expect(await screen.findByText(t.applied)).toBeTruthy();
    expect(screen.getByText(t.status.submitted)).toBeTruthy();
    expect(screen.getByRole("link", { name: t.myApplicationsLink }).getAttribute("href")).toBe("/applications");
    expect(state.request).toHaveBeenCalledWith("/opportunities/opp-1/applications", { method: "POST" });
    // Focus moves in a React effect after the answer renders.
    await waitFor(() => expect(document.activeElement).toBe(screen.getByText(t.applied).closest("[role=status]")));
  });

  it("names the must-have requirements that block the application", async () => {
    routes({
      "/opportunities/opp-1/applications": () =>
        new ApiRequestError(409, "not_eligible", ["requirements.req-english"]),
    });
    render(<OpportunityPage />);
    fireEvent.click(await screen.findByRole("button", { name: t.apply }));
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText(t.notEligible)).toBeTruthy();
    expect(within(alert).getByText(/İngilizce \(EN\) ≥ C1/)).toBeTruthy();
    expect(within(alert).queryByText(/Python/)).toBeNull();
  });

  it.each([
    [new ApiRequestError(409, "not_eligible", ["profile"]), t.completeProfile],
    [new ApiRequestError(503, "not_configured"), t.profilesNotReady],
    [new ApiRequestError(409, "opportunity_not_open"), t.notOpen],
    [new ApiRequestError(500, "internal_error"), t.applyError],
  ])("explains a refused application", async (error, message) => {
    routes({ "/opportunities/opp-1/applications": () => error });
    render(<OpportunityPage />);
    fireEvent.click(await screen.findByRole("button", { name: t.apply }));
    expect(await screen.findByText(message)).toBeTruthy();
  });

  it.each([
    [null, t.loginToApply],
    [{ ...STUDENT, verified: false }, t.verifyToApply],
    [{ ...OWNER, id: "other-owner" }, t.studentsOnly],
  ])("tells who cannot apply, without calling the server", async (user, message) => {
    state.user = user;
    routes();
    render(<OpportunityPage />);
    expect(await screen.findByText(new RegExp(message.slice(0, 20)))).toBeTruthy();
    expect(screen.queryByRole("button", { name: t.apply })).toBeNull();
    expect(state.request.mock.calls.some(([, o]) => o?.method === "POST")).toBe(false);
  });

  it("shows no apply panel to the opportunity's own owner", async () => {
    state.user = OWNER;
    routes();
    render(<OpportunityPage />);
    expect(await screen.findByRole("heading", { name: "Vision lab assistant" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: t.applyTitle })).toBeNull();
  });

  it("does not offer applying to a closed opportunity", async () => {
    routes({ "/opportunities/opp-1": () => opportunity({ status: "closed" }) });
    render(<OpportunityPage />);
    expect(await screen.findByText(new RegExp(t.notOpen))).toBeTruthy();
    expect(screen.queryByRole("button", { name: t.apply })).toBeNull();
  });

  it("sends an interest request with its message (FR-33)", async () => {
    routes({ "/opportunities/opp-1/interest-requests": () => interest({ initiator: "student" }) });
    render(<OpportunityPage />);
    fireEvent.change(await screen.findByLabelText(t.message), { target: { value: " Hello " } });
    fireEvent.click(screen.getByRole("button", { name: t.sendInterest }));
    const sent = await screen.findByText(new RegExp(t.sent.slice(0, 20)));
    await waitFor(() => expect(document.activeElement).toBe(sent.closest("[role=status]")));
    expect(state.request).toHaveBeenCalledWith("/opportunities/opp-1/interest-requests", {
      method: "POST", body: { message: "Hello" },
    });
  });
});

describe("members on the opportunity page (FR-50)", () => {
  it("shows a student who is not a member only how many students work in it", async () => {
    routes({ "/opportunities/opp-1/members": () => ({ count: 3, members: null }) });
    render(<OpportunityPage />);
    expect(await screen.findByText(t.membersCount(3))).toBeTruthy();
    expect(screen.getByText(t.membersHidden)).toBeTruthy();
    expect(state.request).toHaveBeenCalledWith("/opportunities/opp-1/members");
  });

  it("asks without a session when nobody is signed in", async () => {
    state.user = null;
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/members")) return json(200, { count: 0, members: null });
      return url.endsWith("/institutions") ? json(200, { items: [] }) : json(200, opportunity());
    }) as typeof fetch;
    render(<OpportunityPage />);
    expect(await screen.findByText(t.noMembers)).toBeTruthy();
    expect(state.request).not.toHaveBeenCalledWith("/opportunities/opp-1/members");
  });
});

describe("my applications (FR-31, FR-32)", () => {
  it("lists applications with titles and history, and withdraws after confirmation", async () => {
    routes({
      "/applications/mine": () => ({ items: [application(), application({ id: "app-2", status: "accepted" })] }),
      "/applications/app-1/status": (o) => application({ status: o?.body?.status }),
    });
    render(<ApplicationsPage />);
    expect((await screen.findAllByRole("heading", { name: "Vision lab assistant" })).length).toBe(2);
    expect(screen.getByText(t.status.accepted)).toBeTruthy();
    const withdraw = screen.getAllByRole("button", { name: t.withdraw });
    expect(withdraw).toHaveLength(1); // a decided application cannot be withdrawn

    fireEvent.click(withdraw[0]);
    const dialog = await openDialog();
    fireEvent.click(within(dialog).getByRole("button", { name: t.withdraw, hidden: true }));
    expect(await screen.findByText(t.withdrawn)).toBeTruthy();
    expect(state.request).toHaveBeenCalledWith("/applications/app-1/status", {
      method: "POST", body: { status: "withdrawn" },
    });
    expect(screen.getAllByText(t.status.withdrawn).length).toBeGreaterThan(0);
  });

  it("is for students only", async () => {
    state.user = OWNER;
    render(<ApplicationsPage />);
    expect(await screen.findByText(t.studentsOnly)).toBeTruthy();
    expect(state.request).not.toHaveBeenCalled();
  });
});

describe("the owner's applicants (FR-31)", () => {
  beforeEach(() => { state.user = OWNER; });

  it("moves an application to under review at once and asks before accepting", async () => {
    routes({
      "/opportunities/opp-1/applications": () => ({ items: [application()] }),
      "/applications/app-1/status": (o) => application({ status: o?.body?.status }),
    });
    render(<ManageOpportunityPage />);
    fireEvent.click(await screen.findByRole("button", { name: t.setStatus.under_review }));
    expect(await screen.findByText(t.statusChanged)).toBeTruthy();
    expect(state.request).toHaveBeenCalledWith("/applications/app-1/status", {
      method: "POST", body: { status: "under_review" },
    });
    // The pressed button was disabled and is gone: the focus is on the text of the result.
    await waitFor(() => expect(document.activeElement).toBe(screen.getByText(t.statusChanged)));
    (document.activeElement as HTMLElement).blur();

    fireEvent.click(screen.getByRole("button", { name: t.setStatus.accepted }));
    const dialog = await openDialog();
    expect(within(dialog).getByText(t.decisionMessage)).toBeTruthy();
    fireEvent.click(within(dialog).getByRole("button", { name: t.setStatus.accepted, hidden: true }));
    await waitFor(() => expect(state.request).toHaveBeenCalledWith("/applications/app-1/status", {
      method: "POST", body: { status: "accepted" },
    }));
    // The same after the confirm dialog.
    await waitFor(() => expect(document.activeElement).toBe(screen.getByText(t.statusChanged)));
  });

  it("sends an interest request to an applicant", async () => {
    routes({
      "/opportunities/opp-1/applications": () => ({ items: [application()] }),
      "/opportunities/opp-1/interest-requests": () => interest(),
    });
    render(<ManageOpportunityPage />);
    fireEvent.click(await screen.findByRole("button", { name: t.sendInterest }));
    expect(await screen.findByText(t.invited)).toBeTruthy();
    expect(state.request).toHaveBeenCalledWith("/opportunities/opp-1/interest-requests", {
      method: "POST", body: { student_id: application().student_id },
    });
  });

  it("shows each applicant's name and the members with their names", async () => {
    routes({
      "/opportunities/opp-1/applications": () => ({ items: [application({ student_name: "Ayşe Yılmaz" })] }),
      "/opportunities/opp-1/members": () => ({ count: 1, members: [{ name: "Mehmet Demir", since: "2026-12-20" }] }),
    });
    render(<ManageOpportunityPage />);
    expect(await screen.findByRole("heading", { name: "Ayşe Yılmaz" })).toBeTruthy();
    expect(await screen.findByText("Mehmet Demir")).toBeTruthy();
    expect(screen.getByText(t.membersCount(1))).toBeTruthy();
    expect(screen.getByText(t.memberSince("20 Aralık 2026"))).toBeTruthy();
  });

  it("keeps the applicant's name after a status change, whose answer has no name", async () => {
    routes({
      "/opportunities/opp-1/applications": () => ({ items: [application({ student_name: "Ayşe Yılmaz" })] }),
      "/applications/app-1/status": () => application({ status: "under_review" }),
    });
    render(<ManageOpportunityPage />);
    fireEvent.click(await screen.findByRole("button", { name: t.setStatus.under_review }));
    expect(await screen.findByText(t.statusChanged)).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Ayşe Yılmaz" })).toBeTruthy();
    expect(screen.getByText(t.status.under_review)).toBeTruthy();
  });

  it("shows the new member without a reload after an acceptance", async () => {
    let accepted = false;
    routes({
      "/opportunities/opp-1/applications": () => ({ items: [application({ student_name: "Ayşe Yılmaz" })] }),
      "/opportunities/opp-1/members": () => (accepted
        ? { count: 1, members: [{ name: "Ayşe Yılmaz", since: "2026-12-23" }] }
        : { count: 0, members: [] }),
      "/applications/app-1/status": () => { accepted = true; return application({ status: "accepted" }); },
    });
    render(<ManageOpportunityPage />);
    expect(await screen.findByText(t.noMembers)).toBeTruthy();

    fireEvent.click(await screen.findByRole("button", { name: t.setStatus.accepted }));
    const dialog = await openDialog();
    fireEvent.click(within(dialog).getByRole("button", { name: t.setStatus.accepted, hidden: true }));

    expect(await screen.findByText(t.membersCount(1))).toBeTruthy();
    const members = screen.getByRole("region", { name: t.membersTitle });
    expect(within(members).getByText("Ayşe Yılmaz")).toBeTruthy();
    expect(screen.queryByText(t.noMembers)).toBeNull();
  });

  it("shows the members after an acceptance also when the first read of them failed", async () => {
    let accepted = false;
    routes({
      "/opportunities/opp-1/applications": () => ({ items: [application({ student_name: "Ayşe Yılmaz" })] }),
      "/opportunities/opp-1/members": () => (accepted
        ? { count: 1, members: [{ name: "Ayşe Yılmaz", since: "2026-12-23" }] }
        : new ApiRequestError(503, "not_configured")),
      "/applications/app-1/status": () => { accepted = true; return application({ status: "accepted" }); },
    });
    render(<ManageOpportunityPage />);
    await waitFor(() => expect(state.request).toHaveBeenCalledWith("/opportunities/opp-1/members"));
    expect(screen.queryByRole("heading", { name: t.membersTitle })).toBeNull();

    fireEvent.click(await screen.findByRole("button", { name: t.setStatus.accepted }));
    const dialog = await openDialog();
    fireEvent.click(within(dialog).getByRole("button", { name: t.setStatus.accepted, hidden: true }));

    expect(await screen.findByText(t.membersCount(1))).toBeTruthy();
    expect(within(screen.getByRole("region", { name: t.membersTitle })).getByText("Ayşe Yılmaz")).toBeTruthy();
  });

  it("falls back to the numbered label when a name is missing and hides members on a bad answer", async () => {
    routes({
      "/opportunities/opp-1/applications": () => ({ items: [application()] }),
      "/opportunities/opp-1/members": () => ({ unexpected: true }),
    });
    render(<ManageOpportunityPage />);
    expect(await screen.findByRole("heading", { name: /^Başvuran 1/ })).toBeTruthy();
    await waitFor(() => expect(state.request).toHaveBeenCalledWith("/opportunities/opp-1/members"));
    expect(screen.queryByRole("heading", { name: t.membersTitle })).toBeNull();
  });

  it("shows no applicants section for a draft", async () => {
    routes({ "/opportunities/opp-1": () => opportunity({ status: "draft" }) });
    render(<ManageOpportunityPage />);
    expect(await screen.findAllByText(/Vision lab assistant/)).toBeTruthy();
    expect(screen.queryByRole("heading", { name: t.applicantsTitle })).toBeNull();
    expect(screen.queryByRole("heading", { name: rankingTexts[DEFAULT_LANGUAGE].title })).toBeNull();
  });

  it("ranks the applicants with AI and names them as the list does (WBS-8.4, UC-11)", async () => {
    const second = application({ id: "app-2", student_id: "9a1b2c3d-0000-4000-8000-000000000002" });
    routes({
      "/opportunities/opp-1/applications": () => ({ items: [application(), second] }),
      "/opportunities/opp-1/candidate-ranking": (o) =>
        o?.method === "POST"
          ? {
              outcome: "ok",
              mode: "llm",
              candidates: [
                {
                  application_id: "app-2",
                  score: 90,
                  evidence: [{ requirement_id: "req-python", phrase: "Python" }],
                  with_evidence: ["req-python"],
                  without_evidence: ["req-english"],
                  not_ranked: null,
                },
                {
                  application_id: "app-1",
                  score: null,
                  evidence: [],
                  with_evidence: [],
                  without_evidence: [],
                  not_ranked: "no_summary",
                },
              ],
            }
          : undefined,
    });
    const r = rankingTexts[DEFAULT_LANGUAGE];
    render(<ManageOpportunityPage />);
    const secondName = t.applicant(2, shortId(second.student_id));
    expect(await screen.findByText(secondName)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: r.rank }));
    const ranked = await screen.findByRole("listitem", { name: secondName });
    expect(within(ranked).getByText("90")).toBeTruthy();
    // The evidence is shown next to the requirement as the page writes it.
    expect(within(ranked).getByText("Python:")).toBeTruthy();
    expect(within(ranked).getByText(/\(EN\) ≥ C1/)).toBeTruthy();
    const rest = screen.getByRole("region", { name: r.notRankedTitle });
    expect(within(rest).getByText(t.applicant(1, shortId(application().student_id)))).toBeTruthy();
    expect(state.request).toHaveBeenCalledWith("/opportunities/opp-1/candidate-ranking", {
      method: "POST",
      timeoutMs: 150_000,
    });
  });
});

describe("interest requests (FR-33)", () => {
  it("lets the receiver accept or decline a pending request", async () => {
    routes({
      "/interest-requests/mine": () => ({ items: [interest()] }),
      "/interest-requests/ir-1/decision": (o) => interest({ status: o?.body?.decision as InterestRequest["status"] }),
    });
    render(<InterestRequestsPage />);
    expect(await screen.findByText(t.receivedByYou, { exact: false })).toBeTruthy();
    expect(screen.queryByRole("button", { name: t.withdrawRequest })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: t.accept }));
    expect(await screen.findByText(t.decided)).toBeTruthy();
    expect(state.request).toHaveBeenCalledWith("/interest-requests/ir-1/decision", {
      method: "POST", body: { decision: "accepted" },
    });
    expect(screen.queryByRole("button", { name: t.accept })).toBeNull(); // no longer pending
  });

  it("lets the sender withdraw, and shows answered requests without actions", async () => {
    state.user = OWNER;
    routes({
      "/interest-requests/mine": () => ({
        items: [interest(), interest({ id: "ir-2", status: "declined" })],
      }),
    });
    render(<InterestRequestsPage />);
    expect(await screen.findAllByRole("button", { name: t.withdrawRequest })).toHaveLength(1);
    expect(screen.queryByRole("button", { name: t.accept })).toBeNull();
    expect(screen.getByText(t.interestStatus.declined)).toBeTruthy();
  });

  it("names the other person and shows their e-mail once the request is accepted", async () => {
    routes({
      "/interest-requests/mine": () => ({
        items: [interest({ other_party: { name: "Owner Person", email: null } })],
      }),
      "/interest-requests/ir-1/decision": () => interest({
        status: "accepted", other_party: { name: "Owner Person", email: "owner@itu.edu.tr" },
      }),
    });
    render(<InterestRequestsPage />);
    expect(await screen.findByText(t.withPerson("Owner Person"))).toBeTruthy();
    expect(screen.getByText(t.contactAfterAccept)).toBeTruthy();
    expect(screen.queryByRole("link", { name: "owner@itu.edu.tr" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: t.accept }));
    const mail = await screen.findByRole("link", { name: "owner@itu.edu.tr" });
    expect(mail.getAttribute("href")).toBe("mailto:owner@itu.edu.tr");
    expect(screen.getByText(t.contactShared)).toBeTruthy();
    expect(screen.queryByText(t.contactAfterAccept)).toBeNull();
  });

  it("explains a request that was answered meanwhile", async () => {
    routes({
      "/interest-requests/mine": () => ({ items: [interest()] }),
      "/interest-requests/ir-1/decision": () => new ApiRequestError(409, "invalid_status_change"),
    });
    render(<InterestRequestsPage />);
    fireEvent.click(await screen.findByRole("button", { name: t.decline }));
    expect(await screen.findByText(t.decideError.invalid_status_change)).toBeTruthy();
  });
});

describe("logging out or switching accounts (review of #166)", () => {
  const never = () => new Promise<never>(() => {});
  const OTHER = { ...STUDENT, id: "student-2" };

  it("does not show one student's application result to the next", async () => {
    routes({ "/opportunities/opp-1/applications": () => application() });
    const view = render(<OpportunityPage />);
    fireEvent.click(await screen.findByRole("button", { name: t.apply }));
    expect(await screen.findByText(t.applied)).toBeTruthy();

    state.user = OTHER;
    view.rerender(<OpportunityPage />);
    expect(screen.queryByText(t.applied)).toBeNull();
    expect(await screen.findByRole("button", { name: t.apply })).toBeTruthy();
  });

  it("does not show one user's applications or interest requests to the next", async () => {
    routes({
      "/applications/mine": () => ({ items: [application()] }),
      "/interest-requests/mine": () => ({ items: [interest()] }),
    });
    const applications = render(<ApplicationsPage />);
    const requests = render(<InterestRequestsPage />);
    expect(await screen.findByText(t.status.submitted)).toBeTruthy();
    expect(await screen.findByText("Would you like to join?")).toBeTruthy();

    state.request.mockImplementation(never);
    state.user = OTHER;
    applications.rerender(<ApplicationsPage />);
    requests.rerender(<InterestRequestsPage />);
    expect(screen.queryByText(t.status.submitted)).toBeNull();
    expect(screen.queryByText("Would you like to join?")).toBeNull();
  });
});
