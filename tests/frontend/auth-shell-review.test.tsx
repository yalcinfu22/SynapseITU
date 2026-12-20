import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AccountView, VerifiedStudent } from "@/components/account-view";
import { AuthForm, type FormMode } from "@/components/auth-form";
import { AuthProvider, type User } from "@/components/auth-provider";
import { NotificationProvider } from "@/components/notification-navigation";
import { CurrentUserShell } from "@/components/layout/app-shell";
import { LanguageProvider } from "@/i18n/language-provider";
import { authTexts } from "@/i18n/resources/auth";
import { ApiRequestError } from "@/lib/api";

const session = vi.hoisted(() => ({
  get: vi.fn(), refresh: vi.fn(), login: vi.fn(), requestReset: vi.fn(), dispose: vi.fn(),
  invalidate: () => {},
}));
vi.mock("@/lib/browser-session", () => ({
  createBrowserSession: ({ onInvalidate }: { onInvalidate: () => void }) => {
    session.invalidate = onInvalidate;
    return session;
  },
}));
vi.mock("next/navigation", () => ({ usePathname: () => "/login" }));
beforeEach(() => {
  session.get.mockReset().mockRejectedValue(new ApiRequestError(401, "unauthorized"));
  session.login.mockReset().mockRejectedValue(new ApiRequestError(401, "invalid_credentials"));
  session.refresh.mockReset().mockResolvedValue(undefined);
  session.requestReset.mockReset().mockResolvedValue(undefined);
});
afterEach(cleanup);

function renderShell(child: React.ReactNode) {
  return render(<LanguageProvider><AuthProvider><NotificationProvider>
    <CurrentUserShell>{child}</CurrentUserShell>
  </NotificationProvider></AuthProvider></LanguageProvider>);
}

it("exposes the implemented visitor links and reacts to restored and invalidated identity", async () => {
  let finish!: (identity: User) => void;
  const restored = new Promise<User>(resolve => { finish = resolve; });
  session.get.mockReturnValue(restored);
  renderShell(<AccountView />);
  fireEvent.click(screen.getByRole("button", { name: "EN English" }));
  expect(screen.getByRole("link", { name: "Log in" }).getAttribute("href")).toBe("/login");
  expect(screen.getByRole("link", { name: "Register" }).getAttribute("href")).toBe("/register");
  expect(screen.queryByRole("link", { name: "Most fitting for me" })).toBeNull();
  await act(async () => { finish({ id: "student-a", role: "student", verified: true, suspended: false }); });
  const primary = within(screen.getByRole("navigation", { name: "Main navigation" }));
  expect(primary.getByRole("link", { name: "Most fitting for me" }).getAttribute("href")).toBe("/most-fitting");
  expect(screen.getByRole("link", { name: "Account" }).getAttribute("href")).toBe("/account");
  act(() => session.invalidate());
  expect(screen.queryByRole("link", { name: "Most fitting for me" })).toBeNull();
});

it("keeps verified-student navigation hidden for unverified or suspended identities", async () => {
  for (const user of [
    { id: "student-a", role: "student", verified: false, suspended: false },
    { id: "student-a", role: "student", verified: true, suspended: true },
  ]) {
    session.get.mockResolvedValue(user);
    const view = renderShell(<AccountView />);
    fireEvent.click(screen.getByRole("button", { name: "EN English" }));
    await act(async () => {});
    expect(screen.queryByRole("link", { name: "Most fitting for me" })).toBeNull();
    view.unmount();
  }
});

it.each(["login", "register", "forgot-password", "reset-password"] as const)(
  "exposes one focusable skip destination on %s", (mode: FormMode) => {
    renderShell(<AuthForm mode={mode} />);
    expect(screen.getAllByRole("main")).toHaveLength(1);
    expect(document.querySelectorAll("#main-content")).toHaveLength(1);
    const main = screen.getByRole("main");
    expect(main.getAttribute("id")).toBe("main-content");
    expect(main.tabIndex).toBe(-1);
    main.focus();
    expect(document.activeElement).toBe(main);
  },
);

it("retains one skip destination on the account page and protected fallback", async () => {
  const first = renderShell(<AccountView />);
  expect(screen.getByRole("main").id).toBe("main-content");
  first.unmount();
  renderShell(<VerifiedStudent><main id="main-content">Private</main></VerifiedStudent>);
  expect(screen.getAllByRole("main")).toHaveLength(1);
  expect(screen.getByRole("main").id).toBe("main-content");
  await act(async () => {});
  expect(screen.queryByText("Private")).toBeNull();
  expect(screen.getByRole("main").tabIndex).toBe(-1);
});

it("translates a rendered credential error while preserving fields and single submission", async () => {
  renderShell(<AuthForm mode="login" />);
  fireEvent.click(screen.getByRole("button", { name: "EN English" }));
  await act(async () => {});
  expect(screen.getByRole("heading", { name: "Sign in" })).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "student@example.edu" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "synthetic password" } });
  fireEvent.submit(screen.getByRole("button", { name: "Sign in" }).closest("form")!);
  expect((await screen.findByRole("alert")).textContent).toContain("Check your email");
  fireEvent.click(screen.getByRole("button", { name: "TR Türkçe" }));
  expect(document.documentElement.lang).toBe("tr");
  expect(screen.getByRole("heading", { name: "Giriş yap" })).toBeTruthy();
  expect(screen.getByDisplayValue("student@example.edu")).toBeTruthy();
  expect(screen.getByRole("alert").textContent).not.toContain("Check your email");
  expect(session.login).toHaveBeenCalledTimes(1);
});

it("translates validation and recovery acknowledgement without submitting twice", async () => {
  const register = renderShell(<AuthForm mode="register" />);
  fireEvent.click(screen.getByRole("button", { name: "EN English" }));
  await act(async () => {});
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Synthetic student" } });
  fireEvent.change(screen.getByLabelText("Institutional email"), { target: { value: "student@example.edu" } });
  fireEvent.change(screen.getByLabelText("Password (at least 10 characters)"), { target: { value: "short" } });
  fireEvent.submit(screen.getByRole("button", { name: "Create your account" }).closest("form")!);
  expect(screen.getByRole("alert").textContent).toBe(authTexts.en.shortPassword);
  fireEvent.click(screen.getByRole("button", { name: "TR Türkçe" }));
  expect(screen.getByRole("alert").textContent).toBe(authTexts.tr.shortPassword);
  expect(screen.getByDisplayValue("student@example.edu")).toBeTruthy();
  register.unmount();

  renderShell(<AuthForm mode="forgot-password" />);
  fireEvent.click(screen.getByRole("button", { name: "EN English" }));
  await act(async () => {});
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "student@example.edu" } });
  fireEvent.submit(screen.getByRole("button", { name: "Reset your password" }).closest("form")!);
  expect(await screen.findByText(authTexts.en.forgotComplete)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "TR Türkçe" }));
  expect(screen.getByText(authTexts.tr.forgotComplete)).toBeTruthy();
  expect(session.requestReset).toHaveBeenCalledExactlyOnceWith("student@example.edu");
});
