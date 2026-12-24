import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AdminShell } from "@/components/admin-shell";
import { AdminUniversityImport } from "@/components/admin-university-import";
import ImportPage from "@/app/administration/university-import/page";
import { LanguageProvider } from "@/i18n/language-provider";
import { LanguageSwitcher } from "@/components/layout/language-switcher";
import { ApiRequestError } from "@/lib/api";
import { IMPORT_RUNS, sourceLink } from "@/lib/university-import";

const state = vi.hoisted(() => ({
  get: vi.fn(),
  user: { id: "admin", role: "admin", suspended: false, sessionGeneration: 1 },
  ready: true,
}));
vi.mock("@/components/auth-provider", () => ({ useAuth: () => state }));

const run = {
  id: "run-1", outcome: "partial", started_at: "2026-12-19T10:00:00Z",
  finished_at: "2026-12-19T10:01:00Z", succeeded_sources: 1, failed_sources: 1,
};
const failed = {
  source_key: "dummy-failing", source_url: "https://university.example/catalog",
  status: "failed", attempts: 4, records_seen: 0, records_changed: 0, records_archived: 0,
  error_reason: "HTTP 503", last_success_at: "2026-12-18T10:00:00Z",
};
const good = { ...failed, source_key: "dummy-good", status: "succeeded", error_reason: null };
function show() {
  return render(
    <LanguageProvider initialLanguage="en"><LanguageSwitcher />
      <AdminShell><AdminUniversityImport /></AdminShell>
    </LanguageProvider>,
  );
}
beforeEach(() => {
  state.user = { id: "admin", role: "admin", suspended: false, sessionGeneration: 1 };
  state.get.mockImplementation(async path => path.includes("?") ? [run] : { ...run, sources: [failed, good] });
});
afterEach(() => { cleanup(); state.get.mockReset(); });

it("shows status counts and read-only source details in both languages", async () => {
  show();
  await screen.findByText("Successful sources: 1 · Failed sources: 1");
  fireEvent.click(screen.getByRole("button", { name: "View run details" }));
  await screen.findByText("Failure reason: HTTP 503");
  expect(screen.getAllByText(/Last successful update:/)).toHaveLength(2);
  expect(screen.getAllByRole("link", { name: failed.source_url })[0].getAttribute("href"))
    .toBe(failed.source_url);
  expect(state.get).toHaveBeenCalledWith(IMPORT_RUNS + "/run-1");
  fireEvent.click(screen.getByRole("button", { name: /^TR/ }));
  expect(screen.getByText("Hata nedeni: HTTP 503")).toBeTruthy();
});

it("denies a student without reading the report", () => {
  state.user = { ...state.user, role: "student" };
  show();
  expect(screen.getByRole("alert").textContent).toContain("Administrator access");
  expect(state.get).not.toHaveBeenCalled();
});

it("distinguishes an empty run list from a failed report and allows refresh", async () => {
  state.get.mockResolvedValueOnce([]);
  show();
  await screen.findByText("No import runs yet.");
  state.get.mockRejectedValueOnce(new ApiRequestError(503, "import_status_unavailable"));
  fireEvent.click(screen.getByRole("button", { name: "Refresh runs" }));
  await screen.findByRole("alert");
  expect(screen.queryByText("No import runs yet.")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Refresh runs" }));
  await screen.findByText("Successful sources: 1 · Failed sources: 1");
});

it("ignores details arriving after refreshing the runs", async () => {
  let resolve!: (value: unknown) => void;
  state.get.mockImplementation(path => path.includes("?") ? Promise.resolve([run])
    : new Promise(done => { resolve = done; }));
  show();
  fireEvent.click(await screen.findByRole("button", { name: "View run details" }));
  fireEvent.click(screen.getByRole("button", { name: "Refresh runs" }));
  await act(async () => resolve({ ...run, sources: [failed] }));
  expect(screen.queryByText("Failure reason: HTTP 503")).toBeNull();
});

it("does not make untrusted protocols or credentials clickable", () => {
  expect(sourceLink("javascript:alert(1)")).toBeNull();
  expect(sourceLink("https://u:secret@host.example")).toBeNull();
  expect(sourceLink("https://host.example/catalog")).toBe("https://host.example/catalog");
});

it("opens the failed run selected by an inbox notification", async () => {
  const id = "12345678-1234-4123-8123-123456789abc";
  const page = await ImportPage({ searchParams: Promise.resolve({ run: id }) });
  render(<LanguageProvider initialLanguage="en"><LanguageSwitcher /><AdminShell>{page}</AdminShell></LanguageProvider>);
  await screen.findByText("Failure reason: HTTP 503");
  expect(state.get).toHaveBeenCalledWith(IMPORT_RUNS + "/" + id);
});

it("ignores malformed or repeated run query parameters", async () => {
  expect((await ImportPage({ searchParams: Promise.resolve({ run: "../private" }) })).props.initialRunId).toBeUndefined();
  expect((await ImportPage({ searchParams: Promise.resolve({ run: ["one", "two"] }) })).props.initialRunId).toBeUndefined();
});
