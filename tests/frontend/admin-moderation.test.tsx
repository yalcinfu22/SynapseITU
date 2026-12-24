import { act, cleanup, fireEvent, render as renderBase, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AdminShell, Dashboard } from "@/components/admin-shell";
import { AdminModeration } from "@/components/admin-moderation";
import { ApiRequestError } from "@/lib/api";
import { availableActions, reportsPath, type ReportDetails, type ReportItem } from "@/lib/moderation";
import { LanguageProvider } from "@/i18n/language-provider";
import { LanguageSwitcher } from "@/components/layout/language-switcher";

function render(ui: Parameters<typeof renderBase>[0], language: "en" | "tr" = "en") {
  return renderBase(ui, { wrapper: ({ children }) => <LanguageProvider initialLanguage={language}><LanguageSwitcher />{children}</LanguageProvider> });
}
const state = vi.hoisted(() => ({
  user: { id: "admin", role: "admin", suspended: false } as { id: string; role: string; suspended: boolean } | null,
  ready: true, get: vi.fn(), patch: vi.fn(),
}));
vi.mock("@/components/auth-provider", () => ({ useAuth: () => ({ ...state, isCurrentIdentity: (id: string) => state.user?.id === id && state.user.role === "admin" && !state.user.suspended }) }));

const id = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const item = (n: number, extra: Partial<ReportItem> = {}): ReportItem => ({
  id: id(n), created_at: `2026-12-01T10:00:${String(n).padStart(2, "0")}Z`, post_id: id(100 + n), target_user_id: null, status: "open", ...extra,
});
const detail = (extra: Partial<ReportDetails> = {}, report: Partial<ReportItem> = {}): ReportDetails => ({
  report: item(1, report), status: "open", reason: "Spam <b>reason</b>", subject_id: id(500), resolved_at: null,
  post: { id: id(101), board_id: id(2), thread_id: id(3), thread_title: "<i>Thread</i>", body: "<script>alert(1)</script>\nBody", visibility: "visible" },
  author_history: [{ action: "moderation.hide", report_id: id(9), occurred_at: "2026-11-01T10:00:00Z" }], ...extra,
});

let queue: ReportItem[];
let current: ReportDetails;
beforeEach(() => {
  state.user = { id: "admin", role: "admin", suspended: false }; state.ready = true;
  queue = [item(1)]; current = detail();
  state.get.mockImplementation(async (path: string) => path.startsWith("/admin/reports?") ? { items: queue } : current);
  state.patch.mockResolvedValue({});
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); };
});
afterEach(() => { cleanup(); state.get.mockReset(); state.patch.mockReset(); });
const page = () => render(<AdminShell><AdminModeration /></AdminShell>);
const listCalls = () => state.get.mock.calls.map(([p]) => p as string).filter((p) => p.startsWith("/admin/reports?"));
const history = () => screen.getAllByRole("listitem").some((li) => li.textContent?.startsWith("Hide post · "));
const open = async () => { page(); fireEvent.click(await screen.findByRole("button", { name: "Review report" })); await screen.findByText("Spam <b>reason</b>"); };

it("requests the open queue first and renders report content as plain text", async () => {
  await open();
  expect(listCalls()[0]).toBe("/admin/reports?limit=20&status=open");
  expect(screen.getByText("Spam <b>reason</b>")).toBeTruthy();
  expect(screen.getByText("<i>Thread</i>")).toBeTruthy();
  expect(screen.getByText(/<script>alert\(1\)<\/script>/)).toBeTruthy();
  expect(document.querySelector("main script, main b, main i")).toBeNull();
  expect(history()).toBe(true);
  expect(state.get).toHaveBeenCalledWith(`/admin/reports/${id(1)}`);
});

it("applies filters and paginates with both cursor fields while keeping the applied filters", async () => {
  queue = Array.from({ length: 20 }, (_, index) => item(index + 1));
  page();
  await screen.findAllByRole("button", { name: "Review report" });
  fireEvent.change(screen.getByLabelText("Report status"), { target: { value: "resolved" } });
  fireEvent.change(screen.getByLabelText("Reported item"), { target: { value: "post" } });
  // An unapplied draft change must not leak into pagination of the applied query.
  fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));
  await waitFor(() => expect(listCalls().at(-1)).toBe("/admin/reports?limit=20&status=resolved&target=post"));
  fireEvent.change(screen.getByLabelText("Report status"), { target: { value: "dismissed" } });
  await screen.findAllByRole("button", { name: "Review report" });
  fireEvent.click(screen.getByRole("button", { name: "Next page" }));
  const next = new URL(listCalls().at(-1)!, "https://x.test").searchParams;
  await waitFor(() => expect(Object.fromEntries(new URL(listCalls().at(-1)!, "https://x.test").searchParams)).toEqual({
    limit: "20", status: "resolved", target: "post", after_id: id(20), after_created_at: "2026-12-01T10:00:20Z",
  }));
  expect(next.get("status")).toBe("resolved");
  fireEvent.click(screen.getByRole("button", { name: "First page" }));
  await waitFor(() => expect(listCalls().at(-1)).toBe("/admin/reports?limit=20&status=resolved&target=post"));
});

