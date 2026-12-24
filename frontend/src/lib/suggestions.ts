// Known terms for the skill, interest and field-of-study fields (GET /suggestions). Anyone can
// read them: the catalogue and published data only, never other students' profiles.
import { apiFetch } from "@/lib/api";
import type { Language } from "@/i18n/language-provider";

export type SuggestionKind = "skill" | "interest" | "field_of_study";

export interface Suggestion {
  /** What the field stores: the catalogue's English name, or the term as published. */
  value: string;
  /** What the user reads, in the page language. */
  label: string;
}

export async function fetchSuggestions(
  kind: SuggestionKind,
  query: string,
  language: Language,
  signal?: AbortSignal,
): Promise<Suggestion[]> {
  const params = new URLSearchParams({ kind, q: query, lang: language, limit: "8" });
  const result = await apiFetch<unknown>(`/suggestions?${params}`, { signal });
  // Suggestions are optional: an answer of another shape gives none, never a broken form.
  const items = (result as { items?: unknown } | null)?.items;
  return Array.isArray(items) ? items.filter(isSuggestion) : [];
}

function isSuggestion(item: unknown): item is Suggestion {
  const candidate = item as Partial<Suggestion> | null;
  return typeof candidate?.value === "string" && typeof candidate.label === "string";
}

/** The part of a comma-separated list that is being typed: "EE, Comp" → ["EE, ", "Comp"]. */
export function lastListItem(text: string): [string, string] {
  const comma = text.lastIndexOf(",");
  if (comma < 0) return ["", text];
  const head = text.slice(0, comma + 1);
  return [`${head.trimEnd()} `, text.slice(comma + 1).trimStart()];
}
