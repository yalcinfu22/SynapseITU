import { act, cleanup, fireEvent, render as renderBase, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { NotificationPage } from "@/components/notification-pages";
import { NotificationLink, NotificationProvider } from "@/components/notification-navigation";
import { ApiRequestError } from "@/lib/api";
import type { Notice } from "@/lib/notifications";
import { LanguageProvider } from "@/i18n/language-provider";
import { LanguageSwitcher } from "@/components/layout/language-switcher";

function render(ui: Parameters<typeof renderBase>[0]) {
  return renderBase(ui, {
    wrapper: ({ children }) => <LanguageProvider initialLanguage="en"><LanguageSwitcher />{children}</LanguageProvider>,
  });
}

const auth = vi.hoisted(() => ({
  ready: true,
  user: { id: "first", suspended: false } as { id: string; suspended: boolean; role?: "admin" | "student" } | null,
  get: vi.fn(),
  updateNotification: vi.fn(),
}));
vi.mock("@/components/auth-provider", () => ({ useAuth: () => ({ ...auth, isCurrentIdentity: (id: string) => auth.user?.id === id && !auth.user.suspended }) }));

const notice: Notice = {
  id: "12345678-1234-4123-8123-123456789abc",
  kind: "answer",
  created_at: "2026-12-07T07:00:00.123456+00:00",
  read_at: null,
  target: { kind: "post", id: "private-object-reference" },
};

function Page({ preferences = false }: { preferences?: boolean }) {
  return <NotificationProvider>
    <NotificationLink /><NotificationPage preferences={preferences} />
  </NotificationProvider>;
}

beforeEach(() => {
  auth.ready = true;
  auth.user = { id: "first", suspended: false };
  auth.get.mockImplementation(async path => path.endsWith("/unread-count") ? { count: 1 } : { items: [notice] });
});
afterEach(() => {
  cleanup();
  auth.get.mockReset();
  auth.updateNotification.mockReset();
});

it.each([null, { id: "suspended", suspended: true }])("skips private requests for %j", user => {
  auth.user = user;
  render(<Page />);
  expect(auth.get).not.toHaveBeenCalled();
  expect(screen.getByText("Sign in to see your notifications.")).toBeTruthy();
});

it("waits for identity, then shows the server's unread count without exposing destination IDs", async () => {
  auth.ready = false;
  const view = render(<Page />);
  expect(auth.get).not.toHaveBeenCalled();
  auth.ready = true;
  view.rerender(<Page />);
  expect(await screen.findByText("Someone answered your question.")).toBeTruthy();
  expect(await screen.findByRole("link", { name: /1 unread notifications/ })).toBeTruthy();
  expect(screen.queryByText("private-object-reference")).toBeNull();
  expect(screen.getByRole("link", { name: "Notification preferences" }).getAttribute("href")).toBe("/inbox/preferences");
});

it("preserves server order and sends the exact timestamp and UUID cursor", async () => {
  const items = Array.from({ length: 20 }, (_, i) => ({
    ...notice, id: "item-" + i, kind: i === 0 ? "deadline" : "answer",
  }));
  auth.get.mockImplementation(async path => path.endsWith("/unread-count") ? { count: 20 } :
    { items: path.includes("after_id") ? [] : items });
  render(<Page />);
  const headings = await screen.findAllByRole("heading", { level: 2 });
  expect(headings[0].textContent).toBe("An opportunity deadline is approaching.");
  fireEvent.click(screen.getByRole("button", { name: "Next page" }));
  await screen.findByText("No notifications on this page.");
  const path = auth.get.mock.calls.find(([path]) => path.includes("after_id"))?.[0];
  const params = new URL(path, "https://synthetic.example").searchParams;
  expect(params.get("after_time")).toBe(notice.created_at);
  expect(params.get("after_id")).toBe("item-19");
  fireEvent.click(screen.getByRole("button", { name: "First page" }));
  await screen.findByText("An opportunity deadline is approaching.");
});

it("marks read once and refreshes the badge from the server", async () => {
  let resolve!: (value: Notice) => void;
  auth.get.mockResolvedValueOnce({ count: 1 }).mockResolvedValueOnce({ items: [notice] });
  auth.updateNotification.mockImplementation(() => new Promise(done => { resolve = done; }));
  render(<Page />);
  const mark = await screen.findByRole("button", { name: "Mark as read" });
  fireEvent.click(mark);
  fireEvent.click(mark);
  expect(auth.updateNotification).toHaveBeenCalledExactlyOnceWith({ kind: "read", id: notice.id });
  auth.get.mockResolvedValueOnce({ count: 0 });
  await act(async () => resolve({ ...notice, read_at: notice.created_at }));
  expect(screen.queryByRole("button", { name: "Mark as read" })).toBeNull();
  expect(screen.queryByRole("link", { name: /unread notifications/ })).toBeNull();
  expect(screen.getByText("Read", { exact: true })).toBeTruthy();
});

it("renders actual preferences and requires reload before retrying a rejected update", async () => {
  auth.get.mockImplementation(async path => path.endsWith("/unread-count") ? { count: 0 } :
    { items: [{ category: "answers", enabled: false }, { category: "deadlines", enabled: true }] });
  auth.updateNotification.mockRejectedValueOnce(new ApiRequestError(503, "unavailable"));
  render(<Page preferences />);
  const setting = await screen.findByRole("switch", { name: "Replies to your questions and discussions" });
  expect(setting.getAttribute("aria-checked")).toBe("false");
  expect(screen.getByRole("switch", { name: "Approaching deadlines" }).getAttribute("aria-checked")).toBe("true");
  fireEvent.click(setting);
  await screen.findByRole("alert");
  expect(setting.getAttribute("aria-checked")).toBe("false");
  expect(setting).toHaveProperty("disabled", true);
  expect(auth.updateNotification).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("button", { name: "Reload" }));
  const reloaded = await screen.findByRole("switch", { name: "Replies to your questions and discussions" });
  auth.updateNotification.mockResolvedValueOnce({ category: "answers", enabled: true });
  fireEvent.click(reloaded);
  await screen.findByText("Preference saved.");
  expect(reloaded.getAttribute("aria-checked")).toBe("true");
});

