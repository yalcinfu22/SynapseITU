// "Export my data" on the account page (#140; background job of #253).
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { DataExport } from "@/components/data-export";
import { LanguageProvider } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/data-export";
import { ApiRequestError } from "@/lib/api";
import { canStart, exportBlob, type ExportJob } from "@/lib/data-export";
import { formatDateTime } from "@/lib/format-date";

const t = texts.en;
const state = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("@/components/auth-provider", async (original) => ({
  ...(await original<object>()),
  useAuth: () => state,
}));

const ZIP = { filename: "synapseitu-data-2026-12-18.zip", content_type: "application/zip", content_base64: btoa("PK\x03\x04zip") };
const LATER = new Date(Date.now() + 20 * 3_600_000).toISOString();
const PREPARING: ExportJob = {
  id: "8f9c1a2e-1111-4222-8333-444455556666", state: "preparing", created_at: new Date().toISOString(),
  finished_at: null, expires_at: null, next_export_at: LATER,
};
const READY: ExportJob = { ...PREPARING, state: "ready", finished_at: new Date().toISOString(), expires_at: LATER };
const saved: { name: string; href: string }[] = [];

/** Answers by path: the latest export, the start and the file. */
function server(answers: { latest?: unknown[]; start?: unknown; file?: unknown }) {
  const latest = [...(answers.latest ?? [null])];
  state.request = vi.fn(async (path: string) => {
    let answer: unknown;
    if (path === "/data-exports/latest") answer = latest.length > 1 ? latest.shift() : latest[0];
    else if (path === "/data-exports") answer = answers.start;
    else answer = answers.file;
    if (answer instanceof Error) throw answer;
    return answer;
  });
}

beforeEach(() => {
  server({});
  saved.length = 0;
  URL.createObjectURL = vi.fn(() => "blob:export");
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    saved.push({ name: this.download, href: this.href });
  });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

function show(pollMs?: number) {
  render(<LanguageProvider initialLanguage="en"><DataExport pollMs={pollMs} /></LanguageProvider>);
}

async function passwordField() {
  return (await screen.findByLabelText(new RegExp(t.password))) as HTMLInputElement;
}

function submit() {
  fireEvent.click(screen.getByRole("button", { name: t.submit }));
}

it("asks for the password again and starts the export in the background", async () => {
  server({ start: PREPARING });
  show();
  expect(screen.getByRole("heading", { name: t.title })).toBeTruthy();
  const password = await passwordField();
  expect(password.type).toBe("password");
  fireEvent.change(password, { target: { value: "correct horse battery" } });
  submit();

  expect(await screen.findByText(t.preparing)).toBeTruthy();
  expect(state.request).toHaveBeenCalledWith("/data-exports", {
    method: "POST",
    body: { password: "correct horse battery" },
  });
  expect(saved).toEqual([]); // the zip comes later
  // One export in 24 hours: the form is gone and the next time is shown.
  expect(screen.queryByRole("button", { name: t.submit })).toBeNull();
  expect(screen.getByText(t.nextAt(formatDateTime(LATER, "en")))).toBeTruthy();
});

it("checks an export in preparation again until it is ready, then downloads it", async () => {
  server({ latest: [PREPARING, PREPARING, READY], file: ZIP });
  show(20);
  expect(await screen.findByText(t.preparing)).toBeTruthy();

  const button = await screen.findByRole("button", { name: t.download }, { timeout: 2_000 });
  expect(screen.getByText(t.ready(formatDateTime(LATER, "en")))).toBeTruthy();
  fireEvent.click(button);

  expect(await screen.findByText(t.downloaded)).toBeTruthy();
  expect(state.request).toHaveBeenCalledWith(`/data-exports/${READY.id}/file`);
  expect(saved).toEqual([{ name: ZIP.filename, href: "blob:export" }]);
  expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:export");
  expect(document.querySelector("a[download]")).toBeNull(); // the temporary link is gone
});

it("stops checking once the export is no longer in preparation", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  server({ latest: [READY] });
  show(20);
  await screen.findByRole("button", { name: t.download });
  const calls = state.request.mock.calls.length;
  await act(async () => { vi.advanceTimersByTime(200); });
  expect(state.request.mock.calls.length).toBe(calls);
});

