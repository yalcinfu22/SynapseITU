// Types and request of the candidate ranking (WBS-8.4, UC-11, FR-43; API of #117).
// The call needs the signed-in session (`useAuth().request`).
import type { AuthenticatedRequestOptions } from "@/lib/browser-session";

type Request = <T>(path: string, options?: AuthenticatedRequestOptions) => Promise<T>;

// One ranking call reads up to five CV summaries with the local model; the browser waits as long
// as for the AI search (the limit of the session's requests).
export const RANKING_TIMEOUT_MS = 150_000;

export type RankingMode = "llm" | "unranked" | "nothing_to_rank";
export type NotRanked = "no_summary" | "over_limit" | "ai_unavailable";

export interface RankingEvidence {
  requirement_id: string; // a requirement of the opportunity, or "general"
  phrase: string; // copied from the applicant's CV summary and checked by the server
}

export interface RankedCandidate {
  application_id: string;
  score: number | null;
  evidence: RankingEvidence[];
  with_evidence: string[]; // requirement ids that have an evidence phrase
  without_evidence: string[]; // requirement ids without one
  not_ranked: NotRanked | null;
}

export interface RankingResult {
  outcome: "ok" | "switch_off";
  mode: RankingMode | null;
  candidates: RankedCandidate[];
}

export const GENERAL = "general";

export function rankCandidates(request: Request, opportunityId: string): Promise<RankingResult> {
  return request<RankingResult>(
    `/opportunities/${encodeURIComponent(opportunityId)}/candidate-ranking`,
    { method: "POST", timeoutMs: RANKING_TIMEOUT_MS },
  );
}