it("turns the e-mail copy of a category on and off apart from the inbox switch", async () => {
  auth.get.mockImplementation(async path => path.endsWith("/unread-count") ? { count: 0 } :
    { items: [
      { category: "answers", enabled: true, email: true },
      { category: "deadlines", enabled: false, email: true },
    ] });
  auth.updateNotification.mockResolvedValueOnce({ category: "answers", enabled: true, email: false });
  render(<Page preferences />);
  const email = await screen.findByRole("switch", { name: "Replies to your questions and discussions: by e-mail" });
  expect(email.getAttribute("aria-checked")).toBe("true");
  // No in-app notice means no copy: the e-mail switch shows off and cannot be used.
  const deadlines = screen.getByRole("switch", { name: "Approaching deadlines: by e-mail" });
  expect(deadlines.getAttribute("aria-checked")).toBe("false");
  expect(deadlines).toHaveProperty("disabled", true);
  fireEvent.click(email);
  await screen.findByText("Preference saved.");
  expect(auth.updateNotification).toHaveBeenCalledWith({ kind: "email", category: "answers", enabled: false });
  expect(email.getAttribute("aria-checked")).toBe("false");
  expect(screen.getByRole("switch", { name: "Replies to your questions and discussions" }).getAttribute("aria-checked")).toBe("true");
});

it("names the new kinds of notices", async () => {
  auth.get.mockImplementation(async path => path.endsWith("/unread-count") ? { count: 3 } : { items: [
    { ...notice, id: "1", kind: "application_received", target: { kind: "application", id: "a" } },
    { ...notice, id: "2", kind: "application_sent", target: { kind: "application", id: "a" } },
    { ...notice, id: "3", kind: "reply" },
  ] });
  render(<Page />);
  expect(await screen.findByText("A student applied to your opportunity.")).toBeTruthy();
  expect(screen.getByText("Your application was sent.")).toBeTruthy();
  expect(screen.getByText("Someone replied to your discussion.")).toBeTruthy();
});

