"use client";

// The student's applications with their status and history (WBS-6.1, UC-09, FR-31, FR-32;
// UI-09). Before a decision the student can withdraw.
import Link from "next/link";
import { useEffect, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { APPLICATION_TONE } from "@/components/apply-panel";
import { ApplicationHistory } from "@/components/application-history";
import { PerUser } from "@/components/per-user";
import { useOpportunityTitles } from "@/components/use-opportunity-titles";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states";
import { StatusBadge } from "@/components/ui/status-badge";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/applications";
import { commonTexts } from "@/i18n/resources/common";
import { ApiRequestError } from "@/lib/api";
import {
  CAN_WITHDRAW,
  changeApplicationStatus,
  myApplications,
  type Application,
} from "@/lib/applications";

const LINK = "font-medium text-[var(--primary)] underline";

function Applications() {
  const { request } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];
  const [items, setItems] = useState<Application[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [asking, setAsking] = useState<Application | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [notes, setNotes] = useState<Record<string, { ok: boolean; text: string }>>({});
  const titles = useOpportunityTitles(items?.map((a) => a.opportunity_id) ?? []);

  useEffect(() => {
    let live = true;
    myApplications(request)
      .then((result) => { if (live) { setItems(result.items); setFailed(false); } })
      .catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [request, attempt]);

  async function withdraw(application: Application) {
    setAsking(null);
    setBusy(application.id);
    try {
      const updated = await changeApplicationStatus(request, application.id, "withdrawn");
      setItems((list) => list?.map((a) => (a.id === updated.id ? updated : a)) ?? null);
      setNotes((n) => ({ ...n, [application.id]: { ok: true, text: t.withdrawn } }));
    } catch (err) {
      const code = err instanceof ApiRequestError ? err.code : "";
      setNotes((n) => ({
        ...n,
        [application.id]: { ok: false, text: t.changeError[code] ?? t.changeError.general },
      }));
    } finally {
      setBusy(null);
    }
  }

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
        <Link href="/search" className={LINK}>{commonTexts[language].search}</Link>
      </EmptyState>
    );
  }

  return (
    <>
      <ul className="flex flex-col gap-3">
        {items.map((a) => (
          <Card as="li" key={a.id}>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <h2 className="min-w-0 font-semibold">{titles[a.opportunity_id] ?? t.unknownOpportunity}</h2>
              <StatusBadge tone={APPLICATION_TONE[a.status]}>{t.status[a.status]}</StatusBadge>
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-3">
              <Link href={`/opportunities/${a.opportunity_id}`} className={`text-sm ${LINK}`}>
                {t.opportunityLink}
              </Link>
              {CAN_WITHDRAW.includes(a.status) && (
                <Button variant="secondary" busy={busy === a.id} disabled={busy !== null}
                  onClick={() => setAsking(a)}>
                  {t.withdraw}
                </Button>
              )}
            </div>
            {notes[a.id] && (
              <p role={notes[a.id].ok ? "status" : "alert"}
                className={`mt-2 text-sm ${notes[a.id].ok ? "text-[var(--success-foreground)]" : "text-[var(--error-foreground)]"}`}>
                {notes[a.id].text}
              </p>
            )}
            <ApplicationHistory history={a.history} />
          </Card>
        ))}
      </ul>
      <ConfirmDialog
        open={asking !== null}
        title={t.withdrawTitle}
        message={t.withdrawMessage}
        confirmLabel={t.withdraw}
        danger
        onConfirm={() => asking && void withdraw(asking)}
        onCancel={() => setAsking(null)}
      />
    </>
  );
}

function StudentGate() {
  const { user, ready } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];
  if (!ready) return <LoadingState message={t.loading} />;
  if (!user) {
    return (
      <EmptyState message={t.loginRequired}>
        <Link href="/login" className={LINK}>{commonTexts[language].login}</Link>
      </EmptyState>
    );
  }
  if (user.role !== "student") return <EmptyState message={t.studentsOnly} />;
  return <PerUser><Applications /></PerUser>;
}

export default function ApplicationsPage() {
  const { language } = useLanguage();
  const t = texts[language];
  return (
    <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-4xl px-4 py-8 sm:px-6">
      <h1 className="mb-6 text-2xl font-semibold sm:text-3xl">{t.myTitle}</h1>
      <StudentGate />
    </main>
  );
}
