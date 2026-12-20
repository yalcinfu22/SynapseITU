"use client";

// One board with its Questions and Discussions tabs (WBS-9.1, UC-12, FR-46, FR-47; UI-07).
// Anyone reads it without an account; verified users ask and start discussions.
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { PostForm, PostMeta, postingBlock } from "@/components/board-posts";
import { KnowledgeSearch } from "@/components/knowledge-search";
import { useInstitutions } from "@/components/use-institutions";
import { Card } from "@/components/ui/card";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/boards";
import { boostTexts } from "@/i18n/resources/question-boosts";
import { StatusBadge } from "@/components/ui/status-badge";
import { commonTexts } from "@/i18n/resources/common";
import { ApiRequestError } from "@/lib/api";
import {
  PAGE_SIZE,
  createThread,
  getBoard,
  listThreads,
  postLink,
  type Board,
  type ThreadKind,
  type ThreadSummary,
} from "@/lib/boards";
import { getOpportunity } from "@/lib/opportunities";

const LINK = "font-medium text-[var(--primary)] underline";
const KINDS: ThreadKind[] = ["question", "discussion"];

function useBoardTitle(board: Board | null): string | null {
  const { language } = useLanguage();
  const t = texts[language];
  const institutions = useInstitutions();
  const [opportunityTitle, setOpportunityTitle] = useState<string | null>(null);

  useEffect(() => {
    if (!board?.opportunity_id) return;
    let live = true;
    getOpportunity(board.opportunity_id)
      .then((o) => { if (live) setOpportunityTitle(o.title); })
      .catch(() => { /* the generic title stays */ });
    return () => { live = false; };
  }, [board?.opportunity_id]);

  if (!board) return null;
  if (board.scope === "general") return t.generalTitle;
  if (board.scope === "institution") {
    const name = institutions?.find((i) => i.id === board.institution_id)?.name;
    return name ? t.institutionTitle(name) : t.boardFallback;
  }
  return opportunityTitle ? t.opportunityTitle(opportunityTitle) : t.boardFallback;
}

/** A question to start the form with (from the knowledge search), and a counter so that the
 * same question asked twice still refreshes the form. */
interface Draft {
  title: string;
  n: number;
}

function Threads({ board, kind, draft }: { board: Board; kind: ThreadKind; draft?: Draft }) {
  const { user, ready, request } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];
  const [offset, setOffset] = useState(0);
  const [reload, setReload] = useState(0);
  // Each answer remembers the page it belongs to: a different page shows as loading.
  const [loaded, setLoaded] = useState<{ key: string; items: ThreadSummary[] | null } | null>(null);
  const key = `${offset}-${reload}`;
  const items = loaded?.key === key ? loaded.items : null;
  const failed = loaded?.key === key && loaded.items === null;
  const block = postingBlock(user, t);

  useEffect(() => {
    if (!ready) return;
    let live = true;
    listThreads(board.id, kind, offset, user ? request : undefined)
      .then((result) => { if (live) setLoaded({ key, items: result.items }); })
      .catch(() => { if (live) setLoaded({ key, items: null }); });
    return () => { live = false; };
  }, [board.id, kind, offset, ready, user, request, key]);

  async function post(data: { title: string; body: string }) {
    await createThread(request, board.id, { kind, ...data });
    setOffset(0);
    setReload((r) => r + 1);
  }

  return (
    <div className="flex flex-col gap-4">
      <Card as="section" aria-labelledby="new-thread-heading">
        <h2 id="new-thread-heading" className="mb-3 font-semibold">
          {kind === "question" ? t.ask : t.startDiscussion}
        </h2>
        {block ? (
          <p className="text-sm text-[var(--muted)]">
            {block}{" "}
            {!user && <Link href="/login" className={LINK}>{commonTexts[language].login}</Link>}
          </p>
        ) : (
          <PostForm key={`${kind}-${draft?.n ?? 0}`} withTitle submitLabel={t.post} onSubmit={post}
            initialTitle={kind === "question" ? draft?.title : undefined} />
        )}
      </Card>

      {failed && (
        <ErrorState message={t.loadError}>
          <button type="button" className="self-start underline" onClick={() => setReload((r) => r + 1)}>
            {t.retry}
          </button>
        </ErrorState>
      )}
      {!failed && items === null && <LoadingState message={t.loading} />}
      {items?.length === 0 && offset === 0 && (
        <EmptyState message={kind === "question" ? t.emptyQuestions : t.emptyDiscussions} />
      )}
      {items && items.length > 0 && (
        <ul className="flex flex-col gap-3">
          {items.map(({ thread, reply_count, boost_credits = 0 }) => (
            <Card as="li" key={thread.id}>
              <h3 className="min-w-0 font-semibold">
                <Link href={postLink(thread.id)} className="hover:underline">{thread.title}</Link>
              </h3>
              <div className="mt-1 flex flex-wrap items-center gap-2">
                <PostMeta post={thread} />
                {thread.kind === "question" && thread.question_state === "open" && boost_credits > 0 &&
                  <StatusBadge tone="warning">{boostTexts[language].publicBoost(boost_credits)}</StatusBadge>}
              </div>
              <p className="mt-2 line-clamp-2 text-sm">{thread.body}</p>
              <p className="mt-2 text-sm text-[var(--muted)]">
                {t.score(thread.score)} · {t.replies(reply_count)}
              </p>
            </Card>
          ))}
        </ul>
      )}
      {items && (offset > 0 || items.length === PAGE_SIZE) && (
        <div className="flex flex-wrap gap-3">
          <button type="button" className={LINK} disabled={offset === 0}
            onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}>
            {t.previous}
          </button>
          <button type="button" className={LINK} disabled={items.length < PAGE_SIZE}
            onClick={() => setOffset((o) => o + PAGE_SIZE)}>
            {t.next}
          </button>
        </div>
      )}
    </div>
  );
}

