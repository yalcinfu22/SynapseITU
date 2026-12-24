"use client";

// Interest requests, sent and received (WBS-6.1, UC-10, FR-33; UI-09). While a request is
// pending, its receiver accepts or declines it and its sender can withdraw it.
import Link from "next/link";
import { useEffect, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { PerUser } from "@/components/per-user";
import { useOpportunityTitles } from "@/components/use-opportunity-titles";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states";
import { StatusBadge, type StatusTone } from "@/components/ui/status-badge";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/applications";
import { commonTexts } from "@/i18n/resources/common";
import { ApiRequestError } from "@/lib/api";
import {
  decideInterestRequest,
  interestSide,
  myInterestRequests,
  type Decision,
  type InterestRequest,
  type InterestStatus,
} from "@/lib/applications";
import { formatDateTime } from "@/lib/format-date";

const TONE: Record<InterestStatus, StatusTone> = {
  pending: "warning",
  accepted: "success",
  declined: "error",
  withdrawn: "neutral",
};
const LINK = "font-medium text-[var(--primary)] underline";

function Requests({ userId }: { userId: string }) {
  const { request } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];
  const [items, setItems] = useState<InterestRequest[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [notes, setNotes] = useState<Record<string, { ok: boolean; text: string }>>({});
  const titles = useOpportunityTitles(items?.map((r) => r.opportunity_id) ?? []);

  useEffect(() => {
    let live = true;
    myInterestRequests(request)
      .then((result) => { if (live) setItems(result.items); })
      .catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [request]);

  async function decide(r: InterestRequest, decision: Decision) {
    setBusy(r.id);
    try {
      const updated = await decideInterestRequest(request, r.id, decision);
      setItems((list) => list?.map((x) => (x.id === updated.id ? updated : x)) ?? null);
      setNotes((n) => ({ ...n, [r.id]: { ok: true, text: t.decided } }));
    } catch (err) {
      const code = err instanceof ApiRequestError ? err.code : "";
      setNotes((n) => ({ ...n, [r.id]: { ok: false, text: t.decideError[code] ?? t.decideError.general } }));
    } finally {
      setBusy(null);
    }
  }

  if (failed) return <ErrorState message={t.interestLoadError} />;
  if (items === null) return <LoadingState message={t.loading} />;
  if (items.length === 0) return <EmptyState message={t.interestEmpty} />;

  return (
    <ul className="flex flex-col gap-3">
      {items.map((r) => {
        const side = interestSide(r, userId);
        const pending = r.status === "pending";
        return (
          <Card as="li" key={r.id}>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <h2 className="font-semibold">{titles[r.opportunity_id] ?? t.unknownOpportunity}</h2>
                {r.other_party?.name && <p className="text-sm font-medium">{t.withPerson(r.other_party.name)}</p>}
                <p className="text-sm text-[var(--muted)]">
                  {side === "sender" ? t.sentByYou : t.receivedByYou}
                  {" · "}
                  {formatDateTime(r.created_at, language)}
                </p>
              </div>
              <StatusBadge tone={TONE[r.status]}>{t.interestStatus[r.status]}</StatusBadge>
            </div>
            {r.message && <p className="mt-2 whitespace-pre-line text-sm">{r.message}</p>}
            {r.status === "accepted" && r.other_party?.email ? (
              <div className="mt-3 rounded-md border border-[var(--border)] p-3 text-sm">
                <p className="text-[var(--muted)]">{t.contactShared}</p>
                <p className="mt-1">
                  <span className="font-medium">{t.contactLabel}: </span>
                  <a href={`mailto:${r.other_party.email}`} className={LINK}>{r.other_party.email}</a>
                </p>
              </div>
            ) : pending ? (
              <p className="mt-2 text-sm text-[var(--muted)]">{t.contactAfterAccept}</p>
            ) : null}
            <div className="mt-3 flex flex-wrap items-center gap-2">
              {pending && side === "receiver" && (
                <>
                  <Button busy={busy === r.id} disabled={busy !== null} onClick={() => void decide(r, "accepted")}>
                    {t.accept}
                  </Button>
                  <Button variant="danger" disabled={busy !== null} onClick={() => void decide(r, "declined")}>
                    {t.decline}
                  </Button>
                </>
              )}
              {pending && side === "sender" && (
                <Button variant="secondary" busy={busy === r.id} disabled={busy !== null}
                  onClick={() => void decide(r, "withdrawn")}>
                  {t.withdrawRequest}
                </Button>
              )}
              <Link href={`/opportunities/${r.opportunity_id}`} className={`text-sm ${LINK}`}>
                {t.opportunityLink}
              </Link>
            </div>
            {notes[r.id] && (
              <p role={notes[r.id].ok ? "status" : "alert"}
                className={`mt-2 text-sm ${notes[r.id].ok ? "text-[var(--success-foreground)]" : "text-[var(--error-foreground)]"}`}>
                {notes[r.id].text}
              </p>
            )}
          </Card>
        );
      })}
    </ul>
  );
}

function Gate() {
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
  if (user.role !== "student" && user.role !== "owner") return <EmptyState message={t.notForRole} />;
  return <PerUser><Requests userId={user.id} /></PerUser>;
}

export default function InterestRequestsPage() {
  const { language } = useLanguage();
  const t = texts[language];
  return (
    <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-4xl px-4 py-8 sm:px-6">
      <h1 className="mb-6 text-2xl font-semibold sm:text-3xl">{t.interestTitle}</h1>
      <Gate />
    </main>
  );
}
