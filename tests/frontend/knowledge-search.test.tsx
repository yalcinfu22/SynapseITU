// WBS-10.1 knowledge search box (UC-14, FR-52, UI-07): linked snippets for anyone, "no answer
// found" with the offer to ask on the board, the word-only note, and errors.
// Texts: i18n/resources/knowledge-search.ts.
import { cleanup, fireEvent, render as renderBase, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import BoardsPage from "@/app/boards/page";
import { KnowledgeSearch } from "@/components/knowledge-search";
import { DEFAULT_LANGUAGE, LanguageProvider } from "@/i18n/language-provider";
import { texts as boardTexts } from "@/i18n/resources/boards";
import { texts } from "@/i18n/resources/knowledge-search";

const t = texts[DEFAULT_LANGUAGE];
const bt = boardTexts[DEFAULT_LANGUAGE];

const state = vi.hoisted(() => ({
  user: null as null | { id: string; role: string; verified: boolean; suspended: boolean },
  search: { items: [], mode: "hybrid", answer_found: false } as unknown,
  status: 200,
}));

vi.mock("@/components/auth-provider", async (original) => ({
  ...(await original<object>()),
  useAuth: () => ({ user: state.user, ready: true, request: vi.fn(async () => ({ items: [] })) }),
}));

vi.mock("next/navigation", async (importOriginal) => ({
  ...(await importOriginal<typeof import("next/navigation")>()),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/boards",
}));

function render(ui: Parameters<typeof renderBase>[0]) {
  return renderBase(ui, { wrapper: LanguageProvider });
}

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const SNIPPETS = {
  items: [
    { post_id: "r1", thread_id: "q1", board_id: "b1", kind: "reply", thread_title: "Robotics lab internship",
      excerpt: "Yes, the robotics lab takes 2nd-years.", link: "/posts/q1#post-r1" },
    { post_id: "q1", thread_id: "q1", board_id: "b1", kind: "question", thread_title: "Robotics lab internship",
      excerpt: "Can 2nd-years apply?", link: "/posts/q1#post-q1" },
  ],
  mode: "hybrid",
  answer_found: true,
};

beforeEach(() => {
  state.user = null;
  state.search = { items: [], mode: "hybrid", answer_found: false };
  state.status = 200;
  globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes("/knowledge-search")) return json(state.status, state.search);
    if (url.endsWith("/boards/general")) return json(200, { id: "b1", scope: "general", institution_id: null, opportunity_id: null });
    if (url.includes("/threads")) return json(200, { items: [] });
    if (url.endsWith("/institutions")) return json(200, { items: [] });
    return json(404, {});
  }) as typeof fetch;
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(cleanup);

function ask(question: string) {
  fireEvent.change(screen.getByLabelText(t.label), { target: { value: question } });
  fireEvent.click(screen.getByRole("button", { name: t.search }));
}

describe("searching past answers (FR-52)", () => {
  it("shows snippets that link to their posts, for anyone", async () => {
    state.search = SNIPPETS;
    render(<KnowledgeSearch />);
    ask("  Does the robotics lab accept 2nd-years?  ");
    expect(await screen.findByText("Yes, the robotics lab takes 2nd-years.")).toBeTruthy();
    const links = screen.getAllByRole("link", { name: "Robotics lab internship" });
    expect(links.map((l) => l.getAttribute("href"))).toEqual(["/posts/q1#post-r1", "/posts/q1#post-q1"]);
    expect(screen.queryByText(t.wordsOnly)).toBeNull();
    const url = new URL(String(vi.mocked(globalThis.fetch).mock.calls[0][0]));
    expect(url.pathname).toBe("/knowledge-search");
    expect(url.searchParams.get("q")).toBe("Does the robotics lab accept 2nd-years?");
    expect(url.searchParams.get("limit")).toBe("5");
  });

  it("says when only words were matched (UC-14 E1)", async () => {
    state.search = { ...SNIPPETS, mode: "full_text" };
    render(<KnowledgeSearch />);
    ask("robotics lab");
    expect(await screen.findByText(t.wordsOnly)).toBeTruthy();
  });

  it("asks for a question before searching", async () => {
    render(<KnowledgeSearch />);
    ask("   ");
    expect(await screen.findByText(t.tooShort)).toBeTruthy();
    expect(globalThis.fetch).not.toHaveBeenCalled();
  });

  it.each([
    [503, t.unavailable],
    [500, t.error],
  ])("explains a failed search (HTTP %s)", async (status, message) => {
    state.status = status;
    state.search = { error: { code: "x", message: "x" } };
    render(<KnowledgeSearch />);
    ask("deadline");
    expect(await screen.findByText(message)).toBeTruthy();
  });
});

describe("no answer found (UC-14 A1)", () => {
  it("offers to ask on the board and fills the question into the form", async () => {
    state.user = { id: "student", role: "student", verified: true, suspended: false };
    render(<BoardsPage />);
    await screen.findByRole("tab", { name: bt.tabs.question });
    fireEvent.click(screen.getByRole("tab", { name: bt.tabs.discussion }));
    ask("Is there a dorm for interns?");
    fireEvent.click(await screen.findByRole("button", { name: t.askInstead }));

    expect(screen.getByText(t.noAnswer)).toBeTruthy();
    expect(screen.getByRole("tab", { name: bt.tabs.question }).getAttribute("aria-selected")).toBe("true");
    await waitFor(() =>
      expect((screen.getByLabelText(new RegExp(bt.title)) as HTMLInputElement).value)
        .toBe("Is there a dorm for interns?"),
    );
  });

  it("shows the search on the board page to a visitor too", async () => {
    render(<BoardsPage />);
    expect(await screen.findByRole("search")).toBeTruthy();
    ask("anything");
    expect(await screen.findByText(t.noAnswer)).toBeTruthy();
  });
});
