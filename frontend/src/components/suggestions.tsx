"use client";

// Suggestions under a text field, like a professional network's skill field: known terms
// appear while the user types, and any other text can still be entered (a <datalist>, not a
// closed list). Suggestions are optional: a failed or slow request shows none.
import { useEffect, useState } from "react";
import { useLanguage } from "@/i18n/language-provider";
import {
  fetchSuggestions,
  lastListItem,
  type Suggestion,
  type SuggestionKind,
} from "@/lib/suggestions";

/** Wait until the user pauses typing before asking the server. */
export const SUGGESTION_DELAY_MS = 250;

/** The suggestions for the text of a field; for a comma-separated list, for its last item. */
export function useSuggestions(
  kind: SuggestionKind,
  text: string,
  { list = false }: { list?: boolean } = {},
): Suggestion[] {
  const { language } = useLanguage();
  const [found, setFound] = useState<{ query: string; items: Suggestion[] }>({
    query: "",
    items: [],
  });
  const [head, query] = list ? lastListItem(text) : ["", text];
  const wanted = query.trim();

  useEffect(() => {
    if (!wanted) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      fetchSuggestions(kind, wanted, language, controller.signal)
        .then((items) => setFound({ query: `${language}:${wanted}`, items }))
        .catch(() => undefined); // no suggestions; the field still works
    }, SUGGESTION_DELAY_MS);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [kind, wanted, language]);

  // Only the answer to the current text: an old answer is never shown.
  if (!wanted || found.query !== `${language}:${wanted}`) return [];
  // A list keeps its earlier items: the option is the whole new text of the field.
  return found.items
    .filter((item) => item.value.toLowerCase() !== wanted.toLowerCase())
    .map((item) => ({ value: `${head}${item.value}`, label: item.label }));
}

export function SuggestionList({ id, items }: { id: string; items: Suggestion[] }) {
  return (
    <datalist id={id}>
      {items.map((item) => (
        <option key={item.value} value={item.value}>
          {item.label !== item.value && !item.value.endsWith(item.label) ? item.label : undefined}
        </option>
      ))}
    </datalist>
  );
}
