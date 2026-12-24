import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import AiUsagePage from "@/app/administration/ai-usage/page";
import { AdminShell, Dashboard } from "@/components/admin-shell";
import { LanguageProvider } from "@/i18n/language-provider";
import { LanguageSwitcher } from "@/components/layout/language-switcher";
import { ApiRequestError } from "@/lib/api";

const state = vi.hoisted(() => ({
  get: vi.fn(),
  user: { id: "test-admin", role: "admin", suspended: false, sessionGeneration: 1 },
}));
vi.mock("@/components/auth-provider", () => ({
  useAuth: () => ({ ...state, ready: true, unavailable: false }),
}));
vi.mock("next/navigation", () => ({ usePathname: () => "/administration/ai-usage" }));

const counts = { calls: 3, failed_calls: 1, prompt_tokens: 1234, completion_tokens: 987 };
const report = {
  starts_at: "2026-12-01T00:00:00Z",
  ends_at: "2026-12-02T00:00:00Z",
  totals: counts,
  items: [{ feature: "chatbot", kind: "llm", ...counts }],
};

function page() {
  return <LanguageProvider initialLanguage="en"><LanguageSwitcher />
    <AdminShell><AiUsagePage /></AdminShell>
  </LanguageProvider>;
}

beforeEach(() => {
  state.user = { id: "test-admin", role: "admin", suspended: false, sessionGeneration: 1 };
  state.get.mockResolvedValue(report);
});
afterEach(() => {
  cleanup();
  state.get.mockReset();
});

it("links to usage and renders localized aggregates", async () => {
  render(page());
  expect(screen.getByRole("link", { name: "AI usage" }).getAttribute("aria-current")).toBe("page");
  const table = await screen.findByRole("table", { name: "AI usage" });
  expect(screen.getByText("Backend-recorded AI usage only. Usage from separate processes, including Discovery and university imports, is not included.")).toBeTruthy();
  expect(state.get).toHaveBeenCalledExactlyOnceWith("/admin/ai-usage");
  expect(within(table).getByRole("columnheader", { name: "Input tokens" })).toBeTruthy();
  expect(within(table).getAllByText("1,234")).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: /^TR/ }));
  expect(screen.getByText("Yalnızca arka uçta kaydedilen YZ kullanımı. Keşif ve üniversite veri aktarımları dahil ayrı süreçlerin kullanımı bu rapora dahil değildir.")).toBeTruthy();
  expect(screen.getByRole("table", { name: "YZ kullanımı" })).toBeTruthy();
  expect(within(table).getByRole("columnheader", { name: "Girdi belirteçleri" })).toBeTruthy();
  expect(within(table).getAllByText("1.234")).toHaveLength(2);
});

it("distinguishes pending integration, reader errors and an empty source", async () => {
  state.get.mockReset()
    .mockRejectedValueOnce(new ApiRequestError(503, "ai_usage_not_configured"))
    .mockRejectedValueOnce(new ApiRequestError(503, "ai_usage_unavailable"))
    .mockResolvedValueOnce({ ...report, items: [] });
  render(page());
  await screen.findByText("AI usage reporting is not connected yet.");
  expect(screen.queryByRole("table")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Refresh usage" }));
  await screen.findByText("Could not load this page. Please try again.");
  fireEvent.click(screen.getByRole("button", { name: "Refresh usage" }));
  await screen.findByText("No AI calls were recorded for this period.");
  expect(screen.getByText("Backend-recorded AI usage only. Usage from separate processes, including Discovery and university imports, is not included.")).toBeTruthy();
  expect(screen.queryByRole("table")).toBeNull();
});

it("hides usage and drops late responses when administrator access changes", async () => {
  let complete!: (value: typeof report) => void;
  state.get.mockReturnValue(new Promise(resolve => { complete = resolve; }));
  const view = render(page());
  expect(state.get).toHaveBeenCalledTimes(1);
  state.user = { ...state.user, role: "student" };
  view.rerender(page());
  await act(async () => { complete(report); });
  expect(screen.getByRole("alert").textContent).toBe("Administrator access is required.");
  expect(screen.queryByRole("link", { name: "AI usage" })).toBeNull();
  expect(screen.queryByRole("table")).toBeNull();
  expect(state.get).toHaveBeenCalledTimes(1);
});

it("adds access from the administration dashboard", () => {
  render(<LanguageProvider initialLanguage="en"><LanguageSwitcher /><Dashboard /></LanguageProvider>);
  expect(screen.getByRole("link", { name: "AI usage" }).getAttribute("href"))
    .toBe("/administration/ai-usage");
});
