// WBS-9.1 board pages (UC-12, UC-13, UI-07; FR-46 to FR-51): reading boards and threads
// without an account, the tabs, posting and replying, votes, the best answer and reports.
// Texts: i18n/resources/boards.ts.
import { cleanup, fireEvent, render as renderBase, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import BoardsPage from "@/app/boards/page";
import ThreadPage from "@/app/posts/[id]/page";
import { DEFAULT_LANGUAGE, LanguageProvider } from "@/i18n/language-provider";
import { boostTexts } from "@/i18n/resources/question-boosts";
import { texts } from "@/i18n/resources/boards";
import { ApiRequestError } from "@/lib/api";

const t = texts[DEFAULT_LANGUAGE];

const state = vi.hoisted(() => ({
  user: null as null | { id: string; role: string; verified: boolean; suspended: boolean },
  request: vi.fn(),
  isCurrentIdentity: () => true,
  params: { id: "q1" } as Record<string, string>,
  search: new URLSearchParams(),
}));

vi.mock("@/components/auth-provider", async (original) => ({
  ...(await original<object>()),
  useAuth: () => ({ user: state.user, ready: true, request: state.request, isCurrentIdentity: state.isCurrentIdentity }),
}));

vi.mock("next/navigation", async (importOriginal) => ({
  ...(await importOriginal<typeof import("next/navigation")>()),
  useParams: () => state.params,
  useSearchParams: () => state.search,
  usePathname: () => "/boards",
}));

const ASKER = { id: "asker", role: "student", verified: true, suspended: false };
const READER = { id: "reader", role: "student", verified: true, suspended: false };
const GENERAL = { id: "b1", scope: "general", institution_id: null, opportunity_id: null };

function render(ui: Parameters<typeof renderBase>[0]) {
  return renderBase(ui, { wrapper: LanguageProvider });
}

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function post(fields: Record<string, unknown> = {}) {
  return {
    id: "q1",
    board_id: "b1",
    kind: "question",
    parent_id: null,
    title: "Is the lab open to 2nd-years?",
    body: "I am in my second year.",
    author_id: "asker",
    author_role: "student",
    question_state: "open",
    owner_answer: false,
    accepted: false,
    score: 2,
    my_vote: null,
    member_label: null,
    created_at: "2026-12-16T10:00:00+00:00",
    updated_at: "2026-12-16T10:00:00+00:00",
    ...fields,
  };
}

const REPLIES = [
  post({ id: "r1", kind: "reply", parent_id: "q1", title: null, body: "Yes, it is.", author_id: "owner-1",
    author_role: "owner", owner_answer: true, score: 0 }),
  post({ id: "r2", kind: "reply", parent_id: "q1", title: null, body: "I joined last year.", author_id: "member",
    member_label: "former_member", score: 1 }),
  post({ id: "r3", kind: "reply", parent_id: "q1", title: null, body: "Old answer.", author_id: null, score: 0 }),
];

/** Public reads through fetch; `routes` answers the session's requests by path suffix. */
function serve(publicRoutes: Record<string, unknown>, routes: Record<string, (o?: { method?: string; body?: Record<string, unknown> }) => unknown> = {}) {
  globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    for (const [suffix, body] of Object.entries(publicRoutes)) {
      if (url.split("?")[0].endsWith(suffix)) return json(body === 404 ? 404 : 200, body === 404 ? {} : body);
    }
    return json(404, {});
  }) as typeof fetch;
  state.request.mockImplementation(async (path: string, options?: { method?: string; body?: Record<string, unknown> }) => {
    for (const [suffix, answer] of Object.entries(routes)) {
      if (!path.split("?")[0].endsWith(suffix)) continue;
      const value = answer(options);
      if (value instanceof Error) throw value;
      if (value !== undefined) return value;
    }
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
  state.user = null;
  state.request = vi.fn();
  state.params = { id: "q1" };
  state.search = new URLSearchParams();
  Object.defineProperty(HTMLDialogElement.prototype, "showModal", {
    configurable: true,
    value(this: HTMLDialogElement) { this.setAttribute("open", ""); },
  });
  Object.defineProperty(HTMLDialogElement.prototype, "close", {
    configurable: true,
    value(this: HTMLDialogElement) { this.removeAttribute("open"); },
  });
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(cleanup);

describe("reading a board (FR-46)", () => {
  it("shows active question boosts to a visitor without exposing private balances", async () => {
    serve({ "/boards/general": GENERAL, "/boards/b1/threads": { items: [
      { thread: post(), reply_count: 0, boost_credits: 7 },
      { thread: post({ id: "q2", title: "Closed", question_state: "closed" }), reply_count: 0, boost_credits: 8 },
    ] }, "/institutions": { items: [] } });
    render(<BoardsPage />);
    expect(await screen.findByText(boostTexts[DEFAULT_LANGUAGE].publicBoost(7))).toBeTruthy();
    expect(screen.queryByText(boostTexts[DEFAULT_LANGUAGE].publicBoost(8))).toBeNull();
  });

  it("shows the general board's questions to a visitor, without an account", async () => {
    serve({ "/boards/general": GENERAL, "/boards/b1/threads": { items: [{ thread: post(), reply_count: 3 }] }, "/institutions": { items: [] } });
    render(<BoardsPage />);
    expect(await screen.findByRole("heading", { level: 1, name: t.generalTitle })).toBeTruthy();
    const link = await screen.findByRole("link", { name: "Is the lab open to 2nd-years?" });
    expect(link.getAttribute("href")).toBe("/posts/q1");
    expect(screen.getByText(`${t.score(2)} · ${t.replies(3)}`)).toBeTruthy();
    expect(screen.getByText(t.loginToPost)).toBeTruthy(); // asked to log in instead of a form
    expect(state.request).not.toHaveBeenCalled();
    const url = String(vi.mocked(globalThis.fetch).mock.calls.find(([u]) => String(u).includes("/threads"))![0]);
    expect(url).toContain("kind=question");
  });

  it("links the institutions' boards from the general board (FR-46.1)", async () => {
    serve({
      "/boards/general": GENERAL,
      "/boards/b1/threads": { items: [] },
      "/institutions": { items: [{ id: "itu", name: "İTÜ" }] },
    });
    render(<BoardsPage />);
    const link = await screen.findByRole("link", { name: "İTÜ" });
    expect(link.getAttribute("href")).toBe("/boards?institution=itu");
  });

  it("switches to the Discussions tab", async () => {
    serve({ "/boards/general": GENERAL, "/boards/b1/threads": { items: [] }, "/institutions": { items: [] } });
    render(<BoardsPage />);
    fireEvent.click(await screen.findByRole("tab", { name: t.tabs.discussion }));
    expect(await screen.findByText(t.emptyDiscussions)).toBeTruthy();
    expect(screen.getByRole("tab", { name: t.tabs.discussion }).getAttribute("aria-selected")).toBe("true");
    const urls = vi.mocked(globalThis.fetch).mock.calls.map(([u]) => String(u));
    expect(urls.some((u) => u.includes("kind=discussion"))).toBe(true);
  });

  it("opens an opportunity's board with its title", async () => {
    state.search = new URLSearchParams("opportunity=opp-1");
    serve({
      "/boards/opportunities/opp-1": { id: "b2", scope: "opportunity", institution_id: null, opportunity_id: "opp-1" },
      "/opportunities/opp-1": { title: "Vision lab assistant" },
      "/boards/b2/threads": { items: [] },
      "/institutions": { items: [] },
    });
    render(<BoardsPage />);
    expect(await screen.findByRole("heading", { level: 1, name: t.opportunityTitle("Vision lab assistant") })).toBeTruthy();
  });

  it("says when a board does not exist", async () => {
    state.search = new URLSearchParams("opportunity=missing");
    serve({ "/institutions": { items: [] } });
    render(<BoardsPage />);
    expect(await screen.findByText(t.boardMissing)).toBeTruthy();
  });
});

describe("posting (FR-47)", () => {
  it("asks a question and reloads the list", async () => {
    state.user = READER;
    let created = false;
    serve({ "/boards/general": GENERAL, "/institutions": { items: [] } }, {
      "/boards/b1/threads": (o) => {
        if (o?.method === "POST") { created = true; return post({ id: "q2", title: o.body?.title }); }
        return { items: created ? [{ thread: post({ id: "q2", title: "New question" }), reply_count: 0 }] : [] };
      },
    });
    render(<BoardsPage />);
    fireEvent.change(await screen.findByLabelText(new RegExp(t.title)), { target: { value: " New question " } });
    fireEvent.change(screen.getByLabelText(new RegExp(t.body)), { target: { value: "Details." } });
    fireEvent.click(screen.getByRole("button", { name: t.post }));
    expect(await screen.findByRole("link", { name: "New question" })).toBeTruthy();
    expect(state.request).toHaveBeenCalledWith("/boards/b1/threads", {
      method: "POST", body: { kind: "question", title: "New question", body: "Details." },
    });
  });

  it("keeps the text when posting fails", async () => {
    state.user = READER;
    serve({ "/boards/general": GENERAL, "/institutions": { items: [] } }, {
      "/boards/b1/threads": (o) => (o?.method === "POST" ? new ApiRequestError(503, "not_configured") : { items: [] }),
    });
    render(<BoardsPage />);
    fireEvent.change(await screen.findByLabelText(new RegExp(t.title)), { target: { value: "Kept" } });
    fireEvent.change(screen.getByLabelText(new RegExp(t.body)), { target: { value: "Kept text" } });
    fireEvent.click(screen.getByRole("button", { name: t.post }));
    expect(await screen.findByText(t.postError)).toBeTruthy();
    expect((screen.getByLabelText(new RegExp(t.body)) as HTMLTextAreaElement).value).toBe("Kept text");
  });

  it("asks an unverified user to verify instead of showing the form", async () => {
    state.user = { ...READER, verified: false };
    serve({ "/boards/general": GENERAL, "/institutions": { items: [] } }, { "/boards/b1/threads": () => ({ items: [] }) });
    render(<BoardsPage />);
    expect(await screen.findByText(t.verifyToPost)).toBeTruthy();
    expect(screen.queryByRole("button", { name: t.post })).toBeNull();
  });
});

describe("a thread (FR-48 to FR-51)", () => {
  it("shows a thread to a visitor with roles, labels and the owner's answer", async () => {
    serve({ "/posts/q1": { thread: post(), replies: REPLIES } });
    render(<ThreadPage />);
    expect(await screen.findByRole("heading", { level: 1, name: "Is the lab open to 2nd-years?" })).toBeTruthy();
    expect(screen.getByText(t.ownerAnswer)).toBeTruthy();
    expect(screen.getByText(t.memberLabels.former_member)).toBeTruthy();
    expect(screen.getByText(t.deletedAuthor)).toBeTruthy();
    expect(screen.getByText(t.roles.owner)).toBeTruthy();
    expect(screen.getAllByRole("button", { name: t.upvote }).every((b) => (b as HTMLButtonElement).disabled)).toBe(true);
    expect(screen.queryByRole("button", { name: t.accept })).toBeNull();
    expect(screen.getByText(t.loginToPost)).toBeTruthy();
  });

  it("votes, and the same vote again withdraws it", async () => {
    state.user = READER;
    let mine: 1 | null = null;
    serve({}, {
      "/posts/q1": () => ({ thread: post(), replies: [] }),
      "/posts/q1/votes": () => { mine = mine === 1 ? null : 1; return { post_id: "q1", score: mine ? 3 : 2, my_vote: mine }; },
    });
    render(<ThreadPage />);
    const up = await screen.findByRole("button", { name: t.upvote });
    fireEvent.click(up);
    expect(await screen.findByText(t.score(3))).toBeTruthy();
    expect(up.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(up);
    expect(await screen.findByText(t.score(2))).toBeTruthy();
    expect(up.getAttribute("aria-pressed")).toBe("false");
    expect(state.request).toHaveBeenCalledWith("/posts/q1/votes", { method: "POST", body: { value: 1 } });
  });

  it("does not let the author vote on their own post", async () => {
    state.user = ASKER;
    serve({}, { "/posts/q1": () => ({ thread: post(), replies: [] }) });
    render(<ThreadPage />);
    expect(((await screen.findByRole("button", { name: t.upvote })) as HTMLButtonElement).disabled).toBe(true);
  });

  it("lets the asker choose another user's reply as the best answer, after confirmation", async () => {
    state.user = ASKER;
    let accepted = false;
    serve({}, {
      "/posts/q1": () => ({ thread: post(), replies: REPLIES.map((r) => ({ ...r, accepted: accepted && r.id === "r2" })) }),
      "/posts/q1/accepted-answer": () => { accepted = true; return { question_id: "q1", answer_id: "r2" }; },
    });
    render(<ThreadPage />);
    const buttons = await screen.findAllByRole("button", { name: t.accept });
    expect(buttons).toHaveLength(2); // not on the deleted account's reply
    fireEvent.click(buttons[1]);
    const dialog = await openDialog();
    fireEvent.click(within(dialog).getByRole("button", { name: t.accept, hidden: true }));
    expect(await screen.findByText(t.accepted)).toBeTruthy();
    expect(state.request).toHaveBeenCalledWith("/posts/q1/accepted-answer", { method: "POST", body: { answer_id: "r2" } });
    await waitFor(() => expect(screen.queryByRole("button", { name: t.accept })).toBeNull());
    expect(screen.getByText(t.bestAnswer)).toBeTruthy();
  });

  it("offers the best-answer choice only to the asker", async () => {
    state.user = READER;
    serve({}, { "/posts/q1": () => ({ thread: post(), replies: REPLIES }) });
    render(<ThreadPage />);
    expect(await screen.findByText("Yes, it is.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: t.accept })).toBeNull();
  });

  it("reports a post with a reason, once", async () => {
    state.user = READER;
    serve({}, {
      "/posts/q1": () => ({ thread: post(), replies: [] }),
      "/posts/q1/reports": () => new ApiRequestError(409, "already_reported"),
    });
    render(<ThreadPage />);
    fireEvent.click(await screen.findByRole("button", { name: t.reportButton }));
    fireEvent.change(screen.getByLabelText(t.reportReason), { target: { value: "Spam" } });
    fireEvent.click(screen.getByRole("button", { name: t.sendReport }));
    expect(await screen.findByText(t.reportErrors.already_reported)).toBeTruthy();
    expect(state.request).toHaveBeenCalledWith("/posts/q1/reports", { method: "POST", body: { reason: "Spam" } });
  });

  it("sends a reply and shows it", async () => {
    state.user = READER;
    let replied = false;
    serve({}, {
      "/posts/q1": () => ({ thread: post(), replies: replied ? [post({ id: "r9", kind: "reply", parent_id: "q1", title: null, body: "Thanks!", author_id: "reader" })] : [] }),
      "/posts/q1/replies": () => { replied = true; return post({ id: "r9", kind: "reply" }); },
    });
    render(<ThreadPage />);
    fireEvent.change(await screen.findByLabelText(new RegExp(t.body)), { target: { value: "Thanks!" } });
    fireEvent.click(screen.getByRole("button", { name: t.replyButton }));
    expect(await screen.findByText("Thanks!", { selector: "p" })).toBeTruthy();
    expect(state.request).toHaveBeenCalledWith("/posts/q1/replies", { method: "POST", body: { body: "Thanks!" } });
  });

  it("says when the post does not exist or is hidden", async () => {
    serve({ "/posts/q1": 404 });
    render(<ThreadPage />);
    expect(await screen.findByText(t.threadMissing)).toBeTruthy();
  });
});

describe("logging out or switching accounts (review of #166)", () => {
  it("does not keep the reader's own vote after a logout", async () => {
    state.user = READER;
    serve({ "/posts/q1": { thread: post(), replies: [] } }, {
      "/posts/q1": () => ({ thread: post({ my_vote: 1 }), replies: [] }),
    });
    const view = render(<ThreadPage />);
    expect((await screen.findByRole("button", { name: t.upvote })).getAttribute("aria-pressed")).toBe("true");

    state.user = null;
    view.rerender(<ThreadPage />);
    expect(screen.queryByRole("button", { name: t.upvote })).toBeNull(); // loading again
    const up = await screen.findByRole("button", { name: t.upvote });
    expect(up.getAttribute("aria-pressed")).toBe("false");
    expect((up as HTMLButtonElement).disabled).toBe(true);
  });

  it("does not keep an unsent question for the next user", async () => {
    state.user = READER;
    serve({ "/boards/general": GENERAL, "/institutions": { items: [] } }, { "/boards/b1/threads": () => ({ items: [] }) });
    const view = render(<BoardsPage />);
    fireEvent.change(await screen.findByLabelText(new RegExp(t.title)), { target: { value: "Private thought" } });

    state.user = ASKER;
    view.rerender(<BoardsPage />);
    const title = (await screen.findByLabelText(new RegExp(t.title))) as HTMLInputElement;
    expect(title.value).toBe("");
  });
});

describe("moving to another thread inside the app (review of #169)", () => {
  it("neither shows nor replies to the previous thread while the next one loads", async () => {
    state.user = READER;
    let releaseSecond: (value: unknown) => void = () => {};
    serve({}, {
      "/posts/q1": () => ({ thread: post(), replies: [] }),
      "/posts/q2": () => new Promise((resolve) => { releaseSecond = resolve; }),
      "/replies": () => post({ id: "r9", kind: "reply" }),
    });
    const view = render(<ThreadPage />);
    expect(await screen.findByRole("heading", { level: 1, name: "Is the lab open to 2nd-years?" })).toBeTruthy();

    state.params = { id: "q2" };
    view.rerender(<ThreadPage />);
    expect(screen.queryByRole("heading", { level: 1, name: "Is the lab open to 2nd-years?" })).toBeNull();
    expect(screen.queryByRole("button", { name: t.replyButton })).toBeNull();
    expect(screen.getByText(t.loading)).toBeTruthy();

    releaseSecond({ thread: post({ id: "q2", title: "Second thread" }), replies: [] });
    expect(await screen.findByRole("heading", { level: 1, name: "Second thread" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText(new RegExp(t.body)), { target: { value: "Hi" } });
    fireEvent.click(screen.getByRole("button", { name: t.replyButton }));
    await waitFor(() =>
      expect(state.request).toHaveBeenCalledWith("/posts/q2/replies", { method: "POST", body: { body: "Hi" } }),
    );
    expect(state.request).not.toHaveBeenCalledWith("/posts/q1/replies", expect.anything());
  });
});
