// Types and requests of opportunity management (WBS-5.1, FR-25, FR-26, FR-73).
// Reading a published opportunity and the institution list needs no account; everything an
// owner does goes through the signed-in session (`useAuth().request`).
import { apiFetch } from "@/lib/api";
import type { AuthenticatedRequestOptions } from "@/lib/browser-session";

export type Status = "draft" | "open" | "closed" | "archived";
export type RuleType = "degree_level" | "field_of_study" | "skill" | "language" | "grade";
export type Action = "publish" | "close" | "reopen" | "archive";

export const RULE_TYPES: RuleType[] = ["skill", "language", "degree_level", "field_of_study", "grade"];
export const DEGREE_LEVELS = [
  "bachelor_student", "bachelor", "master_student", "master", "phd_student", "phd",
] as const;
export const CEFR_LEVELS = ["A1", "A2", "B1", "B2", "C1", "C2"] as const;

export const WORK_TIMES = ["full_time", "part_time", "flexible"] as const;
export const LOCATION_TYPES = ["on_site", "hybrid", "remote"] as const;
export const PROJECT_STATUSES = ["planned", "ongoing", "completed"] as const;
export const MAX_TAGS = 10;
export type WorkTime = (typeof WORK_TIMES)[number];
export type LocationType = (typeof LOCATION_TYPES)[number];
export type ProjectStatus = (typeof PROJECT_STATUSES)[number];

/** What the owner chooses to publish as the contact of the opportunity. */
export interface Contact {
  name?: string;
  email?: string;
  phone?: string;
  url?: string;
}

/** The optional details of an opportunity; older servers leave them out. */
export interface OpportunityDetails {
  work_time?: WorkTime | null;
  location_type?: LocationType | null;
  city?: string | null;
  project_status?: ProjectStatus | null;
  tags?: string[];
  contact?: Contact | null;
}

/** The status changes an owner can make from each status (backend TRANSITIONS, FR-26, FR-73). */
export const ACTIONS: Record<Status, Action[]> = {
  draft: ["publish", "archive"],
  open: ["close", "archive"],
  closed: ["reopen", "archive"],
  archived: [],
};

export interface Requirement {
  id: string;
  rule_type: RuleType;
  threshold: Record<string, unknown>;
  must_have: boolean;
  weight: number;
}

export interface Opportunity extends OpportunityDetails {
  id: string;
  owner_id: string | null;
  institution_id: string;
  title: string;
  description: string;
  deadline: string;
  status: Status;
  requirements: Requirement[];
  published_at: string | null;
  created_at: string;
  updated_at: string;
}

export const INSTITUTION_KINDS = [
  "university", "hospital", "private_company", "state_institution", "research_center", "ngo", "other",
] as const;
export type InstitutionKind = (typeof INSTITUTION_KINDS)[number];

/** What students read about an institution on each of its opportunities. */
export interface InstitutionInfo {
  kind?: InstitutionKind | null;
  city?: string | null;
  website?: string | null;
  about?: string | null;
}

export interface Institution extends InstitutionInfo {
  id: string;
  name: string;
}

export interface RequirementInput {
  rule_type: RuleType;
  threshold: Record<string, unknown>;
  must_have: boolean;
  weight: number;
}

export interface OpportunityInput extends OpportunityDetails {
  title: string;
  description: string;
  institution_id: string;
  deadline: string;
  requirements: RequirementInput[];
}

type Request = <T>(path: string, options?: AuthenticatedRequestOptions) => Promise<T>;

export function listInstitutions(): Promise<{ items: Institution[] }> {
  return apiFetch<{ items: Institution[] }>("/institutions");
}

function isInstitution(value: unknown): value is Institution {
  const v = value as Partial<Institution> | null;
  return typeof v === "object" && v !== null && typeof v.id === "string" && typeof v.name === "string";
}

/** The institution that verified the signed-in owner's account, or null: the one they can describe. */
export async function myInstitution(request: Request): Promise<Institution | null> {
  const found = await request<unknown>("/institutions/mine");
  return isInstitution(found) ? found : null;
}

export async function updateInstitution(
  request: Request,
  id: string,
  info: InstitutionInfo,
): Promise<Institution> {
  const saved = await request<unknown>(`/institutions/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: info,
  });
  if (!isInstitution(saved)) throw new Error("unexpected institution response");
  return saved;
}

/** A visitor reads a published opportunity; the signed-in owner also reads their draft. */
export function getOpportunity(id: string, request?: Request): Promise<Opportunity> {
  const path = `/opportunities/${encodeURIComponent(id)}`;
  return request ? request<Opportunity>(path) : apiFetch<Opportunity>(path);
}

export function listMine(request: Request): Promise<{ items: Opportunity[] }> {
  return request<{ items: Opportunity[] }>("/opportunities/mine");
}

export function createOpportunity(
  request: Request,
  data: OpportunityInput,
  publish: boolean,
): Promise<Opportunity> {
  return request<Opportunity>("/opportunities", { method: "POST", body: { ...data, publish } });
}

export function updateOpportunity(
  request: Request,
  id: string,
  data: OpportunityInput,
): Promise<Opportunity> {
  return request<Opportunity>(`/opportunities/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: data,
  });
}

