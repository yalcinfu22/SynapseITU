import { cleanup, fireEvent, render as renderBase, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AuthForm } from "@/components/auth-form";
import { AccountView, VerifiedStudent } from "@/components/account-view";
import { ApiRequestError } from "@/lib/api";
import { LanguageProvider } from "@/i18n/language-provider";

function render(ui: Parameters<typeof renderBase>[0]) {
  return renderBase(ui, {
    wrapper: ({ children }) => <LanguageProvider initialLanguage="en">{children}</LanguageProvider>,
  });
}

const navigate = vi.hoisted(() => vi.fn());
vi.mock("@/lib/auth-navigation", () => ({ navigateTo: navigate }));
const state = vi.hoisted(() => ({ user: null as null | { role: string; verified: boolean }, ready: true, unavailable: false, run: vi.fn(), request: vi.fn() }));
vi.mock("@/components/auth-provider", async original => ({ ...await original<object>(), useAuth: () => state }));
afterEach(() => { cleanup(); state.run.mockReset(); state.request.mockReset(); state.user = null; state.ready = true; });
const fill = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

it("rejects a short registration password without calling the transport", async () => {
  render(<AuthForm mode="register" />);
  fill("Name", "Synthetic"); fill("Institutional email", "test@example.edu");
  fill("Password (at least 10 characters)", "short");
  fireEvent.submit(screen.getByRole("button", { name: "Create your account" }).closest("form")!);
  expect(await screen.findByRole("alert")).toHaveProperty("textContent", "Use at least 10 characters for your password.");
  expect(state.run).not.toHaveBeenCalled();
  expect(screen.queryByRole("option", { name: "Administrator" })).toBeNull();
});

it("registers an owner without altering the password and prevents duplicate submits", async () => {
  const register = vi.fn().mockResolvedValue(undefined);
  let finish!: () => void;
  state.run.mockImplementation(async operation => { await operation({ register }); await new Promise<void>(resolve => { finish = resolve; }); });
  render(<AuthForm mode="register" />);
  fill("Name", "Synthetic"); fill("Institutional email", "test@example.edu");
  fill("Account type", "owner"); fill("Password (at least 10 characters)", "  password  ");
  const form = screen.getByRole("button", { name: "Create your account" }).closest("form")!;
  fireEvent.submit(form); fireEvent.submit(form);
  await waitFor(() => expect(register).toHaveBeenCalledTimes(1));
  expect(register).toHaveBeenCalledWith(expect.objectContaining({ role: "owner", password: "  password  " }));
  finish();
  expect(await screen.findByRole("status")).toHaveProperty("textContent", expect.stringContaining("pending verification"));
});

it.each([["registration_conflict", 409, "Registration could not"], ["account_suspended", 403, "suspended"], ["invalid_credentials", 401, "Check your email"]])("shows sanitized %s feedback", async (code, status, text) => {
  state.run.mockRejectedValue(new ApiRequestError(status, code));
  render(<AuthForm mode="login" />);
  fill("Email", "test@example.edu"); fill("Password", "password123");
  fireEvent.submit(screen.getByRole("button", { name: "Sign in" }).closest("form")!);
  expect((await screen.findByRole("alert")).textContent).toContain(text);
});

it("uses a generic reset-request acknowledgement", async () => {
  state.run.mockResolvedValue(undefined);
  render(<AuthForm mode="forgot-password" />);
  fill("Email", "missing@example.edu");
  fireEvent.submit(screen.getByRole("button", { name: "Reset your password" }).closest("form")!);
  expect((await screen.findByRole("status")).textContent).toContain("If the account exists");
});

it("hides protected children during restoration and for unverified accounts", () => {
  state.ready = false;
  const { rerender } = render(<VerifiedStudent><p>Private content</p></VerifiedStudent>);
  expect(screen.queryByText("Private content")).toBeNull();
  state.ready = true; state.user = { role: "student", verified: false };
  rerender(<VerifiedStudent><p>Private content</p></VerifiedStudent>);
  expect(screen.queryByText("Private content")).toBeNull();
});

it("shows verification guidance and only permitted destinations", () => {
  state.user = { role: "owner", verified: false };
  render(<AccountView />);
  expect(screen.getByRole("heading", { name: "Institutional verification pending" })).toBeTruthy();
  expect(screen.queryByRole("link", { name: "Most fitting for me" })).toBeNull();
});


it("navigates a signed-in student using the returned authoritative identity", async () => {
  state.run.mockResolvedValue({ role: "student", verified: false });
  render(<AuthForm mode="login" />);
  fill("Email", "test@example.edu"); fill("Password", "synthetic password");
  fireEvent.submit(screen.getByRole("button", {name: "Sign in"}).closest("form")!);
  await waitFor(() => expect(navigate).toHaveBeenCalledWith("/"));
});

it("takes a recovery credential from memory without consuming it on open", async () => {
  window.__synapseResetCredential = "T".repeat(43);
  const completeReset = vi.fn().mockResolvedValue(undefined);
  state.run.mockImplementation(async op => { await op({ completeReset }); });
  render(<AuthForm mode="reset-password" />);
  expect(await screen.findByText("Recovery link ready. Choose a password to continue.")).toBeTruthy();
  expect(window.__synapseResetCredential).toBeUndefined();
  expect(completeReset).not.toHaveBeenCalled();
  fill("Password (at least 10 characters)", "synthetic password");
  fireEvent.submit(screen.getByRole("button", {name:"Choose a new password"}).closest("form")!);
  await waitFor(() => expect(completeReset).toHaveBeenCalledWith("T".repeat(43), "synthetic password"));
});


it("requests a new verification email through the authenticated session", async () => {
  state.user = { role: "student", verified: false };
  state.request.mockResolvedValue({ status: "queued" });
  render(<AccountView />);
  fireEvent.click(screen.getByRole("button", { name: "Request a new verification email" }));
  expect((await screen.findByRole("status")).textContent).toContain("A new verification email has been queued.");
  // The data export section also reads its last export (#253); one resend only.
  const resends = state.request.mock.calls.filter(([path]) => path === "/auth/verification/resend");
  expect(resends).toEqual([["/auth/verification/resend", { method: "POST" }]]);
});

it("explains the resend cooldown without pretending an email was sent", async () => {
  state.user = { role: "student", verified: false };
  state.request.mockRejectedValue(new ApiRequestError(429, "resend_too_soon"));
  render(<AccountView />);
  fireEvent.click(screen.getByRole("button", { name: "Request a new verification email" }));
  expect((await screen.findByRole("alert")).textContent).toContain("requested recently");
});

it("does not offer resend to verified users", () => {
  state.user = { role: "student", verified: true };
  render(<AccountView />);
  expect(screen.queryByRole("button", { name: "Request a new verification email" })).toBeNull();
});
