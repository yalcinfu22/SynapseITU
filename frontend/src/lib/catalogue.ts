// The catalogue of skills and interests that the platform knows by name (the term picker).
// GET /catalogue/terms lists or searches the entries; POST /catalogue/terms/match says which
// entry a text is a spelling of. The comparison of spellings is the backend's: the client only
// knows that two texts that differ in case alone are the same spelling.
import type { AuthenticatedRequestOptions } from "@/lib/browser-session";

export type TermKind = "skill" | "interest";

/** One entry. The English name is its identity: the text that a profile or a requirement stores. */
export interface Term {
  name: string;
  tr: string;
  /** Other spellings of the same thing; only in the full list. */
  aliases?: string[];
  /** The spelling that matched the query; only in an answer to a query. */
  matched?: string;
}

export type CatalogueRequest = <T>(
  path: string,
  options?: AuthenticatedRequestOptions,
) => Promise<T>;

/** The search does not take a longer text, and no entry has a longer spelling. */
export const MAX_TERM_QUERY = 50;
const MAX_MATCH_TEXTS = 50;

function rows(answer: unknown): Term[] {
  const items = (answer as { items?: unknown } | null)?.items;
  if (!Array.isArray(items)) throw new Error("catalogue: unexpected answer");
  return items.filter(
    (item): item is Term => typeof item?.name === "string" && typeof item?.tr === "string",
  );
}

/** Never throws at the call: a failure is a rejected promise. */
function ask(
  request: CatalogueRequest,
  path: string,
  options?: AuthenticatedRequestOptions,
): Promise<unknown> {
  try {
    return Promise.resolve(request<unknown>(path, options));
  } catch (error) {
    return Promise.reject(error);
  }
}

const lists = new WeakMap<CatalogueRequest, Map<TermKind, Promise<Term[]>>>();

/** All entries of a kind, with both names and the aliases. One request for each session; a
 *  failure is not kept, so a later page asks again. */
export function allTerms(request: CatalogueRequest, kind: TermKind): Promise<Term[]> {
  let byKind = lists.get(request);
  if (!byKind) {
    byKind = new Map();
    lists.set(request, byKind);
  }
  let list = byKind.get(kind);
  if (!list) {
    const asked = ask(request, `/catalogue/terms?kind=${kind}`).then(rows);
    list = asked;
    byKind.set(kind, asked);
    asked.catch(() => {
      if (byKind.get(kind) === asked) byKind.delete(kind);
    });
  }
  return list;
}

/** The entries that a typed text suggests, best first. */
export function searchTerms(
  request: CatalogueRequest,
  kind: TermKind,
  q: string,
  limit = 8,
): Promise<Term[]> {
  const query = new URLSearchParams({ kind, q, limit: String(limit) });
  return ask(request, `/catalogue/terms?${query}`).then(rows);
}

async function askMatches(
  request: CatalogueRequest,
  kind: TermKind,
  texts: string[],
): Promise<Map<string, string | null>> {
  const found = new Map<string, string | null>();
  for (let start = 0; start < texts.length; start += MAX_MATCH_TEXTS) {
    const part = texts.slice(start, start + MAX_MATCH_TEXTS);
    const answer = await ask(request, "/catalogue/terms/match", {
      method: "POST",
      body: { kind, texts: part },
    });
    const items = (answer as { items?: unknown } | null)?.items;
    if (!Array.isArray(items)) throw new Error("catalogue: unexpected answer");
    for (const item of items) {
      if (typeof item?.text === "string") {
        found.set(item.text, typeof item.name === "string" ? item.name : null);
      }
    }
  }
  return found;
}

const checks = new WeakMap<CatalogueRequest, Map<string, Promise<Map<string, string | null>>>>();

/** For each text: the English name of the entry that has this spelling, or null. A text is
 *  asked once in a session, also while its answer is open; a failure is not kept. */
export async function matchTerms(
  request: CatalogueRequest,
  kind: TermKind,
  texts: string[],
): Promise<Map<string, string | null>> {
  const known = checks.get(request) ?? new Map<string, Promise<Map<string, string | null>>>();
  checks.set(request, known);
  const key = (text: string) => `${kind}:${text}`;

  const open = texts.filter((text) => !known.has(key(text)));
  if (open.length > 0) {
    const asked = askMatches(request, kind, open);
    for (const text of open) known.set(key(text), asked);
    asked.catch(() => {
      for (const text of open) known.delete(key(text));
    });
  }

  const found = new Map<string, string | null>();
  for (const text of texts) {
    const name = (await known.get(key(text)))?.get(text);
    if (name !== undefined) found.set(text, name);
  }
  return found;
}

/** The text to store for a typed text: the name of its entry, or the text itself when it is
 *  not in the list or the catalogue cannot be reached. */
export async function settleTerm(
  request: CatalogueRequest,
  kind: TermKind,
  text: string,
): Promise<string> {
  try {
    const listed = (await allTerms(request, kind)).find((term) =>
      [term.name, term.tr, ...(term.aliases ?? [])].some(
        (spelling) => sameSpelling(spelling) === sameSpelling(text),
      ),
    );
    if (listed) return listed.name;
    return (await matchTerms(request, kind, [text])).get(text) ?? text;
  } catch {
    return text;
  }
}

/** Two texts that differ in case alone are one spelling. Every other comparison is the backend's. */
export function sameSpelling(text: string): string {
  return text.trim().toLowerCase();
}

/** The name of an entry in the language of the user. */
export function termLabel(term: Term, language: "tr" | "en"): string {
  return language === "tr" ? term.tr : term.name;
}
