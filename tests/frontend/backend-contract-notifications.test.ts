import { afterEach, expect, it, vi } from "vitest";
import { apiFetch } from "@/lib/api";

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

it("apiFetch returns a backend-shaped success list unchanged", async () => {
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.test");
  const page = { items: [{ id: "n1", kind: "answers", target: { kind: "question", id: "q1" }, created_at: "2026-01-01T00:00:00Z", read_at: null }] };
  vi.stubGlobal("fetch", vi.fn(async () => Response.json(page)));
  await expect(apiFetch("/notifications")).resolves.toEqual(page);
});
