"use client";

// The history of an application, oldest first (FR-31.3, FR-32).
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/applications";
import type { HistoryEntry } from "@/lib/applications";
import { formatDateTime } from "@/lib/format-date";

export function ApplicationHistory({ history }: { history: HistoryEntry[] }) {
  const { language } = useLanguage();
  const t = texts[language];
  return (
    <details className="mt-3 text-sm">
      <summary className="cursor-pointer font-medium">{t.history}</summary>
      <ol className="mt-2 flex flex-col gap-1 border-l border-[var(--border)] pl-3">
        {history.map((e, i) => (
          <li key={`${e.occurred_at}-${i}`}>
            <span className="text-[var(--muted)]">{formatDateTime(e.occurred_at, language)}</span>
            {" · "}
            {e.previous_status === null ? t.submittedEvent : `${t.status[e.previous_status]} → ${t.status[e.new_status]}`}
          </li>
        ))}
      </ol>
    </details>
  );
}
