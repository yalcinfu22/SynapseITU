"use client";

// University chatbot (WBS-10.3, UC-15, UI-08; Design Spec 4.5).
// Each answer links the records it used (NFR-24). A failure keeps the conversation, and the
// student can send the question again (FR-54). Page body only: the layout comes with WBS-14.4.
import Link from "next/link";
import { useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/chat";
import { ApiRequestError } from "@/lib/api";
import {
  sendMessage,
  sourceHref,
  startConversation,
  type ChatKind,
  type ChatOutcome,
  type ChatSource,
} from "@/lib/chat";

type Texts = (typeof texts)["tr"];
type ErrorKey = keyof Texts["errors"];

interface Entry {
  role: "user" | "assistant";
  text: string;
  kind?: ChatKind;
  sources?: ChatSource[];
}

type Status =
  | { kind: "idle" }
  | { kind: "sending" }
  | { kind: "failed"; error: ErrorKey; question: string }
  | { kind: "outcome"; outcome: Exclude<ChatOutcome, "ok"> };

function errorKey(err: unknown): ErrorKey {
  if (!(err instanceof ApiRequestError)) return "general";
  if (err.status === 401) return "loginRequired";
  if (err.code === "not_verified") return "notVerified";
  if (err.code === "not_configured") return "notConfigured";
  if (err.code === "ai_unavailable") return "ai_unavailable";
  return "general";
}

function SourceLink({ source }: { source: ChatSource }) {
  const href = sourceHref(source);
  if (!href) return <span>{source.title}</span>;
  if (href.startsWith("/")) {
    return (
      <Link href={href} className="underline">
        {source.title}
      </Link>
    );
  }
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className="underline">
      {source.title}
    </a>
  );
}

function Message({ entry, t }: { entry: Entry; t: Texts }) {
  const mine = entry.role === "user";
  return (
    <li className={`flex ${mine ? "justify-end" : "justify-start"}`}>
      <div className={`max-w-[80%] rounded-lg px-4 py-2 ${mine ? "bg-gray-900 text-white" : "bg-gray-100"}`}>
        <p className="sr-only">{mine ? t.you : t.assistant}</p>
        <p className="whitespace-pre-wrap">{entry.text}</p>
        {entry.sources && entry.sources.length > 0 && (
          <div className="mt-2 text-sm">
            <p className="font-medium">{t.sources}</p>
            <ul className="list-disc pl-5">
              {entry.sources.map((source) => (
                <li key={`${source.type}:${source.id}`}>
                  <SourceLink source={source} />
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </li>
  );
}

export default function ChatPage() {
  const { language } = useLanguage();
  const t = texts[language];
  // A new conversation makes the answers of older requests stale (#95 review).
  const generation = useRef(0);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [status, setStatus] = useState<Status>({ kind: "idle" });
  const sending = status.kind === "sending";

  async function send(question: string, again = false) {
    const current = generation.current;
    const stale = () => current !== generation.current;
    if (!again) setEntries((list) => [...list, { role: "user", text: question }]);
    setStatus({ kind: "sending" });
    try {
      // The conversation exists before the question, so a failed first question keeps it.
      let id = conversationId;
      if (id === null) {
        id = (await startConversation()).conversation_id;
        if (stale()) return;
        setConversationId(id);
      }
      const result = await sendMessage({ conversationId: id, text: question, key: crypto.randomUUID() });
      if (stale()) return;
      if (result.outcome !== "ok" || !result.message) {
        setStatus({ kind: "outcome", outcome: result.outcome as Exclude<ChatOutcome, "ok"> });
        return;
      }
      const { kind, text, sources } = result.message;
      setEntries((list) => [...list, { role: "assistant", text, kind, sources }]);
      setStatus({ kind: "idle" });
    } catch (err) {
      if (stale()) return;
      // The question stays on the page and in the conversation (FR-54).
      setStatus({ kind: "failed", error: errorKey(err), question });
    }
  }

  function submit() {
    const question = draft.trim();
    if (!question || sending) return;
    setDraft("");
    void send(question);
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    submit();
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    // Enter sends; Shift+Enter starts a new line.
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      submit();
    }
  }

  function newConversation() {
    generation.current += 1;
    setEntries([]);
    setConversationId(null);
    setDraft("");
    setStatus({ kind: "idle" });
  }

  return (
    <main className="mx-auto flex w-full max-w-3xl flex-col gap-4 px-4 py-8">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">{t.title}</h1>
        <button type="button" onClick={newConversation} className="rounded border px-3 py-1 text-sm">
          {t.newConversation}
        </button>
      </div>
      <p className="text-sm text-gray-600">{t.intro}</p>

      <ol className="flex flex-col gap-3" aria-live="polite">
        {entries.map((entry, n) => (
          <Message key={n} entry={entry} t={t} />
        ))}
      </ol>

      {sending && <p className="text-sm text-gray-600">{t.writing}</p>}
      {status.kind === "outcome" && <p className="rounded bg-yellow-50 p-2 text-sm">{t.outcomes[status.outcome]}</p>}
      {status.kind === "failed" && (
        <div className="flex flex-col gap-2 rounded bg-red-50 p-2 text-sm">
          <p>{t.errors[status.error]}</p>
          {status.error === "ai_unavailable" && (
            <button
              type="button"
              onClick={() => void send(status.question, true)}
              className="self-start rounded border px-3 py-1"
            >
              {t.tryAgain}
            </button>
          )}
        </div>
      )}

      <form onSubmit={onSubmit} className="flex flex-col gap-2">
        <label className="flex flex-col gap-1 text-sm">
          {t.question}
          <textarea
            className="rounded border px-2 py-1"
            rows={3}
            maxLength={1000}
            placeholder={t.placeholder}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={onKeyDown}
          />
        </label>
        <button
          type="submit"
          disabled={sending || !draft.trim()}
          className="self-end rounded bg-gray-900 px-4 py-1 text-white disabled:opacity-50"
        >
          {t.send}
        </button>
      </form>
    </main>
  );
}
