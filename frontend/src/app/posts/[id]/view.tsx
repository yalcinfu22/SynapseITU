"use client";

// One thread: the question or discussion, its replies, votes, the best answer, reports and
// the reply form (WBS-9.1, UC-12, UC-13; FR-47 to FR-51; UI-07). Anyone reads it.
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { PostForm, PostMeta, ReportControl, Votes, postingBlock } from "@/components/board-posts";
import { QuestionBoostControls } from "@/components/question-boost-controls";
import { boostTexts } from "@/i18n/resources/question-boosts";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states";
import { StatusBadge } from "@/components/ui/status-badge";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/boards";
import { commonTexts } from "@/i18n/resources/common";
import { ApiRequestError } from "@/lib/api";
import { acceptAnswer, getThread, reply, type Post, type Thread } from "@/lib/boards";

const LINK = "font-medium text-[var(--primary)] underline";

function PostCard({
  post,
  heading,
  canAccept,
  onAccept,
}: {
  post: Post;
  heading?: string;
  canAccept: boolean;
  onAccept: (post: Post) => void;
}) {
  const { language } = useLanguage();
  const t = texts[language];
  const highlighted = post.owner_answer || post.accepted;
  return (
    <Card as="article" id={`post-${post.id}`} aria-label={heading ?? undefined}
      className={`scroll-mt-24 ${highlighted ? "border-[var(--primary)]" : ""}`}>
      {heading && <h1 className="mb-1 text-2xl font-semibold sm:text-3xl">{heading}</h1>}
      <PostMeta post={post} />
      <p className="mt-3 whitespace-pre-line">{post.body}</p>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <Votes post={post} />
        {canAccept && (
          <Button variant="secondary" onClick={() => onAccept(post)}>{t.accept}</Button>
        )}
        <ReportControl post={post} />
      </div>
    </Card>
  );
}

export function ThreadPage() {
  const { id } = useParams<{ id: string }>();
  // A new id in the URL (a link inside the app) starts fresh, so the previous thread is not
  // shown, and a reply or vote cannot go to it, while the next one loads (review of #169).
  return <ThreadView key={id} id={id} />;
}

function ThreadView({ id }: { id: string }) {
  const { user, ready, request } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];
  const [thread, setThread] = useState<Thread | null>(null);
  const [error, setError] = useState<"missing" | "failed" | null>(null);
  const [reload, setReload] = useState(0);
  const [asking, setAsking] = useState<Post | null>(null);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    if (!ready) return;
    let live = true;
    getThread(id, user ? request : undefined)
      .then((result) => { if (live) { setThread(result); setError(null); } })
      .catch((err) => {
        if (live) setError(err instanceof ApiRequestError && err.status === 404 ? "missing" : "failed");
      });
    return () => { live = false; };
  }, [id, ready, user, request, reload]);

  // A link to a reply (#post-<id>) scrolls to it once the thread is shown.
  useEffect(() => {
    if (!thread || typeof window === "undefined" || !window.location.hash) return;
    document.getElementById(window.location.hash.slice(1))?.scrollIntoView?.();
  }, [thread]);

  async function confirmAccept() {
    const answer = asking;
    setAsking(null);
    if (!answer || !thread) return;
    try {
      await acceptAnswer(request, thread.thread.id, answer.id);
      setNote({ ok: true, text: t.accepted });
      setThread(previous => previous ? {
        ...previous, thread: { ...previous.thread, question_state: "closed" },
      } : previous);
      setReload((r) => r + 1);
    } catch (err) {
      const code = err instanceof ApiRequestError ? err.code : "";
      setNote({ ok: false, text: t.acceptErrors[code] ?? t.acceptErrors.general });
    }
  }

  async function sendReply(data: { body: string }) {
    if (!thread) return;
    await reply(request, thread.thread.id, data.body);
    setReload((r) => r + 1);
  }

  if (error === "missing") return <Main><EmptyState message={t.threadMissing} /></Main>;
  if (error === "failed") return <Main><ErrorState message={t.threadLoadError} /></Main>;
  if (!thread) return <Main><LoadingState message={t.loading} /></Main>;

  const question = thread.thread;
  const decided = thread.replies.some((r) => r.accepted);
  const closed = question.kind === "question" && question.question_state === "closed";
  // Only the asker of a question chooses, once, a reply by someone else whose account exists.
  const asker = question.kind === "question" && user?.id === question.author_id && !decided && !closed
    && postingBlock(user, t) === null;
  const block = postingBlock(user, t);

  return (
    <Main>
      <Link href="/boards" className={`text-sm ${LINK}`}>{t.backGeneral}</Link>
      <div className="mt-2 mb-1">
        <StatusBadge>{question.kind === "question" ? t.question : t.discussion}</StatusBadge>
        {closed && <StatusBadge>{boostTexts[language].closed}</StatusBadge>}
      </div>
      <div className="flex flex-col gap-4">
        <PostCard post={question} heading={question.title ?? ""} canAccept={false} onAccept={setAsking} />
        {asker && user && <QuestionBoostControls
          key={`${question.id}:${user.id}:${user.sessionGeneration}`}
          questionId={question.id} identity={user}
          onClosed={() => {
            setThread(previous => previous ? {
              ...previous, thread: { ...previous.thread, question_state: "closed" },
            } : previous);
            setReload(value => value + 1);
          }}
        />}
        {note && (
          <p role={note.ok ? "status" : "alert"}
            className={`text-sm ${note.ok ? "text-[var(--success-foreground)]" : "text-[var(--error-foreground)]"}`}>
            {note.text}
          </p>
        )}
        <section aria-label={t.replies(thread.replies.length)} className="flex flex-col gap-3">
          <h2 className="text-lg font-semibold">{t.replies(thread.replies.length)}</h2>
          {thread.replies.map((r) => (
            <PostCard key={r.id} post={r} onAccept={setAsking}
              canAccept={asker && r.author_id !== null && r.author_id !== user?.id} />
          ))}
        </section>
        <Card as="section" aria-labelledby="reply-heading">
          <h2 id="reply-heading" className="mb-3 font-semibold">{t.replyTitle}</h2>
          {closed ? <p className="text-sm">{boostTexts[language].closed}</p> : block ? (
            <p className="text-sm text-[var(--muted)]">
              {block}{" "}
              {!user && <Link href="/login" className={LINK}>{commonTexts[language].login}</Link>}
            </p>
          ) : (
            <PostForm withTitle={false} submitLabel={t.replyButton} onSubmit={sendReply} />
          )}
        </Card>
      </div>
      <ConfirmDialog
        open={asking !== null}
        title={t.acceptTitle}
        message={t.acceptMessage}
        confirmLabel={t.accept}
        onConfirm={() => void confirmAccept()}
        onCancel={() => setAsking(null)}
      />
    </Main>
  );
}

function Main({ children }: { children: React.ReactNode }) {
  return (
    <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-4xl px-4 py-8 sm:px-6">
      {children}
    </main>
  );
}
