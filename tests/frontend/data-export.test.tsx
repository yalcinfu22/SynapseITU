// "Export my data" on the account page (#140, first phase).
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { DataExport } from "@/components/data-export";
import { LanguageProvider } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/data-export";
import { ApiRequestError } from "@/lib/api";
import { exportBlob } from "@/lib/data-export";

const t = texts.en;
const state = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("@/components/auth-provider", async (original) => ({
  ...(await original<object>()),
  useAuth: () => state,
}));

const ZIP = { filename: "synapseitu-data-2026-12-18.zip", content_type: "application/zip", content_base64: btoa("PK\x03\x04zip") };
const saved: { name: string; href: string }[] = [];

beforeEach(() => {
  state.request = vi.fn();
  saved.length = 0;
  URL.createObjectURL = vi.fn(() => "blob:export");
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    saved.push({ name: this.download, href: this.href });
  });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function show() {
  render(<LanguageProvider initialLanguage="en"><DataExport /></LanguageProvider>);
  return screen.getByLabelText(new RegExp(t.password)) as HTMLInputElement;
}

function submit() {
  fireEvent.click(screen.getByRole("button", { name: t.submit }));
}

it("asks for the password again and saves the zip", async () => {
  state.request.mockResolvedValue(ZIP);
  const password = show();
  expect(screen.getByRole("heading", { name: t.title })).toBeTruthy();
  expect(password.type).toBe("password");
  fireEvent.change(password, { target: { value: "correct horse battery" } });
  submit();

  expect(await screen.findByText(t.done)).toBeTruthy();
  expect(state.request).toHaveBeenCalledWith("/data-exports", {
    method: "POST",
    body: { password: "correct horse battery" },
    timeoutMs: 60_000,
  });
  expect(saved).toEqual([{ name: ZIP.filename, href: "blob:export" }]);
  expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:export");
  expect(password.value).toBe(""); // the password is not kept
  expect(document.querySelector("a[download]")).toBeNull(); // the temporary link is gone
});

it("turns the answer into the original zip bytes", async () => {
  const blob = exportBlob(ZIP);
  expect(blob.type).toBe("application/zip");
  expect(new Uint8Array(await blob.arrayBuffer())).toEqual(
    new Uint8Array([0x50, 0x4b, 0x03, 0x04, ..."zip"].map((c) => (typeof c === "number" ? c : c.charCodeAt(0)))),
  );
});

it("needs a password before it asks the server", () => {
  show();
  submit();
  expect(screen.getByText(t.errors.required)).toBeTruthy();
  expect(state.request).not.toHaveBeenCalled();
});

it("marks a wrong password at the field and saves nothing", async () => {
  state.request.mockRejectedValue(new ApiRequestError(422, "invalid_password", ["password"]));
  const password = show();
  fireEvent.change(password, { target: { value: "wrong password!" } });
  submit();

  expect(await screen.findByText(t.errors.invalid_password)).toBeTruthy();
  expect(password.getAttribute("aria-invalid")).toBe("true");
  expect(saved).toEqual([]);
  expect(screen.queryByText(t.done)).toBeNull();
});

it.each([
  [new ApiRequestError(503, "export_unavailable"), t.errors.unavailable],
  [new ApiRequestError(429, "export_rate_limited"), t.errors.rate_limited],
  [new ApiRequestError(503, "export_too_large"), t.errors.too_large],
  [new ApiRequestError(401, "not_authenticated"), t.errors.not_authenticated],
  [new TypeError("Failed to fetch"), t.errors.general],
])("tells the user when the export fails (%s)", async (failure, message) => {
  state.request.mockRejectedValue(failure);
  fireEvent.change(show(), { target: { value: "correct horse battery" } });
  submit();
  expect((await screen.findByRole("alert")).textContent).toBe(message);
  expect(saved).toEqual([]);
});

it("sends one request when the button is pressed twice", async () => {
  let answer!: (value: typeof ZIP) => void;
  state.request.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
  fireEvent.change(show(), { target: { value: "correct horse battery" } });
  const form = screen.getByRole("button", { name: t.submit }).closest("form")!;
  fireEvent.submit(form);
  fireEvent.submit(form);
  answer(ZIP);
  await waitFor(() => expect(saved).toHaveLength(1));
  expect(state.request).toHaveBeenCalledTimes(1);
});