it("drops stale count and inbox responses on cross-tab account change or logout", async () => {
  let finishCount!: (value: unknown) => void;
  let finishList!: (value: unknown) => void;
  auth.get.mockImplementationOnce(() => new Promise(resolve => { finishCount = resolve; }))
    .mockImplementationOnce(() => new Promise(resolve => { finishList = resolve; }));
  const view = render(<Page />);
  await waitFor(() => expect(finishList).toBeTypeOf("function"));
  auth.user = { id: "second", suspended: false };
  auth.get.mockImplementation(async path => path.endsWith("/unread-count") ? { count: 0 } : { items: [] });
  view.rerender(<Page />);
  await screen.findByText("No notifications on this page.");
  await act(async () => {
    finishCount({ count: 9 });
    finishList({ items: [notice] });
  });
  expect(screen.queryByText("Someone answered your question.")).toBeNull();
  expect(screen.queryByText("9")).toBeNull();
  auth.user = null;
  view.rerender(<Page />);
  expect(screen.queryByRole("link", { name: "Notifications" })).toBeNull();
});

it("uses Turkish labels and descriptions at runtime", async () => {
  render(<Page />);
  await screen.findByText("Someone answered your question.");
  fireEvent.click(screen.getByRole("button", { name: /^TR/ }));
  expect(within(screen.getByRole("main")).getByText("Sorunuza yanıt verildi.")).toBeTruthy();
});

it("provides exactly one focusable main landmark", () => {
  render(<Page />);
  expect(screen.getAllByRole("main")).toHaveLength(1);
  const main = screen.getByRole("main");
  expect(main.id).toBe("main-content");
  main.focus();
  expect(document.activeElement).toBe(main);
});

it("does not refresh another account's badge when a retired mark-read settles", async () => {
  const view = render(<Page />);
  const button = await screen.findByRole("button", { name: "Mark as read" });
  let finish!: (value: Notice) => void;
  auth.updateNotification.mockImplementationOnce(() => new Promise<Notice>(resolve => { finish = resolve; }));
  fireEvent.click(button);
  auth.user = { id: "replacement", suspended: false };
  view.rerender(<Page />);
  await screen.findByRole("button", { name: "Mark as read" });
  const reads = auth.get.mock.calls.length;
  await act(async () => finish({ ...notice, read_at: "2026-12-07T07:10:00Z" }));
  expect(auth.get.mock.calls.length).toBe(reads);
  expect(auth.updateNotification).toHaveBeenCalledTimes(1);
});


it("keeps the inbox on its recovery page after an uncertain write", async () => {
  const items = Array.from({ length: 20 }, (_, i) => ({ ...notice, id: "recovery-" + i }));
  auth.get.mockImplementation(async path => path.endsWith("/unread-count") ? { count: 20 } : { items });
  auth.updateNotification.mockRejectedValueOnce(new TypeError("synthetic lost response"));
  render(<Page />);
  const [mark] = await screen.findAllByRole("button", { name: "Mark as read" });
  fireEvent.click(mark);
  await screen.findByRole("alert");
  const next = screen.getByRole("button", { name: "Next page" });
  fireEvent.click(next);
  expect(screen.getByRole("alert")).toBeTruthy();
  expect(auth.get.mock.calls.some(([path]) => path.includes("after_id"))).toBe(false);
  expect(auth.updateNotification).toHaveBeenCalledTimes(1);
});

it("links an administrator import failure notice to its authorized report", async () => {
  auth.user = { id: "first", suspended: false, role: "admin" };
  const failed: Notice = { ...notice, kind: "university_import_failed",
    target: { kind: "university_import_run", id: "12345678-1234-4123-8123-123456789abc" } };
  auth.get.mockImplementation(async path => path.endsWith("/unread-count") ? { count: 1 } : { items: [failed] });
  render(<Page />);
  expect(await screen.findByText("A university data import failed or partially failed.")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Review import run" }).getAttribute("href"))
    .toBe("/administration/university-import?run=12345678-1234-4123-8123-123456789abc");
});

it("links a data export notice to the account page, where the file is (#253)", async () => {
  const ready: Notice = { ...notice, kind: "data_export_ready",
    target: { kind: "data_export", id: "12345678-1234-4123-8123-123456789abc" } };
  auth.get.mockImplementation(async path => path.endsWith("/unread-count") ? { count: 1 } : { items: [ready] });
  render(<Page />);
  expect(await screen.findByText("Your data export is ready to download.")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Open my data export" }).getAttribute("href")).toBe("/account");
});
