export type Outcome =
  | "ready_ordinary"
  | "ready_paid"
  | "switch_off"
  | "no_cv"
  | "consent_required"
  | "opportunity_unavailable"
  | "no_requirements"
  | "invalid_requirements"
  | "confirmation_required"
  | "insufficient_credits";

export type Decision = "pending" | "accepted" | "rejected";

export interface AdaptationRequest {
  opportunity_id: string;
  key: string;
  confirmed_cost?: number;
}

export interface Preflight {
  outcome: Outcome;
  remaining_runs: number | null;
  credit_balance: number | null;
  extra_run_cost: number | null;
}

export interface Assessment {
  requirement_id: string;
  status: "met" | "partly_met" | "missing";
  evidence_ids: string[];
}

export interface Suggestion {
  id: number;
  kind: "highlight" | "reorder_section" | "add_keyword" | "reword";
  evidence_ids: string[];
  decision: Decision;
  replacement: string | null;
}

export interface Adaptation {
  id: string;
  cv_document_id: string;
  opportunity_id: string;
  assessments: Assessment[];
  suggestions: Suggestion[];
  evidence: Record<string, string>;
}