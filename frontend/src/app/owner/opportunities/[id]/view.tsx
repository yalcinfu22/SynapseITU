"use client";

// Manage one opportunity: status changes and editing (WBS-5.1, UC-05, FR-26, FR-73; UI-06).
// Only the changes the current status allows are offered; the server checks them again.
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ApplicantList } from "@/components/applicant-list";
import { MemberList } from "@/components/member-list";
import { useAuth } from "@/components/auth-provider";
import { CandidateRanking } from "@/components/candidate-ranking";
import { OpportunityForm } from "@/components/opportunity-form";
import { RequirementList, STATUS_TONE, requirementText } from "@/components/opportunity-requirements";
import { OwnerGate } from "@/components/owner-gate";
import { useInstitutions } from "@/components/use-institutions";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states";
import { StatusBadge } from "@/components/ui/status-badge";
import { useLanguage } from "@/i18n/language-provider";
import { texts as applicationTexts } from "@/i18n/resources/applications";
import { texts } from "@/i18n/resources/opportunities";
import { ApiRequestError } from "@/lib/api";
import { shortId, type Application } from "@/lib/applications";
import {
  ACTIONS,
  changeStatus,
  getOpportunity,
  updateOpportunity,
  type Action,
  type Opportunity,
  type OpportunityInput,
} from "@/lib/opportunities";
import { formatDateTime } from "@/lib/format-date";

const CONFIRM: Partial<Record<Action, "close" | "archive">> = { close: "close", archive: "archive" };

