"use client";

// The owner's opportunities, drafts included, newest first (WBS-5.1, FR-25, FR-26; UI-06).
import Link from "next/link";
import { useEffect, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { InstitutionEditor } from "@/components/institution-editor";
import { OwnerGate } from "@/components/owner-gate";
import { Card } from "@/components/ui/card";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states";
import { STATUS_TONE } from "@/components/opportunity-requirements";
import { StatusBadge } from "@/components/ui/status-badge";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/opportunities";
import { listMine, type Opportunity } from "@/lib/opportunities";
import { formatDateTime } from "@/lib/format-date";

const LINK = "font-medium text-[var(--primary)] underline";

function MyOpportunities() {
  const { request } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];
  const [items, setItems] = useState<Opportunity[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    listMine(request)
      .then((result) => { if (live) { setItems(result.items); setFailed(false); } })
      .catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [request, attempt]);

  if (failed) {
    return (
      <ErrorState message={t.loadError}>
        <button type="button" className="self-start underline" onClick={() => setAttempt((a) => a + 1)}>
          {t.retry}
        </button>
      </ErrorState>
    );
  }
  if (items === null) return <LoadingState message={t.loading} />;
  if (items.length === 0) {
    return (
      <EmptyState message={t.empty}>
        <Link href="/owner/opportunities/new" className={LINK}>{t.newOpportunity}</Link>
      </EmptyState>
    );
  }
  return (
    <ul className="flex flex-col gap-3">
      {items.map((o) => (
        <Card as="li" key={o.id}>
          <div className="flex flex-wrap items-start justify-between gap-2">
            <h2 className="min-w-0 font-semibold">{o.title}</h2>
            <StatusBadge tone={STATUS_TONE[o.status]}>{t.status[o.status]}</StatusBadge>
          </div>
          <p className="mt-1 text-sm text-[var(--muted)]">
            {t.deadlineLabel}: {formatDateTime(o.deadline, language)}
          </p>
          <Link href={`/owner/opportunities/${o.id}`} className={`mt-3 inline-block text-sm ${LINK}`}>
            {t.manage}
          </Link>
        </Card>
      ))}
    </ul>
  );
}

export default function MyOpportunitiesPage() {
  const { language } = useLanguage();
  const t = texts[language];
  return (
    <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-4xl px-4 py-8 sm:px-6">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold sm:text-3xl">{t.myTitle}</h1>
        <Link
          href="/owner/opportunities/new"
          className="inline-flex min-h-11 items-center rounded-lg bg-[var(--primary)] px-4 py-2 text-sm font-medium text-[var(--primary-foreground)] hover:bg-[var(--primary-hover)]"
        >
          {t.newOpportunity}
        </Link>
      </div>
      <OwnerGate>
        <InstitutionEditor t={t} />
        <MyOpportunities />
      </OwnerGate>
    </main>
  );
}
