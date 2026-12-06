// WBS-10.3 chat page (UC-15, UI-08, FR-53, FR-54): questions, answers with source links,
// waiting, failures and the alternative flows. The page is frontend/src/app/chat/page.tsx;
// its texts are in texts.ts (TR and EN).
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ChatPage from "@/app/chat/page";
import { LANG, texts } from "@/app/chat/texts";

const t = texts[LANG];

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

let fetchMock: ReturnType<typeof vi.fn>;

/** The next requests answer with these responses, in order. */
function answers(...responses: Array<() => Response | Promise<Response>>) {
  for (const response of responses) fetchMock.mockImplementationOnce(async () => response());
}

function sentBodies(): Json[] {
  return fetchMock.mock.calls.map(([, init]) => JSON.parse(String((init as RequestInit).body)));
}

function ask(text: string) {
  fireEvent.change(screen.getByLabelText(t.question), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: t.send }));
}

beforeEach(() => {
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
  it("sends the question and shows the answer with a link to its record", async () => {
    answers(() => json(200, reply("Robotics Lab works on robots.")));
    render(<ChatPage />);
    ask("Which labs work on robotics?");

    expect(await screen.findByText("Robotics Lab works on robots.")).toBeTruthy();
    expect(screen.getByText("Which labs work on robotics?")).toBeTruthy();
    const link = screen.getByRole("link", { name: "Robotics Lab" });
    expect(link.getAttribute("href")).toBe("https://uni.test/r1");

    const [[url, init]] = fetchMock.mock.calls;
    expect(String(url)).toBe("http://api.test/chat/messages");
    expect((init as RequestInit).method).toBe("POST");
    const [sent] = sentBodies();
    expect(sent.conversation_id).toBeNull();
    expect(sent.text).toBe("Which labs work on robotics?");
    expect(String(sent.key)).toMatch(/^[0-9a-f-]{36}$/);
  });

  it("links an opportunity to its page on the platform", async () => {
    answers(() => json(200, reply("There is a drone internship.", [OPPORTUNITY])));
    render(<ChatPage />);
    ask("Any drone internships?");
    const link = await screen.findByRole("link", { name: "Drone internship" });
    expect(link.getAttribute("href")).toBe("/opportunities/o1");
  });

  it("sends the next question in the same conversation", async () => {
    answers(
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
  });

  it("shows that the assistant is writing while it waits", async () => {
    let finish: (response: Response) => void = () => {};
    answers(() => new Promise<Response>((resolve) => (finish = resolve)));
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
      () => json(200, reply("Robotics Lab works on robots.")),
      () => json(200, reply("Another answer.")),
    );
    render(<ChatPage />);
    ask("Which labs work on robotics?");
    await screen.findByText("Robotics Lab works on robots.");

    fireEvent.click(screen.getByRole("button", { name: t.newConversation }));
    expect(screen.queryByText("Robotics Lab works on robots.")).toBeNull();
    ask("Something else");
    await screen.findByText("Another answer.");
    expect(sentBodies()[1].conversation_id).toBeNull();
  });
});

describe("failures keep the conversation (FR-54, UC-15 E1)", () => {
  it("shows an error, keeps the question and can send it again", async () => {
    answers(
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
    expect(screen.getAllByText("Which labs work on robotics?")).toHaveLength(1);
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
      answers(() => json(200, { outcome, conversation_id: null, message: null }));
      render(<ChatPage />);
      ask("Hello");
      expect(await screen.findByText(t.outcomes[outcome])).toBeTruthy();
    },
  );
});
