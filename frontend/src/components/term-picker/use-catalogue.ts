"use client";

// What the term picker knows of the catalogue: the list of a kind, the check of saved texts and
// the suggestions for a typed text. Requests go through the session of the signed-in user.
import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import {
  MAX_TERM_QUERY,
  allTerms,
  matchTerms,
  sameSpelling as same,
  searchTerms,
  type Term,
  type TermKind,
} from "@/lib/catalogue";

/** The wait after the last key before the suggestions are asked. */
export const SUGGESTION_WAIT_MS = 150;

interface TermList {
  state: "loading" | "ready" | "unavailable";
  spellings: Map<string, Term>;
  names: Map<string, Term>;
}

const NO_LIST: TermList = { state: "loading", spellings: new Map(), names: new Map() };

function listOf(terms: Term[]): TermList {
  const spellings = new Map<string, Term>();
  const names = new Map<string, Term>();
  for (const term of terms) {
    names.set(term.name, term);
    for (const spelling of [term.name, term.tr, ...(term.aliases ?? [])]) {
      spellings.set(same(spelling), term);
    }
  }
  return { state: "ready", spellings, names };
}

/**
 * What the catalogue says of a text: its entry, null (it is not in the list) or undefined (not
 * checked: the answer is not here yet, or the catalogue cannot be reached). The texts of `texts`
 * that the list does not have are checked with one request.
 */
export function useCatalogue(kind: TermKind, texts: string[]) {
  const { request } = useAuth();
  const [list, setList] = useState(NO_LIST);
  const [matched, setMatched] = useState<Map<string, string | null>>(() => new Map());
  const asked = useRef(new Set<string>());
  const mounted = useRef(false);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  useEffect(() => {
    let live = true;
    allTerms(request, kind).then(
      (terms) => { if (live) setList(listOf(terms)); },
      () => { if (live) setList({ ...NO_LIST, state: "unavailable" }); },
    );
    return () => { live = false; };
  }, [request, kind]);

  useEffect(() => {
    if (list.state !== "ready") return;
    const open = texts.filter(
      (text) => text && !list.spellings.has(same(text)) && !asked.current.has(text),
    );
    if (open.length === 0) return;
    for (const text of open) asked.current.add(text);
    matchTerms(request, kind, open).then(
      (found) => {
        if (mounted.current) setMatched((known) => new Map([...known, ...found]));
      },
      () => undefined, // Not checked: the texts keep no mark.
    );
  }, [request, kind, list, texts]);

  const entry = useCallback(
    (text: string): Term | null | undefined => {
      const listed = list.spellings.get(same(text));
      if (listed) return listed;
      const name = matched.get(text);
      if (name === undefined) return undefined;
      return name === null ? null : list.names.get(name) ?? { name, tr: name };
    },
    [list, matched],
  );

  return { ready: list.state === "ready", unavailable: list.state === "unavailable", entry };
}

/** The entries that the typed text suggests, or null while there is no answer for this text. */
export function useSuggestions(kind: TermKind, text: string, on: boolean): Term[] | null {
  const { request } = useAuth();
  const [answer, setAnswer] = useState<{ text: string; items: Term[] } | null>(null);
  const q = text.trim();

  useEffect(() => {
    if (!on || !q || q.length > MAX_TERM_QUERY) return;
    let live = true;
    const timer = setTimeout(() => {
      searchTerms(request, kind, q).then(
        (items) => { if (live) setAnswer({ text: q, items }); },
        () => undefined, // No suggestions; the text can still be added as typed.
      );
    }, SUGGESTION_WAIT_MS);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [request, kind, q, on]);

  return answer?.text === q ? answer.items : null;
}
