"use client";

// The applicants of one opportunity, for its owner (WBS-6.1, FR-31, FR-33; UI-06). The owner
// moves an application to under review, accepted or rejected; accepting and rejecting are
// final, so they ask first. The owner can also send an interest request to an applicant.
import { useEffect, useRef, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { APPLICATION_TONE } from "@/components/apply-panel";
import { ApplicationHistory } from "@/components/application-history";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states";
import { StatusBadge } from "@/components/ui/status-badge";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/applications";
import { ApiRequestError } from "@/lib/api";
import {
  OWNER_MOVES,
  applicants,
  changeApplicationStatus,
  sendInterestRequest,
  shortId,
  type Application,
  type OwnerStatus,
} from "@/lib/applications";

type Asking = { application: Application; status: "accepted" | "rejected" } | null;

export function ApplicantList({
  opportunityId,
  onLoaded,
  onAccepted,
}: {
  opportunityId: string;
  // The page names the applicants the same way. Give a stable function (a state setter).
  onLoaded?: (items: Application[]) => void;
  /** After an acceptance: the student is now a member, so a member list can read again. */
  onAccepted?: () => void;
}) {
  const { request } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];
  const [items, setItems] = useState<Application[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [asking, setAsking] = useState<Asking>(null);
  const [notes, setNotes] = useState<Record<string, { ok: boolean; text: string }>>({});

  useEffect(() => {
    let live = true;
    applicants(request, opportunityId)
      .then((result) => {
        if (!live) return;
        setItems(result.items);
        onLoaded?.(result.items);
      })
      .catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [request, opportunityId, onLoaded]);

  // The buttons of a card are disabled while its request works, so the pressed button loses
  // the focus. When the answer is there, the focus moves to the text of the result.
  const noteRefs = useRef<Record<string, HTMLParagraphElement | null>>({});
  const pendingFocus = useRef<string | null>(null);

  useEffect(() => {
    if (pendingFocus.current === null || busy !== null) return;
    noteRefs.current[pendingFocus.current]?.focus();
    pendingFocus.current = null;
  });

  function note(id: string, ok: boolean, text: string) {
    pendingFocus.current = id;
    setNotes((n) => ({ ...n, [id]: { ok, text } }));
  }

  async function move(application: Application, status: OwnerStatus) {
    setAsking(null);
    setBusy(application.id);
    try {
      const updated = await changeApplicationStatus(request, application.id, status);
      // The answer of a status change has no name (only the applicant list has it): keep it.
      setItems((list) => list?.map((a) => (
        a.id === updated.id ? { ...updated, student_name: updated.student_name ?? a.student_name } : a
      )) ?? null);
      note(application.id, true, t.statusChanged);
      if (updated.status === "accepted") onAccepted?.();
    } catch (err) {
      const code = err instanceof ApiRequestError ? err.code : "";
      note(application.id, false, t.changeError[code] ?? t.changeError.general);
    } finally {
      setBusy(null);
    }
  }

  async function invite(application: Application) {
    setBusy(application.id);
    try {
      await sendInterestRequest(request, opportunityId, { student_id: application.student_id });
      note(application.id, true, t.invited);
    } catch (err) {
      const code = err instanceof ApiRequestError ? err.code : "";
      note(application.id, false, t.interestError[code] ?? t.interestError.general);
    } finally {
      setBusy(null);
    }
  }

  if (failed) return <ErrorState message={t.loadError} />;
  if (items === null) return <LoadingState message={t.loading} />;
  if (items.length === 0) return <EmptyState message={t.noApplicants} />;

  return (
    <div className="flex flex-col gap-3">
      <ul className="flex flex-col gap-3">
        {items.map((a, index) => (
          <Card as="li" key={a.id}>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <h3 className="min-w-0 font-medium">
                {a.student_name || t.applicant(index + 1, shortId(a.student_id))}
              </h3>
              <StatusBadge tone={APPLICATION_TONE[a.status]}>{t.status[a.status]}</StatusBadge>
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              {(OWNER_MOVES[a.status] ?? []).map((status) => (
                <Button
                  key={status}
                  variant={status === "rejected" ? "danger" : status === "accepted" ? "primary" : "secondary"}
                  busy={busy === a.id}
                  disabled={busy !== null}
                  onClick={() =>
                    status === "under_review"
                      ? void move(a, status)
                      : setAsking({ application: a, status })
                  }
                >
                  {t.setStatus[status]}
                </Button>
              ))}
              <Button variant="secondary" disabled={busy !== null} onClick={() => void invite(a)}>
                {t.sendInterest}
              </Button>
            </div>
            {notes[a.id] && (
              <p ref={(element) => { noteRefs.current[a.id] = element; }} tabIndex={-1}
                role={notes[a.id].ok ? "status" : "alert"}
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
        title={asking ? t.decisionTitle[asking.status] : ""}
        message={t.decisionMessage}
        confirmLabel={asking ? t.setStatus[asking.status] : undefined}
        danger={asking?.status === "rejected"}
        onConfirm={() => asking && void move(asking.application, asking.status)}
        onCancel={() => setAsking(null)}
      />
    </div>
  );
}
