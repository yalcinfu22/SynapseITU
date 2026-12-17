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

/** Asks for a new link for the logged-in user. */
export function resendVerification(): Promise<{ status: "queued" | "already_verified" }> {
  return apiFetch("/auth/verification/resend", { method: "POST" });
}
