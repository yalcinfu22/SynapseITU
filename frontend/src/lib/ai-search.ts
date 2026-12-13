// Types and the request of "Most fitting for me" (WBS-8.2, D-EP-4).
import { apiFetch } from "@/lib/api";
import type { OpportunityOut, RequirementOut } from "@/lib/eligibility";

export type Outcome = "ok" | "switch_off" | "no_cv_summary" | "limit_reached" | "empty_pool";
export type Mode = "llm" | "similarity" | "full_text";

export interface RunItem {
  opportunity: OpportunityOut;
  reason: string | null;
  missing_plus: RequirementOut[];
}

export interface RunResult {
  outcome: Outcome;
  mode: Mode | null;
  items: RunItem[];
}

/** One run. `key` makes the reservation of the run unique (one key for one run). */
export function runAiSearch(key: string): Promise<RunResult> {
  return apiFetch<RunResult>("/ai-search/runs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ key }),
  });
}
