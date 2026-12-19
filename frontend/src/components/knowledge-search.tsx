"use client";

// Search past answers before asking (WBS-10.1, UC-14, FR-52; UI-07). Anyone can search; every
// snippet links to its post inside its thread. With no answer, the page offers to ask the
// question on the board (UC-14 A1), and says so when only words were matched (UC-14 E1).
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState, ErrorState } from "@/components/ui/states";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/knowledge-search";
import { ApiRequestError } from "@/lib/api";
import { MAX_QUESTION, searchKnowledge, type SearchResult } from "@/lib/knowledge-search";

type State =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "done"; question: string; result: SearchResult }
  | { kind: "error"; message: string };

export function KnowledgeSearch({ onAsk }: { onAsk?: (question: string) => void }) {
  const { language } = useLanguage();
  const t = texts[language];
  const [question, setQuestion] = useState("");
  const [state, setState] = useState<State>({ kind: "idle" });

  async function submit(event: FormEvent) {
    event.preventDefault();
    const q = question.trim();
    if (state.kind === "loading") return;
    if (!q) {
      setState({ kind: "error", message: t.tooShort });
      return;
    }
    setState({ kind: "loading" });
    try {
      setState({ kind: "done", question: q, result: await searchKnowledge(q) });
    } catch (err) {
      const unavailable = err instanceof ApiRequestError && err.status === 503;
      setState({ kind: "error", message: unavailable ? t.unavailable : t.error });
    }
  }

  return (
    <Card as="section" aria-labelledby="knowledge-search-heading" className="mb-6">
      <h2 id="knowledge-search-heading" className="mb-3 font-semibold">{t.title}</h2>
      <form role="search" onSubmit={submit} className="flex flex-col gap-2 sm:flex-row sm:items-end">
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
          <label htmlFor="knowledge-question" className="text-sm font-medium">{t.label}</label>
          <input
            id="knowledge-question"
            type="search"
            value={question}
            maxLength={MAX_QUESTION}
            placeholder={t.placeholder}
            onChange={(e) => setQuestion(e.target.value)}
            className="min-h-11 w-full min-w-0 rounded-lg border border-[var(--input-border)] bg-[var(--surface)] px-3 py-2 text-sm"
          />
        </div>
        <Button type="submit" busy={state.kind === "loading"}>
          {state.kind === "loading" ? t.searching : t.search}
        </Button>
      </form>

      <div className="mt-4" aria-live="polite">
        {state.kind === "error" && <ErrorState message={state.message} />}
        {state.kind === "done" && state.result.mode === "full_text" && (
          <p className="mb-3 text-sm text-[var(--warning-foreground)]">{t.wordsOnly}</p>
        )}
        {state.kind === "done" && !state.result.answer_found && (
          <EmptyState message={t.noAnswer}>
            {onAsk && (
              <Button variant="secondary" onClick={() => onAsk(state.question)}>{t.askInstead}</Button>
            )}
          </EmptyState>
        )}
        {state.kind === "done" && state.result.answer_found && (
          <>
            <h3 className="mb-2 text-sm font-medium">{t.results}</h3>
            <ul className="flex flex-col gap-2">
              {state.result.items.map((s) => (
                <li key={s.post_id} className="rounded-lg border border-[var(--border)] p-3">
                  <Link href={s.link} className="font-medium text-[var(--primary)] underline">
                    {s.thread_title}
                  </Link>
                  <p className="mt-1 text-sm">{s.excerpt}</p>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </Card>
  );
}
