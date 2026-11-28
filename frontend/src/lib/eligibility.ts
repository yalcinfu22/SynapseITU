// Types and the request of the eligibility search (WBS-7.1, D-EP-2).
import { apiFetch } from "@/lib/api";

export type Verdict = "eligible" | "not_eligible" | "cannot_check";

export interface OpportunityOut {
  id: string;
  title: string;
  description: string;
  institution: string | null;
  deadline: string | null;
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
}

export interface SearchResult {
  items: SearchItem[];
  hint: string | null;
}

export interface SearchQuery {
  q: string;
  institution: string;
  eligibleOnly: boolean;
}

export function searchOpportunities(query: SearchQuery): Promise<SearchResult> {
  const params = new URLSearchParams({ q: query.q, eligible_only: String(query.eligibleOnly) });
  if (query.institution) params.set("institution", query.institution);
  return apiFetch<SearchResult>(`/eligibility/opportunities?${params}`);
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
