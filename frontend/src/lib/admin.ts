export type ManagedUser = { id: string; name: string; email: string;
  role: "student" | "owner" | "admin"; verified: boolean; suspended: boolean };
export type Setting = { key: string; value: number | boolean };
export type Audit = { id: string; admin_id: string | null; action: string;
  target_type: string; target_ref: string; occurred_at: string; details: Record<string, number | boolean | string> };
export type Items<T> = { items: T[] };
export const PAGE_SIZE = 20;
export const CREDIT_MAX = 2_147_483_647;
export const numericKeys = [
  "monthly_limit", "answer_upvote_reward", "accepted_answer_reward", "profile_completion_reward",
  "verified_user_post_reward", "minimum_question_boost", "extra_cv_adaptor_run_cost",
] as const;
export const features = ["ai_search", "cv_adaptor", "cv_summary", "discovery", "candidate_ranking", "chatbot", "knowledge_search"] as const;
export function validSetting(key: string, value: string) {
  const minimum = key === "minimum_question_boost" ? 1 : 0;
  return /^\d+$/.test(value) && Number.isSafeInteger(Number(value)) &&
    Number(value) >= minimum && Number(value) <= CREDIT_MAX;
}
export function queryPath(path: string, form: HTMLFormElement, cursor?: [string, string]) {
  const params = new URLSearchParams({ limit: String(PAGE_SIZE) });
  for (const [key, value] of new FormData(form)) {
    if (typeof value !== "string" || !value.trim()) continue;
    params.set(key, ["since", "until"].includes(key) ? new Date(value).toISOString() : value.trim());
  }
  if (cursor) params.set(...cursor);
  return path + "?" + params.toString();
}
