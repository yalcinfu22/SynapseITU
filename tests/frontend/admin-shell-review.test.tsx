import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AdminAudit } from "@/components/admin-audit";
import { AdminSettings } from "@/components/admin-settings";
import { AdminShell, Dashboard } from "@/components/admin-shell";
import { AuthProvider } from "@/components/auth-provider";
import { NotificationProvider } from "@/components/notification-navigation";
import { CurrentUserShell } from "@/components/layout/app-shell";
import { LanguageProvider } from "@/i18n/language-provider";
import { en, tr } from "@/components/admin-texts";
import { ApiRequestError } from "@/lib/api";

const session = vi.hoisted(() => ({ get: vi.fn(), patch: vi.fn(), refresh: vi.fn(), dispose: vi.fn() }));
vi.mock("@/lib/browser-session", () => ({ createBrowserSession: () => session }));
vi.mock("next/navigation", () => ({ usePathname: () => "/administration/settings" }));

beforeEach(() => {
  session.refresh.mockResolvedValue(undefined);
  session.patch.mockReset().mockResolvedValue(undefined);
  session.get.mockReset().mockImplementation(async path => path === "/auth/sessions/me"
    ? { id: "admin-a", role: "admin", verified: true, suspended: false }
    : { items: path === "/admin/settings" ? [{ key: "monthly_limit", value: 10 }] : [] });
});
afterEach(cleanup);

function show(child: React.ReactNode) {
  render(<LanguageProvider><AuthProvider><NotificationProvider><CurrentUserShell>
    <AdminShell>{child}</AdminShell>
  </CurrentUserShell></NotificationProvider></AuthProvider></LanguageProvider>);
  fireEvent.click(screen.getByRole("button", { name: "EN English" }));
}

it("uses the shared language across the administrative shell", async () => {
  show(<Dashboard />);
  await screen.findByText(en.intro);
  fireEvent.click(screen.getByRole("button", { name: "TR Türkçe" }));
  expect(screen.getByRole("heading", { level: 1, name: tr.administration })).toBeTruthy();
  expect(screen.getByText(tr.intro)).toBeTruthy();
});

it("provides one focusable main target both while restoring and after denial", async () => {
  let finish!: () => void;
  session.refresh.mockImplementation(() => new Promise<void>(resolve => { finish = resolve; }));
  session.get.mockResolvedValue({ id: "student", role: "student", verified: true, suspended: false });
  show(<Dashboard />);
  expect(screen.getByRole("main").id).toBe("main-content");
  await act(async () => finish());
  expect(screen.getByRole("alert").textContent).toBe(en.denied);
  expect(screen.getAllByRole("main")).toHaveLength(1);
  const main = screen.getByRole("main");
  expect(main.tabIndex).toBe(-1);
  main.focus();
  expect(document.activeElement).toBe(main);
});

it.each([
  { key: "saved", value: "12", error: null, calls: 1 },
  { key: "invalidNumber", value: "-1", error: null, calls: 0 },
  { key: "conflict", value: "12", error: new ApiRequestError(409, "conflict"), calls: 1 },
  { key: "uncertain", value: "12", error: new ApiRequestError(503, "unavailable"), calls: 1 },
] as const)("updates previously displayed $key feedback without replay", async ({ key, value, error, calls }) => {
  if (error) session.patch.mockRejectedValueOnce(error);
  show(<AdminSettings />);
  const field = await screen.findByLabelText(en.monthly_limit);
  fireEvent.change(field, { target: { value } });
  fireEvent.submit(field.closest("form")!);
  await screen.findByText(en[key]);
  fireEvent.click(screen.getByRole("button", { name: "TR Türkçe" }));
  expect(screen.getByText(tr[key])).toBeTruthy();
  expect(screen.queryByText(en[key])).toBeNull();
  expect(screen.getByLabelText(tr.monthly_limit)).toHaveProperty("value", value);
  expect(session.patch).toHaveBeenCalledTimes(calls);
});

it("keeps an in-flight settings edit disabled and preserves its value across languages", async () => {
  let finish!: () => void;
  session.patch.mockImplementationOnce(() => new Promise<void>(resolve => { finish = resolve; }));
  show(<AdminSettings />);
  const field = await screen.findByLabelText(en.monthly_limit);
  fireEvent.change(field, { target: { value: "17" } });
  fireEvent.submit(field.closest("form")!);
  fireEvent.click(screen.getByRole("button", { name: "TR Türkçe" }));
  const translated = screen.getByLabelText(tr.monthly_limit);
  expect(translated).toBe(field);
  expect(translated).toHaveProperty("disabled", true);
  expect(translated).toHaveProperty("value", "17");
  await act(async () => finish());
  expect(screen.getByText(tr.saved)).toBeTruthy();
  expect(session.patch).toHaveBeenCalledExactlyOnceWith("/admin/settings/monthly_limit", { value: 17 });
});

it("translates stored audit filter validation without reloading or replacing field values", async () => {
  show(<AdminAudit />);
  const from = await screen.findByLabelText(en.since);
  const until = screen.getByLabelText(en.until);
  fireEvent.change(from, { target: { value: "2026-12-08T14:00" } });
  fireEvent.change(until, { target: { value: "2026-12-08T13:00" } });
  fireEvent.submit(from.closest("form")!);
  expect(screen.getByText(en.invalidDates)).toBeTruthy();
  const reads = session.get.mock.calls.length;
  fireEvent.click(screen.getByRole("button", { name: "TR Türkçe" }));
  expect(screen.getByText(tr.invalidDates)).toBeTruthy();
  expect(screen.getByLabelText(tr.since)).toBe(from);
  expect(session.get).toHaveBeenCalledTimes(reads);
});
