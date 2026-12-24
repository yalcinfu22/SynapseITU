// Requests of the e-mail verification (WBS-1.2; FR-02).
import { apiFetch } from "@/lib/api";

export type VerifyStatus = "verified" | "already_verified";

/** Sends the token of the e-mail link. No login: the token is the proof. */
export function verifyEmail(token: string): Promise<{ status: VerifyStatus }> {
  return apiFetch<{ status: VerifyStatus }>("/auth/verify", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token }),
  });
}