it("offers only applicable actions", () => {
  const admin = "admin";
  expect(availableActions(detail(), admin)).toEqual(["hide", "remove", "warn", "suspend", "dismiss"]);
  const hidden = detail({ post: { ...detail().post!, visibility: "hidden" } });
  expect(availableActions(hidden, admin)).toEqual(["remove", "warn", "suspend", "dismiss"]);
  const removed = detail({ post: { ...detail().post!, visibility: "removed" } });
  expect(availableActions(removed, admin)).toEqual(["warn", "suspend", "dismiss"]);
  expect(availableActions(detail({ subject_id: admin }), admin)).toEqual(["hide", "remove", "warn", "dismiss"]);
  expect(availableActions(detail({ post: null, subject_id: id(500) }, { post_id: null, target_user_id: id(500) }), admin)).toEqual(["warn", "suspend", "dismiss"]);
  expect(availableActions(detail({ post: null, subject_id: null }, { post_id: null }), admin)).toEqual(["dismiss"]);
  expect(availableActions(detail({ post: null, subject_id: null }), admin)).toEqual(["dismiss"]);
  expect(availableActions(detail({ status: "resolved", resolved_at: "2026-12-02T00:00:00Z" }), admin)).toEqual([]);
  expect(reportsPath({ status: "open", target: "" })).toBe("/admin/reports?limit=20&status=open");
});

