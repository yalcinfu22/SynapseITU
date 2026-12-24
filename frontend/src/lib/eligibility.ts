// Types and the request of the eligibility search (WBS-7.1, D-EP-2).
import { ApiRequestError } from "@/lib/api";

export type Verdict = "eligible" | "not_eligible" | "cannot_check";

export interface OpportunityOut {
  id: string;
  title: string;
  description: string;
  institution: string | null;
  /** The calendar day of the deadline in UTC. For a text, use `closes_at` when it is there. */
  deadline: string | null;
  /** The instant of the deadline (ISO 8601 with a zone); not in an answer with only a day. */
  closes_at?: string | null;
  work_time?: string | null;
  location_type?: string | null;
  city?: string | null;
  tags?: string[];
  institution_kind?: string | null;
}

export interface RequirementOut {
  requirement_id: string;
  rule_type: string;
  threshold: Record<string, unknown>;
  status: string;
  reason: string | null;
}

export interface SearchItem {
  opportunity: OpportunityOut;
  verdict: Verdict;
  blockers: string[];
  unmet: RequirementOut[];
  cannot_check: RequirementOut[];
  /** The student marked it as "not interested" (#139). Only with `includeHidden`. */
  hidden?: boolean;
}

export interface SearchResult {
  items: SearchItem[];
  hint: string | null;
  /** The working time of the student's profile preferences; it filters nothing. */
  work_time_preference?: string | null;
}

/** The filters on the details of an opportunity; an empty text is no filter. */
export interface DetailFilters {
  workTime: string;
  locationType: string;
  city: string;
  tag: string;
  institutionKind: string;
}

export const NO_DETAIL_FILTERS: DetailFilters = {
  workTime: "", locationType: "", city: "", tag: "", institutionKind: "",
};

export interface SearchQuery extends Partial<DetailFilters> {
  q: string;
  institution: string;
  eligibleOnly: boolean;
  includeHidden?: boolean;
}

const DETAIL_PARAMS: Record<keyof DetailFilters, string> = {
  workTime: "work_time",
  locationType: "location_type",
  city: "city",
  tag: "tag",
  institutionKind: "institution_kind",
};

/** One mark of the student's hidden list (#139). */
export interface HiddenItem {
  opportunity: OpportunityOut;
  hidden_at: string;
}

/** The part of the browser session (WBS-1.1) that a read needs. */
export interface SessionRead {
  get<T>(path: string): Promise<T>;
  refresh(): Promise<unknown>;
}

/**
 * One read with the credential of the browser session.
 *
 * After a temporary failure of the 10-minute refresh the session has the identity but no
 * access credential, and `get` answers 401 with no request. Then: one refresh and one more
 * read. When the server refused the credential, the session has no marker and this refresh
 * fails with no request, so the page never reads a third time.
 */
export async function readWithSession<T>(session: SessionRead, path: string): Promise<T> {
  try {
    return await session.get<T>(path);
  } catch (err) {
    if (!(err instanceof ApiRequestError && err.status === 401)) throw err;
    await session.refresh();
    return session.get<T>(path);
  }
}

export function searchOpportunities(
  session: SessionRead,
  query: SearchQuery,
): Promise<SearchResult> {
  const params = new URLSearchParams({ q: query.q, eligible_only: String(query.eligibleOnly) });
  if (query.institution) params.set("institution", query.institution);
  if (query.includeHidden) params.set("include_hidden", "true");
  for (const [key, param] of Object.entries(DETAIL_PARAMS) as [keyof DetailFilters, string][]) {
    const value = query[key]?.trim();
    if (value) params.set(param, value);
  }
  return readWithSession<SearchResult>(session, `/eligibility/opportunities?${params}`);
}

/** The opportunities that the student hid, newest first (#139). */
export async function listHiddenOpportunities(session: SessionRead): Promise<HiddenItem[]> {
  const body = await readWithSession<{ items: HiddenItem[] }>(
    session,
    "/eligibility/hidden-opportunities",
  );
  return body.items;
}

/** The POST form of the shared authenticated request (`useAuth().request`). */
export type SessionPost = (path: string, options: { method: "POST" }) => Promise<unknown>;

function action(post: SessionPost, opportunityId: string, name: "hide" | "show") {
  const id = encodeURIComponent(opportunityId);
  return post(`/eligibility/opportunities/${id}/${name}`, { method: "POST" });
}

/** Marks an opportunity as "not interested" (#139). A second call changes nothing. */
export function hideOpportunity(post: SessionPost, opportunityId: string): Promise<unknown> {
  return action(post, opportunityId, "hide");
}

/** Removes the mark (#139). No error when there is no mark. */
export function showOpportunity(post: SessionPost, opportunityId: string): Promise<unknown> {
  return action(post, opportunityId, "show");
}

/** The value of a requirement for the reason line, for example "MATLAB" or "EN C1". */
export function requirementDetail(r: RequirementOut): string {
  const t = r.threshold;
  switch (r.rule_type) {
    case "skill":
      return String(t.skill ?? "");
    case "degree_level":
      return String(t.min ?? "");
    case "language":
      return `${String(t.code ?? "").toUpperCase()} ${String(t.min ?? "")}`.trim();
    case "field_of_study":
      return Array.isArray(t.fields) ? t.fields.join(", ") : "";
    case "grade":
      return `${String(t.min ?? "")}/${String(t.scale ?? "")}`;
    default:
      return "";
  }
}