export function changeStatus(request: Request, id: string, action: Action): Promise<Opportunity> {
  return request<Opportunity>(`/opportunities/${encodeURIComponent(id)}/${action}`, {
    method: "POST",
  });
}

// --- The requirement rows of the form ---------------------------------------------------

/** How much a requirement counts. "required" blocks applying when it is not met (eligibility,
 * WBS-7.1); the other two are plus requirements, which only ranking may use. */
export type Importance = "required" | "preferred" | "optional";
export const IMPORTANCES: Importance[] = ["required", "preferred", "optional"];

/** Each level as the stored pair (opportunities/schemas.py): no new field, so every module
 * that reads must_have and weight keeps working. "optional" keeps the old default weight. */
export const IMPORTANCE_VALUES: Record<Importance, { must_have: boolean; weight: number }> = {
  required: { must_have: true, weight: 1 },
  preferred: { must_have: false, weight: 2 },
  optional: { must_have: false, weight: 1 },
};

/** The level of a stored requirement: a plus requirement with weight 2 or more is preferred. */
export function importanceOf(requirement: { must_have: boolean; weight: number }): Importance {
  if (requirement.must_have) return "required";
  return requirement.weight >= IMPORTANCE_VALUES.preferred.weight ? "preferred" : "optional";
}

/** One editable requirement row: every rule type's inputs as text, so typing never loses input. */
export interface RequirementRow {
  key: string;
  rule_type: RuleType;
  importance: Importance;
  /** Kept from the stored requirement until the owner chooses another level. */
  weight: string;
  skill: string;
  language: string;
  level: string;
  degree: string;
  fields: string;
  gradeMin: string;
  gradeScale: string;
}

let rowCounter = 0;

export function emptyRow(rule_type: RuleType = "skill"): RequirementRow {
  rowCounter += 1;
  return {
    key: `row-${rowCounter}`,
    rule_type,
    importance: "required",
    weight: String(IMPORTANCE_VALUES.required.weight),
    skill: "",
    language: "",
    level: "B2",
    degree: "bachelor",
    fields: "",
    gradeMin: "",
    gradeScale: "4",
  };
}

/** The threshold the backend expects for the row's rule type (opportunities/requirements.py). */
export function thresholdOf(row: RequirementRow): Record<string, unknown> {
  switch (row.rule_type) {
    case "skill":
      return { skill: row.skill.trim() };
    case "language":
      return { code: row.language.trim().toLowerCase(), min: row.level };
    case "degree_level":
      return { min: row.degree };
    case "field_of_study":
      return { fields: row.fields.split(",").map((f) => f.trim()).filter(Boolean) };
    case "grade":
      return { min: Number(row.gradeMin), scale: Number(row.gradeScale) };
  }
}

/** The row with another level: its preset weight replaces the stored one. */
export function withImportance(row: RequirementRow, importance: Importance): RequirementRow {
  return { ...row, importance, weight: String(IMPORTANCE_VALUES[importance].weight) };
}

export function requirementOf(row: RequirementRow): RequirementInput {
  return {
    rule_type: row.rule_type,
    threshold: thresholdOf(row),
    must_have: IMPORTANCE_VALUES[row.importance].must_have,
    weight: Number(row.weight),
  };
}

/** The row of a stored requirement, for editing. */
export function rowOf(requirement: Requirement): RequirementRow {
  const t = requirement.threshold;
  const row = emptyRow(requirement.rule_type);
  row.importance = importanceOf(requirement);
  row.weight = String(requirement.weight);
  if (requirement.rule_type === "skill") row.skill = String(t.skill ?? "");
  if (requirement.rule_type === "language") {
    row.language = String(t.code ?? "");
    row.level = String(t.min ?? "B2");
  }
  if (requirement.rule_type === "degree_level") row.degree = String(t.min ?? "bachelor");
  if (requirement.rule_type === "field_of_study") {
    row.fields = Array.isArray(t.fields) ? t.fields.join(", ") : "";
  }
  if (requirement.rule_type === "grade") {
    row.gradeMin = String(t.min ?? "");
    row.gradeScale = String(t.scale ?? "4");
  }
  return row;
}

// --- Dates ------------------------------------------------------------------------------

/** `<input type="datetime-local">` value (local time) → ISO time with a zone, as the API needs. */
export function deadlineToApi(local: string): string {
  const date = new Date(local);
  return Number.isNaN(date.getTime()) ? "" : date.toISOString();
}

/** ISO time from the API → `<input type="datetime-local">` value in local time. */
export function deadlineToInput(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 16);
}
