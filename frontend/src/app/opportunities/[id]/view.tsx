"use client";

// A published opportunity as anyone reads it (WBS-5.1, FR-25, FR-26; UI-05). A signed-in owner
// also sees their own draft. A student applies here (WBS-6.1); its Questions & Discussions
// board (WBS-9.1, FR-27) is linked once it is published.
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ApplyPanel } from "@/components/apply-panel";
import { CvAdaptorPanel } from "@/components/cv-adaptor-panel";
import { MemberList } from "@/components/member-list";
import { InstitutionAbout } from "@/components/institution-about";
import { OpportunityDetails } from "@/components/opportunity-details";
import { useAuth } from "@/components/auth-provider";
import { RequirementList, STATUS_TONE } from "@/components/opportunity-requirements";
import { PerUser } from "@/components/per-user";
import { useInstitutions } from "@/components/use-institutions";
import { Card } from "@/components/ui/card";
import { InstitutionTile } from "@/components/ui/institution-tile";
import { formatDateTime } from "@/lib/format-date";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states";
import { StatusBadge } from "@/components/ui/status-badge";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/opportunities";
import { ApiRequestError } from "@/lib/api";
import { getOpportunity, type Opportunity } from "@/lib/opportunities";

function Details({ id }: { id: string }) {
  const { user, ready, request } = useAuth();
  const institutions = useInstitutions();
  const { language } = useLanguage();
  const t = texts[language];
  const [opportunity, setOpportunity] = useState<Opportunity | null>(null);
  const [error, setError] = useState<"missing" | "failed" | null>(null);

  useEffect(() => {
    if (!ready) return;
    let live = true;
    getOpportunity(id, user ? request : undefined)
      .then((o) => { if (live) setOpportunity(o); })
      .catch((err) => {
        if (live) setError(err instanceof ApiRequestError && err.status === 404 ? "missing" : "failed");
      });
    return () => { live = false; };
  }, [id, ready, user, request]);

  if (error === "missing") return <EmptyState message={t.notFound} />;
  if (error === "failed") return <ErrorState message={t.loadError} />;
  if (opportunity === null) return <LoadingState message={t.loading} />;

  const institution = institutions?.find((i) => i.id === opportunity.institution_id);
  const own = user?.id === opportunity.owner_id;

  return (
    // The opportunity on the left, applying on the right; on a phone they stack.
    <article className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <div className="flex min-w-0 flex-col gap-4">
        <Card className="sm:p-6">
          {institution && (
            <div className="mb-4 flex items-center gap-3">
              <InstitutionTile name={institution.name} size="lg" />
              <span className="min-w-0 font-semibold">{institution.name}</span>
            </div>
          )}
          <div className="flex flex-wrap items-start justify-between gap-2">
            <h1 className="min-w-0 text-2xl leading-snug font-semibold">{opportunity.title}</h1>
            <StatusBadge tone={STATUS_TONE[opportunity.status]}>{t.status[opportunity.status]}</StatusBadge>
          </div>
          <p className="mt-1 text-sm text-[var(--muted)]">
            {`${t.deadlineLabel}: ${formatDateTime(opportunity.deadline, language)}`}
          </p>
          {(opportunity.status !== "draft" || own) && (
            <div className="mt-3 flex flex-wrap gap-x-5">
              {opportunity.status !== "draft" && (
                <Link href={`/boards?opportunity=${opportunity.id}`} className="text-action text-sm">
                  {t.boardLink}
                </Link>
              )}
              {own && (
                <Link href={`/owner/opportunities/${opportunity.id}`} className="text-action text-sm">
                  {t.manage}
                </Link>
              )}
            </div>
          )}
        </Card>
        <Card>
          <p className="leading-relaxed whitespace-pre-line">{opportunity.description}</p>
        </Card>
        <OpportunityDetails opportunity={opportunity} t={t} />
        <Card as="section" aria-labelledby="requirements-heading">
          <h2 id="requirements-heading" className="mb-3 text-lg font-semibold">{t.requirementsTitle}</h2>
          <RequirementList requirements={opportunity.requirements} />
        </Card>
        {opportunity.status !== "draft" && <MemberList opportunityId={opportunity.id} />}
        {institution && <InstitutionAbout institution={institution} t={t} />}
        <CvAdaptorPanel opportunity={opportunity} />
      </div>
      <div className="min-w-0 lg:sticky lg:top-6">
        <ApplyPanel opportunity={opportunity} />
      </div>
    </article>
  );
}

export function OpportunityPage() {
  const { id } = useParams<{ id: string }>();
  return (
    <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6">
      <PerUser>
        {/* A new id in the URL starts fresh: no content of the previous opportunity. */}
        <Details key={id} id={id} />
      </PerUser>
    </main>
  );
}