it("shows author history, retained targetless reports and closed reports read-only", async () => {
  current = detail({ post: null, subject_id: null }, { post_id: null });
  await open();
  expect(history()).toBe(true);
  expect(screen.getByText(/Only dismissal is available/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Warn account" })).toBeNull();
  expect(screen.getByRole("button", { name: "Dismiss report" })).toBeTruthy();
  cleanup();
  current = detail({ status: "resolved", resolved_at: "2026-12-02T10:00:00Z" });
  await open();
  expect(screen.getByText("This report is closed and read-only.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Dismiss report" })).toBeNull();
  expect(state.patch).not.toHaveBeenCalled();
});

it("requires confirmation, sends one confirmed PATCH and reloads the authoritative state", async () => {
  await open();
  fireEvent.click(screen.getByRole("button", { name: "Hide post" }));
  const dialog = await screen.findByRole("dialog", { hidden: true });
  expect(within(dialog).getByText("Confirm moderation action")).toBeTruthy();
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(state.patch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Hide post" }));
  current = detail({ status: "resolved", resolved_at: "2026-12-02T10:00:00Z" });
  queue = [];
  fireEvent.click(within(await screen.findByRole("dialog", { hidden: true })).getByRole("button", { name: "Confirm change" }));
  await screen.findByText("This report is closed and read-only.");
  expect(state.patch).toHaveBeenCalledTimes(1);
  expect(state.patch).toHaveBeenCalledWith(`/admin/reports/${id(1)}/resolution`, { action: "hide", confirmed: true });
  expect(screen.getByText("Update saved.")).toBeTruthy();
  expect(listCalls().length).toBeGreaterThanOrEqual(2);
});

it.each([
  [new ApiRequestError(409, "report_closed"), "This report was already closed. Reload shows its current state."],
  [new ApiRequestError(409, "report_target_unavailable"), "The reported item is unavailable, so this action cannot be applied. Reload and review."],
  [new ApiRequestError(409, "invalid_post_visibility"), "The account changed or an administrator protection blocked this update. Reload and review."],
  [new ApiRequestError(404, "report_not_found"), "This report no longer exists. Reload the queue."],
  [new ApiRequestError(403, "forbidden"), "Your administrator access is unavailable. Return to your account."],
])("maps %j without replaying the mutation and reloads the report", async (error, text) => {
  await open();
  state.patch.mockRejectedValueOnce(error);
  fireEvent.click(screen.getByRole("button", { name: "Dismiss report" }));
  fireEvent.click(within(await screen.findByRole("dialog", { hidden: true })).getByRole("button", { name: "Confirm change" }));
  await screen.findByText(text);
  expect(state.patch).toHaveBeenCalledTimes(1);
  expect(state.get.mock.calls.filter(([p]) => p === `/admin/reports/${id(1)}`).length).toBe(2);
});

it("treats a lost response as uncertain and blocks every action until the reload completes", async () => {
  await open();
  state.patch.mockRejectedValueOnce(new TypeError("Failed to fetch"));
  let release!: (value: ReportDetails) => void;
  const reload = new Promise<ReportDetails>((resolve) => { release = resolve; });
  state.get.mockImplementation(async (path: string) =>
    path.startsWith("/admin/reports?") ? { items: queue } : path === `/admin/reports/${id(1)}` && state.patch.mock.calls.length ? reload : current);
  fireEvent.click(screen.getByRole("button", { name: "Warn account" }));
  fireEvent.click(within(await screen.findByRole("dialog", { hidden: true })).getByRole("button", { name: "Confirm change" }));
  await screen.findByText(/could not be confirmed/);
  expect(screen.queryByRole("button", { name: "Warn account" })).toBeNull(); // hidden while the report reloads
  expect(state.patch).toHaveBeenCalledTimes(1);
  await act(async () => { release(detail({ status: "resolved", resolved_at: "2026-12-02T10:00:00Z" })); });
  await screen.findByText("This report is closed and read-only.");
  expect(state.patch).toHaveBeenCalledTimes(1);
});

it("keeps actions unavailable when the authoritative reload fails and offers a manual reload", async () => {
  await open();
  state.patch.mockRejectedValueOnce(new TypeError("Failed to fetch"));
  state.get.mockImplementation(async (path: string) => {
    if (path.startsWith("/admin/reports?")) return { items: queue };
    if (state.patch.mock.calls.length === 1 && state.get.mock.calls.filter(([p]) => p === path).length === 2) throw new ApiRequestError(503, "unavailable");
    return current;
  });
  fireEvent.click(screen.getByRole("button", { name: "Dismiss report" }));
  fireEvent.click(within(await screen.findByRole("dialog", { hidden: true })).getByRole("button", { name: "Confirm change" }));
  await screen.findByRole("button", { name: "Reload report" });
  expect(screen.queryByRole("button", { name: "Dismiss report" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Reload report" }));
  await screen.findByRole("button", { name: "Dismiss report" });
});

it("denies non-administrators without requesting reports and links moderation from the shell and dashboard", async () => {
  state.user = { id: "student", role: "student", suspended: false };
  page();
  expect(await screen.findByText("Administrator access is required.")).toBeTruthy();
  expect(state.get).not.toHaveBeenCalled();
  cleanup();
  state.user = { id: "admin", role: "admin", suspended: false };
  render(<AdminShell><Dashboard /></AdminShell>);
  const links = (await screen.findAllByRole("link", { name: "Moderation" })).map((a) => a.getAttribute("href"));
  expect(links).toEqual(["/administration/moderation", "/administration/moderation"]);
});

it("uses the shared language state and the main-content convention", async () => {
  render(<AdminShell><AdminModeration /></AdminShell>, "tr");
  expect(await screen.findByRole("heading", { name: "Moderasyon" })).toBeTruthy();
  expect(screen.getByLabelText("Bildirim durumu")).toBeTruthy();
  expect(document.querySelectorAll("main#main-content").length).toBe(1);
  fireEvent.click(screen.getByRole("button", { name: /^EN/ }));
  expect(await screen.findByRole("heading", { name: "Moderation" })).toBeTruthy();
});

it.each(["success", "failure", "replacement"])("does not read from a retired moderation operation: %s", async outcome => {
  const view = page();
  fireEvent.click(await screen.findByRole("button", { name: "Review report" }));
  await screen.findByText("Spam <b>reason</b>");
  let settle!: () => void;
  state.patch.mockImplementationOnce(() => new Promise((resolve, reject) => {
    settle = () => outcome === "failure" ? reject(new TypeError("network")) : resolve({});
  }));
  fireEvent.click(screen.getByRole("button", { name: "Dismiss report" }));
  fireEvent.click(within(await screen.findByRole("dialog", { hidden: true })).getByRole("button", { name: "Confirm change" }));
  const reads = state.get.mock.calls.filter(([p]) => p === `/admin/reports/${id(1)}`).length;
  state.user = outcome === "replacement" ? { id: "new-admin", role: "admin", suspended: false } : null;
  view.rerender(<AdminShell><AdminModeration /></AdminShell>);
  await act(async () => settle());
  expect(state.get.mock.calls.filter(([p]) => p === `/admin/reports/${id(1)}`).length).toBe(reads);
  expect(state.patch).toHaveBeenCalledTimes(1);
});