function Manage({ id }: { id: string }) {
  const { request } = useAuth();
  const institutions = useInstitutions();
  const { language } = useLanguage();
  const t = texts[language];

  const [opportunity, setOpportunity] = useState<Opportunity | null>(null);
  const [loadError, setLoadError] = useState<"missing" | "failed" | null>(null);
  const [busy, setBusy] = useState<Action | null>(null);
  const [memberVersion, setMemberVersion] = useState(0);
  const [asking, setAsking] = useState<Action | null>(null);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [formKey, setFormKey] = useState(0);
  const [applicantItems, setApplicantItems] = useState<Application[]>([]);

  useEffect(() => {
    let live = true;
    getOpportunity(id, request)
      .then((o) => { if (live) setOpportunity(o); })
      .catch((err) => {
        if (!live) return;
        setLoadError(err instanceof ApiRequestError && err.status === 404 ? "missing" : "failed");
      });
    return () => { live = false; };
  }, [id, request]);

  async function run(action: Action) {
    setAsking(null);
    setBusy(action);
    setMessage(null);
    try {
      const updated = await changeStatus(request, id, action);
      setOpportunity(updated);
      setFormKey((k) => k + 1);
      setMessage({ ok: true, text: t.actionDone[action] });
    } catch (err) {
      const code = err instanceof ApiRequestError ? err.code : "";
      setMessage({ ok: false, text: t.actionErrors[code] ?? t.actionErrors.general });
    } finally {
      setBusy(null);
    }
  }

  async function save(data: OpportunityInput) {
    const updated = await updateOpportunity(request, id, data);
    setOpportunity(updated);
    setMessage({ ok: true, text: t.saved });
  }

  if (loadError === "missing") return <EmptyState message={t.notFound} />;
  if (loadError === "failed") return <ErrorState message={t.loadError} />;
  if (opportunity === null || institutions === null) return <LoadingState message={t.loading} />;

  const institution = institutions.find((i) => i.id === opportunity.institution_id);
  // The ranking names each applicant as the list below does (WBS-8.4, UC-11).
  const applicantNames = Object.fromEntries(
    applicantItems.map((a, index) => [
      a.id,
      a.student_name || applicationTexts[language].applicant(index + 1, shortId(a.student_id)),
    ]),
  );
  const rankingRequirements = opportunity.requirements.map((r) => ({
    id: r.id,
    label: requirementText(r, t, language),
  }));
  const dialog = asking ? CONFIRM[asking] : undefined;

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <h2 className="min-w-0 text-xl font-semibold">{opportunity.title}</h2>
          <StatusBadge tone={STATUS_TONE[opportunity.status]}>{t.status[opportunity.status]}</StatusBadge>
        </div>
        <p className="mt-1 text-sm text-[var(--muted)]">
          {[institution?.name, `${t.deadlineLabel}: ${formatDateTime(opportunity.deadline, language)}`]
            .filter(Boolean)
            .join(" · ")}
        </p>
        <div className="mt-4">
          <RequirementList requirements={opportunity.requirements} />
        </div>

        {ACTIONS[opportunity.status].length > 0 && (
          <div className="mt-4 flex flex-wrap gap-3">
            {ACTIONS[opportunity.status].map((action) => (
              <Button
                key={action}
                variant={action === "archive" ? "danger" : action === "close" ? "secondary" : "primary"}
                busy={busy === action}
                disabled={busy !== null}
                onClick={() => (CONFIRM[action] ? setAsking(action) : void run(action))}
              >
                {t.actions[action]}
              </Button>
            ))}
          </div>
        )}

        {message && (
          <p role={message.ok ? "status" : "alert"}
            className={`mt-3 text-sm ${message.ok ? "text-[var(--success-foreground)]" : "text-[var(--error-foreground)]"}`}>
            {message.text}
          </p>
        )}

        {opportunity.status !== "draft" && (
          <Link href={`/opportunities/${opportunity.id}`}
            className="mt-4 inline-block text-sm font-medium text-[var(--primary)] underline">
            {t.view}
          </Link>
        )}
      </Card>

      {opportunity.status !== "draft" && <MemberList opportunityId={opportunity.id} version={memberVersion} />}

      {opportunity.status !== "draft" && (
        <section aria-labelledby="applicants-heading">
          <h2 id="applicants-heading" className="mb-3 text-lg font-semibold">
            {applicationTexts[language].applicantsTitle}
          </h2>
          <ApplicantList
            opportunityId={opportunity.id}
            onLoaded={setApplicantItems}
            onAccepted={() => setMemberVersion((v) => v + 1)}
          />
        </section>
      )}

      {opportunity.status !== "draft" && (
        <CandidateRanking
          opportunityId={opportunity.id}
          requirements={rankingRequirements}
          applicantNames={applicantNames}
        />
      )}

      <section aria-labelledby="edit-heading">
        <h2 id="edit-heading" className="mb-3 text-lg font-semibold">{t.editTitle}</h2>
        {opportunity.status === "archived" ? (
          <EmptyState message={t.archivedNote} />
        ) : (
          <Card>
            <OpportunityForm key={formKey} institutions={institutions} initial={opportunity}
              onSubmit={(data) => save(data)} />
          </Card>
        )}
      </section>

      <ConfirmDialog
        open={dialog !== undefined}
        title={dialog === "archive" ? t.archiveTitle : t.closeTitle}
        message={dialog === "archive" ? t.archiveMessage : t.closeMessage}
        confirmLabel={asking ? t.actions[asking] : undefined}
        danger={dialog === "archive"}
        onConfirm={() => asking && void run(asking)}
        onCancel={() => setAsking(null)}
      />
    </div>
  );
}

export function ManageOpportunityPage() {
  const { id } = useParams<{ id: string }>();
  const { language } = useLanguage();
  const t = texts[language];
  return (
    <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-3xl px-4 py-8 sm:px-6">
      <Link href="/owner/opportunities" className="text-sm font-medium text-[var(--primary)] underline">
        {t.back}
      </Link>
      <h1 className="mb-6 mt-3 text-2xl font-semibold sm:text-3xl">{t.manageTitle}</h1>
      <OwnerGate>
        {/* A new id in the URL starts fresh: no action can reach the previous opportunity. */}
        <Manage key={id} id={id} />
      </OwnerGate>
    </main>
  );
}
