// Types and private tab storage of "Most fitting for me" (WBS-8.2, D-EP-4).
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
  /** More than 0 only with "empty_pool": all eligible opportunities are hidden (#139). */
  hidden_eligible?: number;
}

export const AI_SEARCH_STORAGE_PREFIX = "synapseitu.most-fitting.";

export function clearAiSearchStorage(): void {
  try {
    const storage = window.sessionStorage;
    for (let index = storage.length - 1; index >= 0; index--) {
      const key = storage.key(index);
      if (key?.startsWith(AI_SEARCH_STORAGE_PREFIX)) storage.removeItem(key);
    }
  } catch {
    // Storage can be unavailable in this browser.
  }
}