/** Links to the institutions' boards, from the general board (FR-46.1). */
function InstitutionBoards() {
  const institutions = useInstitutions();
  const { language } = useLanguage();
  const t = texts[language];
  if (!institutions || institutions.length === 0) return null;
  return (
    <section aria-labelledby="institution-boards" className="mt-8">
      <h2 id="institution-boards" className="mb-3 text-lg font-semibold">{t.institutionBoards}</h2>
      <ul className="flex flex-wrap gap-2">
        {institutions.map((i) => (
          <li key={i.id}>
            <Link href={`/boards?institution=${i.id}`}
              className="inline-flex min-h-11 items-center rounded-lg border border-[var(--border)] px-3 py-2 text-sm hover:bg-[var(--surface-hover)]">
              {i.name}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function BoardPage() {
  const params = useSearchParams();
  const opportunity = params.get("opportunity") ?? undefined;
  const institution = params.get("institution") ?? undefined;
  const { language } = useLanguage();
  const t = texts[language];
  const target = `${opportunity ?? ""}|${institution ?? ""}`;
  // The answer remembers which board it belongs to: another board shows as loading.
  const [loaded, setLoaded] = useState<
    { target: string; board: Board | null; error: "missing" | "failed" | null } | null
  >(null);
  const current = loaded?.target === target ? loaded : null;
  const board = current?.board ?? null;
  const error = current?.error ?? null;
  const [kind, setKind] = useState<ThreadKind>("question");
  const [draft, setDraft] = useState<Draft | undefined>(undefined);
  const title = useBoardTitle(board);

  // UC-14 A1: no past answer, so offer to ask the same question on this board.
  function askOnBoard(question: string) {
    setKind("question");
    setDraft((d) => ({ title: question.slice(0, 200), n: (d?.n ?? 0) + 1 }));
    requestAnimationFrame(() => {
      document.getElementById("new-thread-heading")?.scrollIntoView?.();
      document.getElementById("post-title")?.focus();
    });
  }

  useEffect(() => {
    let live = true;
    getBoard({ opportunity, institution })
      .then((b) => { if (live) setLoaded({ target, board: b, error: null }); })
      .catch((err) => {
        const missing = err instanceof ApiRequestError && err.status === 404;
        if (live) setLoaded({ target, board: null, error: missing ? "missing" : "failed" });
      });
    return () => { live = false; };
  }, [opportunity, institution, target]);

  return (
    <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-4xl px-4 py-8 sm:px-6">
      {(opportunity || institution) && (
        <Link href="/boards" className={`text-sm ${LINK}`}>{t.backGeneral}</Link>
      )}
      <h1 className="mb-6 mt-2 text-2xl font-semibold sm:text-3xl">{title ?? t.boardFallback}</h1>
      {error === "missing" && <EmptyState message={t.boardMissing} />}
      {error === "failed" && <ErrorState message={t.loadError} />}
      {!error && !board && <LoadingState message={t.loading} />}
      {board && (
        <>
          <KnowledgeSearch onAsk={askOnBoard} />
          <div role="tablist" aria-label={title ?? t.boardFallback} className="mb-4 flex gap-2">
            {KINDS.map((k) => (
              <button
                key={k}
                type="button"
                role="tab"
                aria-selected={kind === k}
                onClick={() => setKind(k)}
                className={`min-h-11 rounded-lg px-4 py-2 text-sm font-medium ${
                  kind === k
                    ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                    : "border border-[var(--border)] hover:bg-[var(--surface-hover)]"
                }`}
              >
                {t.tabs[k]}
              </button>
            ))}
          </div>
          <div role="tabpanel">
            <Threads key={kind} board={board} kind={kind} draft={draft} />
          </div>
          {board.scope === "general" && <InstitutionBoards />}
        </>
      )}
    </main>
  );
}
