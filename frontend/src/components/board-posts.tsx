"use client";

// Building blocks of the board pages (WBS-9.1, UI-07): who wrote a post (role and member
// label, FR-50), its badges (owner answer, best answer, FR-49), voting (FR-48), reporting
// (FR-51) and the posting form (FR-47). The server checks every rule again.
import { useState, type FormEvent } from "react";
import { useAuth, type User } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { StatusBadge } from "@/components/ui/status-badge";
import { useLanguage } from "@/i18n/language-provider";
import { texts, type BoardTexts } from "@/i18n/resources/boards";
import { ApiRequestError } from "@/lib/api";
import { report, vote, type Post } from "@/lib/boards";
import { formatDateTime } from "@/lib/format-date";

const TEXTAREA =
  "min-h-11 w-full min-w-0 rounded-lg border border-[var(--input-border)] bg-[var(--surface)] px-3 py-2 text-sm";

/** Why the user cannot post, vote or report, or null when they can (FR-47, N-03). */
export function postingBlock(user: User | null, t: BoardTexts): string | null {
  if (!user) return t.loginToPost;
  if (user.suspended) return t.suspended;
  if (!user.verified) return t.verifyToPost;
  return null;
}

export function PostMeta({ post }: { post: Post }) {
  const { language } = useLanguage();
  const t = texts[language];
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm text-[var(--muted)]">
      <span>{post.author_id ? (t.roles[post.author_role] ?? post.author_role) : t.deletedAuthor}</span>
      {post.member_label && (
        <StatusBadge tone="success">{t.memberLabels[post.member_label]}</StatusBadge>
      )}
      {post.owner_answer && <StatusBadge tone="warning">{t.ownerAnswer}</StatusBadge>}
      {post.accepted && <StatusBadge tone="success">{t.bestAnswer}</StatusBadge>}
      <span>· {formatDateTime(post.created_at, language)}</span>
    </div>
  );
}

/** Up and down votes with the score; the same vote again withdraws it (FR-48). */
export function Votes({ post }: { post: Post }) {
  const { user, request } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];
  const [score, setScore] = useState(post.score);
  const [mine, setMine] = useState(post.my_vote);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const blocked = postingBlock(user, t) !== null || user?.id === post.author_id;

  async function send(value: 1 | -1) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const result = await vote(request, post.id, value);
      setScore(result.score);
      setMine(result.my_vote);
    } catch (err) {
      const code = err instanceof ApiRequestError ? err.code : "";
      setError(t.voteErrors[code] ?? t.voteErrors.general);
    } finally {
      setBusy(false);
    }
  }

  const button = (value: 1 | -1, label: string, symbol: string) => (
    <button
      type="button"
      aria-label={label}
      aria-pressed={mine === value}
      disabled={blocked || busy}
      onClick={() => void send(value)}
      className={`inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg border text-base disabled:opacity-50 ${
        mine === value
          ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]"
          : "border-[var(--border)] hover:bg-[var(--surface-hover)]"
      }`}
    >
      {symbol}
    </button>
  );

  return (
    <div className="flex flex-wrap items-center gap-2">
      {button(1, t.upvote, "▲")}
      <span className="min-w-8 text-center text-sm font-medium" aria-live="polite">{t.score(score)}</span>
      {button(-1, t.downvote, "▼")}
      {error && <p role="alert" className="text-sm text-[var(--error-foreground)]">{error}</p>}
    </div>
  );
}

/** Report a post with a reason; once per reporter and post (FR-51). */
export function ReportControl({ post }: { post: Post }) {
  const { user, request } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  if (postingBlock(user, t) !== null || result?.ok) {
    return result?.ok ? <p role="status" className="text-sm text-[var(--success-foreground)]">{result.text}</p> : null;
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || !reason.trim()) return;
    setBusy(true);
    try {
      await report(request, post.id, reason.trim());
      setResult({ ok: true, text: t.reported });
    } catch (err) {
      const code = err instanceof ApiRequestError ? err.code : "";
      setResult({ ok: false, text: t.reportErrors[code] ?? t.reportErrors.general });
    } finally {
      setBusy(false);
    }
  }

  if (!open) {
    return (
      <Button variant="secondary" onClick={() => setOpen(true)}>{t.reportButton}</Button>
    );
  }
  return (
    <form onSubmit={submit} className="flex w-full flex-col gap-2" aria-label={t.reportTitle}>
      <label htmlFor={`report-${post.id}`} className="text-sm font-medium">{t.reportReason}</label>
      <textarea id={`report-${post.id}`} rows={2} maxLength={500} required value={reason}
        onChange={(e) => setReason(e.target.value)} className={TEXTAREA} />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="danger" busy={busy}>{t.sendReport}</Button>
        <Button variant="secondary" onClick={() => setOpen(false)}>{t.cancel}</Button>
      </div>
      {result && !result.ok && (
        <p role="alert" className="text-sm text-[var(--error-foreground)]">{result.text}</p>
      )}
    </form>
  );
}

/** A new question or discussion (with a title) or a reply (body only). On failure the text
 * stays in the form. */
export function PostForm({
  withTitle,
  submitLabel,
  onSubmit,
  initialTitle = "",
}: {
  withTitle: boolean;
  submitLabel: string;
  onSubmit: (data: { title: string; body: string }) => Promise<void>;
  /** A title to start from, e.g. the question a knowledge search found no answer for. */
  initialTitle?: string;
}) {
  const { language } = useLanguage();
  const t = texts[language];
  const [title, setTitle] = useState(initialTitle);
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await onSubmit({ title: title.trim(), body: body.trim() });
      setTitle("");
      setBody("");
    } catch (err) {
      setError(err instanceof ApiRequestError && err.status === 422 ? t.postInvalid : t.postError);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-3">
      {withTitle && (
        <FormField id="post-title" label={t.title} value={title} required maxLength={200}
          onChange={(e) => setTitle(e.target.value)} />
      )}
      <div className="flex min-w-0 flex-col gap-1.5">
        <label htmlFor="post-body" className="text-sm font-medium">
          {t.body}<span aria-hidden="true"> *</span>
        </label>
        <textarea id="post-body" rows={4} required maxLength={10_000} value={body}
          onChange={(e) => setBody(e.target.value)} className={TEXTAREA} />
      </div>
      {error && <p role="alert" className="text-sm text-[var(--error-foreground)]">{error}</p>}
      <div>
        <Button type="submit" busy={busy}>{busy ? t.posting : submitLabel}</Button>
      </div>
    </form>
  );
}