it("tells the user when the file has expired and shows the new state", async () => {
  const expired: ExportJob = { ...READY, state: "expired", expires_at: null };
  server({ latest: [READY, expired], file: new ApiRequestError(410, "export_expired") });
  show();
  fireEvent.click(await screen.findByRole("button", { name: t.download }));
  expect((await screen.findByRole("alert")).textContent).toBe(t.errors.expired);
  expect(await screen.findByText(t.expired)).toBeTruthy();
  expect(saved).toEqual([]);
});

it("makes the user wait 24 hours also after a failed export", async () => {
  server({ latest: [{ ...PREPARING, state: "failed" }] });
  show();
  expect(await screen.findByText(t.failed)).toBeTruthy();
  expect(await screen.findByText(t.nextAt(formatDateTime(LATER, "en")))).toBeTruthy();
  expect(screen.queryByLabelText(new RegExp(t.password))).toBeNull();
});

it("lets the user start again 24 hours after a failed export", async () => {
  const past = new Date(Date.now() - 1000).toISOString();
  server({ latest: [{ ...PREPARING, state: "failed", next_export_at: past }] });
  show();
  expect(await screen.findByText(t.failed)).toBeTruthy();
  expect(await passwordField()).toBeTruthy();
});

it("shows the form when the state cannot be loaded", async () => {
  server({ latest: [new TypeError("Failed to fetch")] });
  show();
  expect(await screen.findByText(t.loadError)).toBeTruthy();
  expect(await passwordField()).toBeTruthy();
});

it("turns the answer into the original zip bytes", async () => {
  const blob = exportBlob(ZIP);
  expect(blob.type).toBe("application/zip");
  expect(new Uint8Array(await blob.arrayBuffer())).toEqual(
    new Uint8Array([0x50, 0x4b, 0x03, 0x04, ..."zip"].map((c) => (typeof c === "number" ? c : c.charCodeAt(0)))),
  );
});

it("knows when a new export can start", () => {
  const now = new Date();
  expect(canStart(null, now)).toBe(true);
  expect(canStart(PREPARING, now)).toBe(false);
  expect(canStart({ ...PREPARING, state: "failed" }, now)).toBe(false);
  expect(canStart({ ...PREPARING, next_export_at: new Date(now.getTime() - 1).toISOString() }, now)).toBe(true);
});

it("needs a password before it asks the server", async () => {
  show();
  await passwordField();
  submit();
  expect(screen.getByText(t.errors.required)).toBeTruthy();
  expect(state.request).toHaveBeenCalledTimes(1); // only the state of the last export
});

it("marks a wrong password at the field and starts nothing", async () => {
  server({ start: new ApiRequestError(422, "invalid_password", ["password"]) });
  show();
  const password = await passwordField();
  fireEvent.change(password, { target: { value: "wrong password!" } });
  submit();

  expect(await screen.findByText(t.errors.invalid_password)).toBeTruthy();
  expect(password.getAttribute("aria-invalid")).toBe("true");
  expect(password.value).toBe(""); // the password is not kept
  expect(screen.queryByText(t.preparing)).toBeNull();
});

it.each([
  [new ApiRequestError(503, "not_configured"), t.errors.unavailable],
  [new ApiRequestError(429, "export_rate_limited"), t.errors.rate_limited],
  [new ApiRequestError(401, "not_authenticated"), t.errors.not_authenticated],
  [new TypeError("Failed to fetch"), t.errors.general],
])("tells the user when the start fails (%s)", async (failure, message) => {
  server({ start: failure });
  show();
  fireEvent.change(await passwordField(), { target: { value: "correct horse battery" } });
  submit();
  expect((await screen.findByRole("alert")).textContent).toBe(message);
});

it("sends one start when the button is pressed twice", async () => {
  let answer!: (value: ExportJob) => void;
  server({});
  const pending = new Promise<ExportJob>((resolve) => { answer = resolve; });
  const base = state.request;
  state.request = vi.fn((path: string, options?: object) => (path === "/data-exports" ? pending : base(path, options)));
  show();
  fireEvent.change(await passwordField(), { target: { value: "correct horse battery" } });
  const form = screen.getByRole("button", { name: t.submit }).closest("form")!;
  fireEvent.submit(form);
  fireEvent.submit(form);
  answer(PREPARING);
  await waitFor(() => expect(screen.getByText(t.preparing)).toBeTruthy());
  expect(state.request.mock.calls.filter(([path]) => path === "/data-exports")).toHaveLength(1);
});
