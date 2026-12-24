// Types and requests of applications and interest requests (WBS-6.1, FR-30 to FR-33).
// Every call needs the signed-in session (`useAuth().request`), except the member count.
import { apiFetch } from "@/lib/api";
import type { AuthenticatedRequestOptions } from "@/lib/browser-session";

export type Status = "submitted" | "under_review" | "accepted" | "rejected" | "withdrawn";
export type OwnerStatus = "under_review" | "accepted" | "rejected";
export type InterestStatus = "pending" | "accepted" | "declined" | "withdrawn";
export type Decision = "accepted" | "declined" | "withdrawn";

/** The status changes each side can make (backend OWNER_MOVES and STUDENT_MOVES, FR-31). */
export const OWNER_MOVES: Partial<Record<Status, OwnerStatus[]>> = {
  submitted: ["under_review", "accepted", "rejected"],
  under_review: ["accepted", "rejected"],
};
export const CAN_WITHDRAW: Status[] = ["submitted", "under_review"];

export interface HistoryEntry {
  previous_status: Status | null;
  new_status: Status;
  actor_id: string | null;
  occurred_at: string;
}

export interface Application {
  id: string;
  opportunity_id: string;
  student_id: string;
  /** Only in the owner's applicant list. */
  student_name?: string | null;
  status: Status;
  created_at: string;
  updated_at: string;
  history: HistoryEntry[];
}

export interface InterestRequest {
  id: string;
  opportunity_id: string;
  student_id: string;
  owner_id: string;
  initiator: "student" | "owner";
  message: string | null;
  status: InterestStatus;
  created_at: string;
  updated_at: string;
  decided_at: string | null;
  /** The other person for the reader: the e-mail only once the request is accepted. */
  other_party?: { name: string; email: string | null } | null;
}

type Request = <T>(path: string, options?: AuthenticatedRequestOptions) => Promise<T>;

const id = encodeURIComponent;

export function apply(request: Request, opportunityId: string): Promise<Application> {
  return request<Application>(`/opportunities/${id(opportunityId)}/applications`, { method: "POST" });
}

export function myApplications(request: Request): Promise<{ items: Application[] }> {
  return request<{ items: Application[] }>("/applications/mine");
}

export function applicants(request: Request, opportunityId: string): Promise<{ items: Application[] }> {
  return request<{ items: Application[] }>(`/opportunities/${id(opportunityId)}/applications`);
}

/** Accepted students of an opportunity (FR-50). `members` is null unless the reader is its
 * owner or one of the members; everyone sees the count. */
export interface Members {
  count: number;
  members: { name: string; since: string }[] | null;
}

export async function opportunityMembers(opportunityId: string, request?: Request): Promise<Members> {
  const path = `/opportunities/${id(opportunityId)}/members`;
  const data: unknown = await (request ? request<unknown>(path) : apiFetch<unknown>(path));
  const value = data as Partial<Members> | null;
  const list = value?.members;
  const valid = typeof value?.count === "number" && (list === null || (Array.isArray(list) &&
    list.every((m) => typeof m?.name === "string" && typeof m?.since === "string")));
  if (!valid) throw new Error("Unexpected members answer.");
  return { count: value!.count!, members: list ?? null };
}

export function changeApplicationStatus(
  request: Request,
  applicationId: string,
  status: OwnerStatus | "withdrawn",
): Promise<Application> {
  return request<Application>(`/applications/${id(applicationId)}/status`, {
    method: "POST",
    body: { status },
  });
}

export function sendInterestRequest(
  request: Request,
  opportunityId: string,
  data: { message?: string; student_id?: string },
): Promise<InterestRequest> {
  const body: Record<string, string> = {};
  if (data.message?.trim()) body.message = data.message.trim();
  if (data.student_id) body.student_id = data.student_id;
  return request<InterestRequest>(`/opportunities/${id(opportunityId)}/interest-requests`, {
    method: "POST",
    body,
  });
}

export function myInterestRequests(request: Request): Promise<{ items: InterestRequest[] }> {
  return request<{ items: InterestRequest[] }>("/interest-requests/mine");
}

export function decideInterestRequest(
  request: Request,
  requestId: string,
  decision: Decision,
): Promise<InterestRequest> {
  return request<InterestRequest>(`/interest-requests/${id(requestId)}/decision`, {
    method: "POST",
    body: { decision },
  });
}

/** The requirement ids a 409 `not_eligible` names (`requirements.<id>`), and whether the
 * profile itself is missing. */
export function eligibilityProblems(fields: readonly string[]): { requirements: string[]; profile: boolean } {
  return {
    requirements: fields.filter((f) => f.startsWith("requirements.")).map((f) => f.slice(13)),
    profile: fields.includes("profile"),
  };
}

/** Whose turn it is on an interest request, seen by the signed-in user. */
export function interestSide(r: InterestRequest, userId: string): "sender" | "receiver" | null {
  const mine = r.initiator === "student" ? r.student_id : r.owner_id;
  const theirs = r.initiator === "student" ? r.owner_id : r.student_id;
  if (mine === userId) return "sender";
  if (theirs === userId) return "receiver";
  return null;
}

/** A short, stable label for a person whose name the platform does not show yet (no user
 * directory before WBS-1.1). */
export function shortId(value: string): string {
  return value.replace(/-/g, "").slice(0, 8);
}
