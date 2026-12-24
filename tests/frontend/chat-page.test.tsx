// WBS-10.3 chat page (UC-15, UI-08, FR-53, FR-54): questions, answers with source links,
// waiting, failures and the alternative flows. The page is frontend/src/app/chat/page.tsx;
// its texts are in the shared resources (i18n/resources/chat.ts, TR and EN).
import { cleanup, fireEvent, render as renderBase, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ChatPage from "@/app/chat/page";
import { DEFAULT_LANGUAGE, LanguageProvider, useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/chat";
import { apiFetch } from "@/lib/api";
import type { AuthenticatedRequestOptions } from "@/lib/browser-session";

const session = vi.hoisted(() => ({
  user: { id: "student", role: "student", verified: true, suspended: false, sessionGeneration: 1 } as
    null | { id: string; role: string; verified: boolean; suspended: boolean; sessionGeneration: number },
}));
vi.mock("@/components/auth-provider", () => ({
  useAuth: () => ({
    user: session.user, ready: true,
    isCurrentIdentity: (id: string, generation: number) =>
      session.user?.id === id && session.user.sessionGeneration === generation,
    request: (path: string, options: AuthenticatedRequestOptions) => apiFetch(path, {
      method: options.method,
      headers: { Authorization: "Bearer test-session", "Content-Type": "application/json" },
      body: "body" in options ? JSON.stringify(options.body) : undefined,
    }),
  }),
}));

const t = texts[DEFAULT_LANGUAGE];

function render(ui: Parameters<typeof renderBase>[0]) {
  return renderBase(ui, { wrapper: LanguageProvider });
}

type Json = Record<string, unknown>;

const LAB = { type: "lab", id: "r1", title: "Robotics Lab", source_url: "https://uni.test/r1" };
const OPPORTUNITY = { type: "opportunity", id: "o1", title: "Drone internship", source_url: null };

function reply(text: string, sources: Json[] = [LAB], kind = "answer"): Json {
  return {
    outcome: "ok",
    conversation_id: "c1",
    message: { kind, language: "en", text, sources },
  };
}

function json(status: number, body: Json): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function apiError(status: number, code: string): Response {
  return json(status, { error: { code, message: "Developer text that the page must not show." } });
}

/** The page starts an empty conversation before its first question (#95 review). */
function started(id = "c1"): () => Response {
  return () => json(201, { conversation_id: id });
}

let fetchMock: ReturnType<typeof vi.fn>;

/** The next requests answer with these responses, in order. */
function answers(...responses: Array<() => Response | Promise<Response>>) {
  for (const response of responses) fetchMock.mockImplementationOnce(async () => response());
}

/** The bodies of the questions (POST /chat/messages), in order. */
function sentBodies(): Json[] {
  return fetchMock.mock.calls
    .filter(([url]) => String(url).endsWith("/chat/messages"))
    .map(([, init]) => JSON.parse(String((init as RequestInit).body)));
}

function ask(text: string) {
  fireEvent.change(screen.getByLabelText(t.question), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: t.send }));
}

