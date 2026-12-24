import { act, cleanup, configure, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AuthProvider, useAuth } from "@/components/auth-provider";
import { CurrentUserShell } from "@/components/layout/app-shell";
import { NotificationProvider } from "@/components/notification-navigation";
import { NotificationPage } from "@/components/notification-pages";
import { english, turkish } from "@/components/notification-texts";
import { LanguageProvider } from "@/i18n/language-provider";

const session = vi.hoisted(() => ({
  get: vi.fn(), refresh: vi.fn(), resume: vi.fn(), dispose: vi.fn(),
  invalidate: () => {},
}));
vi.mock("@/lib/browser-session", () => ({
  createBrowserSession: ({ onInvalidate }: { onInvalidate: () => void }) => {
    session.invalidate = onInvalidate;
    return session;
  },
}));
vi.mock("next/navigation", () => ({ usePathname: () => "/inbox/preferences" }));

// The shell is in the page within some 25 ms, but one role query over the whole shell costs
// 50 to 250 ms here, more when the machine is busy, so the default wait of 1 s can run out
// before the second try. This file waits longer; a wait ends as soon as the element is there.
configure({ asyncUtilTimeout: 5000 });

const student = { role: "student", verified: true, suspended: false };
beforeEach(() => {
  session.get.mockReset();
  session.refresh.mockReset().mockResolvedValue(undefined);
  session.resume.mockReset().mockImplementation(async () => session.invalidate());
});
afterEach(cleanup);

function JoinButton() {
  const { run } = useAuth();
  return <button onClick={() => void run(client => client.resume(), true)}>Join test identity</button>;
}

function show(preferences = false) {
  render(<LanguageProvider><AuthProvider><NotificationProvider><CurrentUserShell>
    <JoinButton />
    <NotificationPage preferences={preferences} />
  </CurrentUserShell></NotificationProvider></AuthProvider></LanguageProvider>);
  fireEvent.click(screen.getByRole("button", { name: "EN English" }));
}

it("uses the shared Turkish/English setting for inbox navigation, unread count and preferences", async () => {
  session.get.mockImplementation(async path => {
    if (path === "/auth/sessions/me") return { ...student, id: "first" };
    if (path.endsWith("/unread-count")) return { count: 2 };
    return { items: [{ category: "answers", enabled: false }] };
  });
  show(true);
  const badge = await screen.findByRole("link", { name: new RegExp(english.count(2)) });
  expect(badge.getAttribute("href")).toBe("/inbox");
  expect(badge.getAttribute("aria-current")).toBe("page");
  const setting = await screen.findByRole("switch", { name: "Replies to your questions and discussions" });
  fireEvent.click(screen.getByRole("button", { name: "TR Türkçe" }));
  expect(screen.getByRole("link", { name: new RegExp(turkish.count(2)) })).toBe(badge);
  expect(setting.getAttribute("aria-checked")).toBe("false");
  expect(setting.textContent).not.toContain("Replies to your questions and discussions");
  expect(screen.getAllByRole("main")).toHaveLength(1);
  const main = screen.getByRole("main");
  expect(main.id).toBe("main-content");
  main.focus();
  expect(document.activeElement).toBe(main);
});

it("drops a delayed badge from the previous account and clears private navigation on invalidation", async () => {
  let account = "first";
  let finishOld!: (value: { count: number }) => void;
  const oldCount = new Promise<{ count: number }>(resolve => { finishOld = resolve; });
  session.get.mockImplementation(async path => {
    if (path === "/auth/sessions/me") return { ...student, id: account };
    if (path.endsWith("/unread-count")) return account === "first" ? oldCount : { count: 2 };
    return { items: [] };
  });
  show();
  await waitFor(() => expect(session.get).toHaveBeenCalledWith("/notifications/unread-count"));
  account = "second";
  fireEvent.click(screen.getByRole("button", { name: "Join test identity" }));
  await screen.findByRole("link", { name: new RegExp(english.count(2)) });
  await act(async () => finishOld({ count: 9 }));
  expect(screen.queryByRole("link", { name: new RegExp(english.count(9)) })).toBeNull();
  act(() => session.invalidate());
  expect(screen.queryByRole("link", { name: new RegExp(english.count(2)) })).toBeNull();
  expect(screen.getByRole("main").id).toBe("main-content");
  expect(screen.getAllByRole("main")).toHaveLength(1);
});
