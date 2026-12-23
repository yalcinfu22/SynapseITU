import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import Home from "@/app/page";
import { LanguageProvider } from "@/i18n/language-provider";
import { LanguageSwitcher } from "@/components/layout/language-switcher";
import { ApiRequestError } from "@/lib/api";

type Student = {
  id: string;
  role: "student" | "owner" | "admin";
  sessionGeneration: number;
  verified: boolean;
  suspended: boolean;
};
const state = vi.hoisted(() => ({
  ready: true,
  unavailable: false,
  user: null as Student | null,
  request: vi.fn(),
  isCurrentIdentity: vi.fn(),
}));
vi.mock("@/components/auth-provider", () => ({ useAuth: () => state }));

const student = (id = "student-one", sessionGeneration = 1): Student => ({
  id, sessionGeneration, role: "student", verified: true, suspended: false,
});
const profile = (percentage: number) => ({
  completeness: { percentage, completed_sections: 3, total_sections: 4 },
});
const application = (id: string, date: string, status = "submitted") => ({
  id, opportunity_id: id, student_id: "student-one", status,
  created_at: date, updated_at: date, history: [],
});
function responses(path: string) {
  if (path === "/profiles/me") return Promise.resolve(profile(75));
  if (path === "/credits/ai-allowance") return Promise.resolve({ remaining_runs: 2, credit_balance: 10 });
  if (path === "/applications/mine") return Promise.resolve({ items: [
    application("older", "2026-10-01T00:00:00Z"),
    application("recent", "2026-12-18T00:00:00Z", "under_review"),
    application("second", "2026-12-16T00:00:00Z", "accepted"),
    application("third", "2026-12-12T00:00:00Z", "rejected"),
  ] });
  if (path === "/notifications/unread-count") return Promise.resolve({ count: 3 });
  if (path.startsWith("/opportunities/")) return Promise.resolve({ title: path.slice(15) });
  return Promise.reject(new Error("Unexpected request"));
}
function view() {
  return <LanguageProvider initialLanguage="en"><LanguageSwitcher /><Home /></LanguageProvider>;
}
beforeEach(() => {
  state.ready = true;
  state.unavailable = false;
  state.user = student();
  state.request.mockReset().mockImplementation(responses);
  state.isCurrentIdentity.mockReset().mockImplementation((id, generation, role) =>
    state.user?.id === id && state.user.sessionGeneration === generation &&
    state.user.role === role && state.user.verified && !state.user.suspended);
});
afterEach(cleanup);

describe("student dashboard", () => {
  it("shows actual profile, allowance, latest applications and unread count using authenticated reads", async () => {
    render(view());
    expect(screen.getByRole("heading", { name: "Student dashboard" })).toBeTruthy();
    expect(await screen.findByText("75%")).toBeTruthy();
    expect(screen.getByRole("progressbar", { name: "Profile progress" }).getAttribute("value")).toBe("75");
    const credits = screen.getByRole("heading", { name: "AI allowance" }).closest("section")!;
    expect(within(credits).getByText("2")).toBeTruthy();
    expect(within(credits).getByText("10")).toBeTruthy();
    expect(await screen.findByRole("link", { name: "recent" })).toBeTruthy();
    expect(screen.getByText("Under review")).toBeTruthy();
    expect(screen.getByText("Accepted")).toBeTruthy();
    expect(screen.queryByText("older")).toBeNull();
    expect(screen.getByText("Unread notifications")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open inbox" }).getAttribute("href")).toBe("/inbox");
    expect(state.request.mock.calls.every(([, opts]) => !opts?.method || opts.method === "GET")).toBe(true);
    expect(state.request.mock.calls.some(([path]) => path === "/ai-search/runs")).toBe(false);
  });

  it("keeps independent panels usable and retries unavailable data without inventing zeroes", async () => {
    state.request.mockImplementation((path: string) => path === "/credits/ai-allowance" ||
      path === "/notifications/unread-count"
      ? Promise.reject(new ApiRequestError(503, "not_configured")) : responses(path));
    render(view());
    const credits = screen.getByRole("heading", { name: "AI allowance" }).closest("section")!;
    expect(await within(credits).findByText("This information is currently unavailable.")).toBeTruthy();
    expect(within(credits).queryByText("0")).toBeNull();
    expect(await screen.findByText("75%")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Open inbox" })).toBeNull();
    state.request.mockImplementation(responses);
    fireEvent.click(within(credits).getByRole("button", { name: "Try again" }));
    expect(await within(credits).findByText("10")).toBeTruthy();
  });

  it("shows the onboarding guidance for unverified students without requesting private data", () => {
    state.user = { ...student(), verified: false };
    render(view());
    expect(screen.getByRole("heading", { name: "Verify your institutional email" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Manage verification" }).getAttribute("href")).toBe("/account");
    expect(state.request).not.toHaveBeenCalled();
  });

  it.each(["owner", "admin"] as const)("preserves the public home for %s", (role) => {
    state.user = { ...student(), role };
    render(view());
    expect(screen.getByRole("heading", { name: "SynapseITU" })).toBeTruthy();
    expect(state.request).not.toHaveBeenCalled();
  });

  it("does not fetch private data for a suspended or restoring session", () => {
    state.ready = false;
    const { rerender } = render(view());
    expect(state.request).not.toHaveBeenCalled();
    state.ready = true;
    state.user = { ...student(), suspended: true };
    rerender(view());
    expect(screen.getByText("Your account is suspended. Visit your account for more information.")).toBeTruthy();
    expect(state.request).not.toHaveBeenCalled();
  });

  it("discards a delayed previous-account response and renders the new student's profile", async () => {
    let finish!: (value: ReturnType<typeof profile>) => void;
    state.request.mockImplementation((path: string) => path === "/profiles/me"
      ? new Promise(resolve => { finish = resolve; }) : responses(path));
    const { rerender } = render(view());
    await waitFor(() => expect(finish).toBeTypeOf("function"));
    const oldFinish = finish;
    state.user = student("student-two", 2);
    state.request.mockImplementation((path: string) => path === "/profiles/me"
      ? Promise.resolve(profile(25)) : responses(path));
    rerender(view());
    expect(await screen.findByText("25%")).toBeTruthy();
    await act(async () => { oldFinish(profile(99)); });
    expect(screen.queryByText("99%")).toBeNull();
    expect(screen.getByText("25%")).toBeTruthy();
  });

  it("translates student dashboard labels without reloading private data", async () => {
    render(view());
    expect(await screen.findByText("75%")).toBeTruthy();
    const count = state.request.mock.calls.filter(([path]) => path === "/profiles/me").length;
    fireEvent.click(screen.getByRole("button", { name: "TR Türkçe" }));
    expect(screen.getByRole("heading", { name: "Öğrenci paneli" })).toBeTruthy();
    expect(screen.getByText("75%")).toBeTruthy();
    expect(state.request.mock.calls.filter(([path]) => path === "/profiles/me")).toHaveLength(count);
  });
});