beforeEach(() => {
  session.user = { id: "student", role: "student", verified: true, suspended: false, sessionGeneration: 1 };
  fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.test");
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("questions and answers", () => {
  it("does not send requests for anonymous visitors", () => {
    session.user = null;
    render(<ChatPage />);
    expect(screen.getByText(t.errors.loginRequired)).toBeTruthy();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("clears private conversation content when the account changes", async () => {
    answers(started(), () => json(200, reply("Private answer")));
    const view = render(<ChatPage />);
    ask("Private question");
    await screen.findByText("Private answer");
    session.user = { ...session.user!, id: "another", sessionGeneration: 2 };
    view.rerender(<ChatPage />);
    expect(screen.queryByText("Private answer")).toBeNull();
    expect(screen.queryByText("Private question")).toBeNull();
  });

  it("sends the question and shows the answer with a link to its record", async () => {
    answers(started(), () => json(200, reply("Robotics Lab works on robots.")));
    render(<ChatPage />);
    ask("Which labs work on robotics?");

    expect(await screen.findByText("Robotics Lab works on robots.")).toBeTruthy();
    expect(screen.getByText("Which labs work on robotics?")).toBeTruthy();
    const link = screen.getByRole("link", { name: "Robotics Lab" });
    expect(link.getAttribute("href")).toBe("https://uni.test/r1");

    const [[startUrl, start], [url, init]] = fetchMock.mock.calls;
    expect(String(startUrl)).toBe("http://api.test/chat/conversations");
    expect((start as RequestInit).method).toBe("POST");
    expect(String(url)).toBe("http://api.test/chat/messages");
    expect((init as RequestInit).method).toBe("POST");
    expect(new Headers((init as RequestInit).headers).get("Authorization")).toBe("Bearer test-session");
    const [sent] = sentBodies();
    expect(sent.conversation_id).toBe("c1");
    expect(sent.text).toBe("Which labs work on robotics?");
    expect(String(sent.key)).toMatch(/^[0-9a-f-]{36}$/);
  });

  it("links an opportunity to its page on the platform", async () => {
    answers(started(), () => json(200, reply("There is a drone internship.", [OPPORTUNITY])));
    render(<ChatPage />);
    ask("Any drone internships?");
    const link = await screen.findByRole("link", { name: "Drone internship" });
    expect(link.getAttribute("href")).toBe("/opportunities/o1");
  });

  it("sends the next question in the same conversation", async () => {
    answers(
      started(),
      () => json(200, reply("Robotics Lab works on robots.")),
      () => json(200, reply("It has two open positions.")),
    );
    render(<ChatPage />);
    ask("Which labs work on robotics?");
    await screen.findByText("Robotics Lab works on robots.");
    ask("Does it have positions?");
    await screen.findByText("It has two open positions.");

    const [first, second] = sentBodies();
    expect(second.conversation_id).toBe("c1");
    expect(second.key).not.toBe(first.key);
    expect(fetchMock).toHaveBeenCalledTimes(3); // one start, two questions
  });

  it("shows that the assistant is writing while it waits", async () => {
    let finish: (response: Response) => void = () => {};
    answers(started(), () => new Promise<Response>((resolve) => (finish = resolve)));
    render(<ChatPage />);
    ask("Which labs work on robotics?");

    expect(await screen.findByText(t.writing)).toBeTruthy();
    expect((screen.getByRole("button", { name: t.send }) as HTMLButtonElement).disabled).toBe(true);
    finish(json(200, reply("Robotics Lab works on robots.")));
    await screen.findByText("Robotics Lab works on robots.");
    expect(screen.queryByText(t.writing)).toBeNull();
  });

  it("does not send an empty question", () => {
    render(<ChatPage />);
    fireEvent.change(screen.getByLabelText(t.question), { target: { value: "   " } });
    expect((screen.getByRole("button", { name: t.send }) as HTMLButtonElement).disabled).toBe(true);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("starts a new conversation", async () => {
    answers(
      started("c1"),
      () => json(200, reply("Robotics Lab works on robots.")),
      started("c2"),
      () => json(200, reply("Another answer.")),
    );
    render(<ChatPage />);
    ask("Which labs work on robotics?");
    await screen.findByText("Robotics Lab works on robots.");

    fireEvent.click(screen.getByRole("button", { name: t.newConversation }));
    expect(screen.queryByText("Robotics Lab works on robots.")).toBeNull();
    ask("Something else");
    await screen.findByText("Another answer.");
    expect(sentBodies()[1].conversation_id).toBe("c2");
  });
});

describe("a new conversation ignores the answers of the old one (#95 review)", () => {
  it("drops an answer that comes after the student started a new conversation", async () => {
    let finish: (response: Response) => void = () => {};
    answers(
      started("c1"),
      () => new Promise<Response>((resolve) => (finish = resolve)),
      started("c2"),
      () => json(200, reply("New answer.")),
    );
    render(<ChatPage />);
    ask("Old question");
    await screen.findByText(t.writing);

    fireEvent.click(screen.getByRole("button", { name: t.newConversation }));
    finish(json(200, reply("Old answer.")));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.queryByText("Old answer.")).toBeNull();
    expect(screen.queryByText(t.writing)).toBeNull();

    ask("New question");
    await screen.findByText("New answer.");
    expect(sentBodies()[1].conversation_id).toBe("c2");
    expect(screen.queryByText("Old question")).toBeNull();
  });

  it("drops an error of the old conversation", async () => {
    let finish: (response: Response) => void = () => {};
    answers(started("c1"), () => new Promise<Response>((resolve) => (finish = resolve)));
    render(<ChatPage />);
    ask("Old question");
    await screen.findByText(t.writing);

    fireEvent.click(screen.getByRole("button", { name: t.newConversation }));
    finish(apiError(503, "ai_unavailable"));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.queryByText(t.errors.ai_unavailable)).toBeNull();
  });
});

describe("failures keep the conversation (FR-54, UC-15 E1)", () => {
  it("shows an error, keeps the question and sends it again in the same conversation", async () => {
    answers(
      started(),
      () => apiError(503, "ai_unavailable"),
      () => json(200, reply("Robotics Lab works on robots.")),
    );
    render(<ChatPage />);
    ask("Which labs work on robotics?");

    expect(await screen.findByText(t.errors.ai_unavailable)).toBeTruthy();
    expect(screen.getByText("Which labs work on robotics?")).toBeTruthy();
    expect(screen.queryByText("Developer text that the page must not show.")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: t.tryAgain }));
    await screen.findByText("Robotics Lab works on robots.");
    expect(sentBodies()[1].text).toBe("Which labs work on robotics?");
    expect(sentBodies()[1].key).toBe(sentBodies()[0].key);
    // A failed first question keeps its conversation: no second conversation (#95 review).
    expect(sentBodies()[1].conversation_id).toBe("c1");
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(screen.getAllByText("Which labs work on robotics?")).toHaveLength(1);
  });

  it("asks the next question in the conversation of a failed first question", async () => {
    answers(
      started(),
      () => apiError(503, "ai_unavailable"),
      () => json(200, reply("Robotics Lab works on robots.")),
    );
    render(<ChatPage />);
    ask("Which labs work on robotics?");
    await screen.findByText(t.errors.ai_unavailable);
    ask("Any robotics labs?");
    await screen.findByText("Robotics Lab works on robots.");
    expect(sentBodies()[1].conversation_id).toBe("c1");
  });

  it.each([
    [401, "not_authenticated", "loginRequired"],
    [403, "not_verified", "notVerified"],
    [503, "not_configured", "notConfigured"],
    [500, "internal_error", "general"],
  ] as const)("shows the text for HTTP %i %s", async (status, code, key) => {
    answers(() => apiError(status, code));
    render(<ChatPage />);
    ask("Hello");
    expect(await screen.findByText(t.errors[key])).toBeTruthy();
  });
});

describe("alternative flows (FR-15, FR-59)", () => {
  it.each(["switch_off", "limit_reached", "conversation_full"] as const)(
    "shows the text of the outcome %s",
    async (outcome) => {
      answers(started(), () => json(200, { outcome, conversation_id: "c1", message: null }));
      render(<ChatPage />);
      ask("Hello");
      expect(await screen.findByText(t.outcomes[outcome])).toBeTruthy();
    },
  );
});

describe("runtime language switching (NFR-16, WBS-14.4)", () => {
  it("shows the page in English after the switch", () => {
    function English() {
      const { setLanguage } = useLanguage();
      return (
        <button type="button" onClick={() => setLanguage("en")}>
          EN
        </button>
      );
    }
    render(
      <>
        <English />
        <ChatPage />
      </>,
    );
    expect(screen.getByRole("heading", { name: texts.tr.title })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "EN" }));
    expect(screen.getByRole("heading", { name: texts.en.title })).toBeTruthy();
    expect(screen.getByLabelText(texts.en.question)).toBeTruthy();
  });
});

it("reuses the request key when retrying an uncertain transport error", async () => {
  answers(started(), () => { throw new TypeError("network failed"); }, () => json(200, reply("Recovered")));
  render(<ChatPage />);
  ask("Where can I research?");
  await screen.findByText(t.errors.general);
  fireEvent.click(screen.getByRole("button", { name: t.tryAgain }));
  await screen.findByText("Recovered");
  expect(sentBodies()[0]).toEqual(sentBodies()[1]);
});


describe("dummy university links", () => {
  it("uses the published browser address for the exact demo catalogue origin", async () => {
    const { sourceHref } = await import("@/lib/chat");
    expect(sourceHref({ ...LAB, source_url: "http://dummy-university:8000/labs/r1" }))
      .toBe("http://localhost:8001/labs/r1");
    expect(sourceHref({ ...LAB, source_url: "http://dummy-university:8000/admin" })).toBeNull();
    expect(sourceHref({ ...LAB, source_url: "https://uni.test/labs/r1" }))
      .toBe("https://uni.test/labs/r1");
  });
});
