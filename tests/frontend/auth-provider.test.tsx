import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AuthProvider, useAuth } from "@/components/auth-provider";

const mock = vi.hoisted(() => ({ invalidate: () => {}, refresh: vi.fn(), get: vi.fn(), request: vi.fn(), dispose: vi.fn() }));
vi.mock("@/lib/browser-session", () => ({
  createBrowserSession: (options: { onInvalidate: () => void }) => {
    mock.invalidate = options.onInvalidate;
    return mock;
  },
}));
const student = { id: "student", role: "student", verified: true, suspended: false };
function Identity() { const { user } = useAuth(); return <p>{user?.id ?? "signed out"}</p>; }
afterEach(() => { cleanup(); vi.restoreAllMocks(); mock.get.mockReset(); mock.refresh.mockReset(); });

it("preserves the same identity during a background refresh", async () => {
  let tick!: () => void;
  vi.spyOn(window, "setInterval").mockImplementation((callback, delay) => { if (delay === 10 * 60_000) tick = callback as () => void; return 1; });
  mock.refresh.mockResolvedValue(undefined); mock.get.mockResolvedValue(student);
  render(<AuthProvider><Identity /></AuthProvider>);
  await screen.findByText("student");
  let finish!: () => void;
  mock.refresh.mockImplementationOnce(() => new Promise<void>(resolve => { finish = resolve; }));
  act(() => tick());
  expect(screen.getByText("student")).toBeTruthy();
  await act(async () => { finish(); });
  await screen.findByText("student");
});

it("cannot restore stale identity after an account invalidation", async () => {
  let finish!: (value: typeof student) => void;
  mock.refresh.mockResolvedValue(undefined);
  mock.get.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  render(<AuthProvider><Identity /></AuthProvider>);
  await waitFor(() => expect(mock.get).toHaveBeenCalled());
  act(() => mock.invalidate());
  await act(async () => finish(student));
  expect(screen.getByText("signed out")).toBeTruthy();
});


it("exposes the shared request without exposing the session credential", async () => {
  mock.refresh.mockResolvedValue(undefined);
  mock.get.mockResolvedValue(student);
  mock.request.mockResolvedValueOnce({ conversation_id: "synthetic" });
  let request!: ReturnType<typeof useAuth>["request"];
  function Consumer() {
    request = useAuth().request;
    return <Identity />;
  }
  render(<AuthProvider><Consumer /></AuthProvider>);
  await screen.findByText("student");
  await expect(request("/chat/conversations", { method: "POST" })).resolves.toEqual({ conversation_id: "synthetic" });
  expect(mock.request).toHaveBeenCalledWith("/chat/conversations", { method: "POST" });
});
