"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { APPLICATION_TONE } from "@/components/apply-panel";
import { useOpportunityTitles } from "@/components/use-opportunity-titles";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { StatusBadge } from "@/components/ui/status-badge";
import { LoadingState } from "@/components/ui/states";
import { useLanguage } from "@/i18n/language-provider";
import { commonTexts } from "@/i18n/resources/common";
import { dashboardTexts } from "@/i18n/resources/dashboard";
import { texts as applicationTexts } from "@/i18n/resources/applications";
import type { Application } from "@/lib/applications";
import type { ProfileOut } from "@/lib/profile";
import { formatDate } from "@/lib/format-date";

type Identity = { id: string; sessionGeneration: number };
type Resource<T> =
  | { status: "loading" }
  | { status: "ready"; value: T }
  | { status: "error" };

type Allowance = { remaining_runs: number; credit_balance: number };
const LINK = "inline-flex min-h-11 items-center font-medium text-[var(--primary)] underline underline-offset-4";
const PRIMARY = "inline-flex min-h-11 items-center rounded-lg bg-[var(--primary)] px-4 py-2 font-medium text-[var(--primary-foreground)]";

/** Scoped to the current signed-in student; never use cached data from another session. */
function useDashboardRead<T>(path: string, { id, sessionGeneration }: Identity) {
  const { request, isCurrentIdentity } = useAuth();
  const [resource, setResource] = useState<Resource<T>>({ status: "loading" });
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const current = () => !controller.signal.aborted &&
      isCurrentIdentity(id, sessionGeneration, "student");
    void request<T>(path, { signal: controller.signal }).then(
      (value) => { if (current()) setResource({ status: "ready", value }); },
      () => { if (current()) setResource({ status: "error" }); },
    );
    return () => controller.abort();
  }, [path, id, sessionGeneration, request, isCurrentIdentity, revision]);

  function retry() {
    setResource({ status: "loading" });
    setRevision((value) => value + 1);
  }
  return { resource, retry };
}

function ResourcePanel<T>({ resource, retry, children }: {
  resource: Resource<T>;
  retry: () => void;
  children: (value: T) => React.ReactNode;
}) {
  const { language } = useLanguage();
  const t = dashboardTexts[language];
  if (resource.status === "loading") return <LoadingState message={commonTexts[language].loading} />;
  if (resource.status === "error") return (
    <div className="space-y-2">
      <p role="status" className="text-sm text-[var(--muted)]">{t.unavailable}</p>
      <Button variant="secondary" onClick={retry}>{t.retry}</Button>
    </div>
  );
  return children(resource.value);
}

function ProfileProgress({ identity }: { identity: Identity }) {
  const { language } = useLanguage();
  const t = dashboardTexts[language];
  const data = useDashboardRead<ProfileOut>("/profiles/me", identity);
  return (
    <Card as="section" className="space-y-4">
      <h2 className="text-lg font-semibold">{t.profile}</h2>
      <ResourcePanel {...data}>{({ completeness }) => (
        <div className="space-y-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <span className="text-3xl font-bold tabular-nums">{completeness.percentage}%</span>
            <span className="text-sm text-[var(--muted)]">
              {completeness.completed_sections}/{completeness.total_sections}
            </span>
          </div>
          <progress className="h-3 w-full accent-[var(--primary)]"
            aria-label={t.profile} value={completeness.percentage} max={100} />
          <p className="text-sm text-[var(--muted)]">
            {completeness.percentage === 100 ? t.profileComplete : t.profileIncomplete}
          </p>
        </div>
      )}</ResourcePanel>
      <Link href="/profile" className={LINK}>{t.editProfile}</Link>
    </Card>
  );
}

function Credits({ identity }: { identity: Identity }) {
  const { language } = useLanguage();
  const t = dashboardTexts[language];
  const data = useDashboardRead<Allowance>("/credits/ai-allowance", identity);
  return (
    <Card as="section" className="space-y-4">
      <h2 className="text-lg font-semibold">{t.credits}</h2>
      <ResourcePanel {...data}>{(allowance) => (
        <dl className="grid grid-cols-2 gap-3">
          <div><dt className="text-sm text-[var(--muted)]">{t.runs}</dt>
            <dd className="text-3xl font-bold tabular-nums">{allowance.remaining_runs}</dd></div>
          <div><dt className="text-sm text-[var(--muted)]">{t.balance}</dt>
            <dd className="text-3xl font-bold tabular-nums">{allowance.credit_balance}</dd></div>
        </dl>
      )}</ResourcePanel>
      <Link href="/most-fitting" className={LINK}>{t.aiLink}</Link>
    </Card>
  );
}

function RecentList({ items }: { items: Application[] }) {
  const { language } = useLanguage();
  const t = dashboardTexts[language];
  const a = applicationTexts[language];
  const recent = [...items].sort((left, right) =>
    Date.parse(right.updated_at) - Date.parse(left.updated_at)).slice(0, 3);
  const titles = useOpportunityTitles(recent.map((item) => item.opportunity_id));
  if (!recent.length) return <p className="text-sm text-[var(--muted)]">{t.noApplications}</p>;
  return (
    <ul className="divide-y divide-[var(--border)]">
      {recent.map((item) => (
        <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
          <div className="min-w-0">
            <Link href={`/opportunities/${encodeURIComponent(item.opportunity_id)}`} className={LINK}>
              {titles[item.opportunity_id] ?? a.unknownOpportunity}
            </Link>
            <p className="text-xs text-[var(--muted)]">
              {t.updated}: <time dateTime={item.updated_at}>
                {formatDate(item.updated_at, language)}
              </time>
            </p>
          </div>
          <StatusBadge tone={APPLICATION_TONE[item.status]}>{a.status[item.status]}</StatusBadge>
        </li>
      ))}
    </ul>
  );
}

function RecentApplications({ identity }: { identity: Identity }) {
  const { language } = useLanguage();
  const t = dashboardTexts[language];
  const data = useDashboardRead<{ items: Application[] }>("/applications/mine", identity);
  return (
    <Card as="section" className="space-y-4">
      <h2 className="text-lg font-semibold">{t.applications}</h2>
      <ResourcePanel {...data}>{({ items }) => <RecentList items={items} />}</ResourcePanel>
      <Link href="/applications" className={LINK}>{t.allApplications}</Link>
    </Card>
  );
}

function Notifications({ identity }: { identity: Identity }) {
  const { language } = useLanguage();
  const t = dashboardTexts[language];
  const data = useDashboardRead<{ count: number }>("/notifications/unread-count", identity);
  return (
    <Card as="section" className="space-y-4">
      <h2 className="text-lg font-semibold">{t.inbox}</h2>
      <ResourcePanel {...data}>{({ count }) => (
        <dl><dt className="text-sm text-[var(--muted)]">{t.unread}</dt>
          <dd className="text-3xl font-bold tabular-nums">{count}</dd></dl>
      )}</ResourcePanel>
      {data.resource.status === "ready" && <Link href="/inbox" className={LINK}>{t.openInbox}</Link>}
    </Card>
  );
}

function VerifiedDashboard({ identity }: { identity: Identity }) {
  const { language } = useLanguage();
  const t = dashboardTexts[language];
  return (
    <>
      <Card className="flex flex-wrap items-center justify-between gap-4 p-5">
        <h2 className="text-lg font-semibold">{t.next}</h2>
        <div className="flex flex-wrap items-center gap-4">
          <Link href="/search" className={PRIMARY}>{t.browse}</Link>
          <Link href="/profile" className={LINK}>{t.cv}</Link>
        </div>
      </Card>
      <div className="grid min-w-0 gap-4 sm:grid-cols-2">
        <ProfileProgress identity={identity} />
        <Credits identity={identity} />
        <RecentApplications identity={identity} />
        <Notifications identity={identity} />
      </div>
    </>
  );
}

export function StudentDashboard() {
  const { language } = useLanguage();
  const t = dashboardTexts[language];
  const { user, ready, unavailable } = useAuth();
  return (
    <main id="main-content" tabIndex={-1}
      className="mx-auto flex w-full max-w-6xl flex-col gap-6 px-4 py-8 sm:px-6">
      <header>
        <h1 className="text-3xl font-bold tracking-tight">{t.title}</h1>
        <p className="mt-2 text-[var(--muted)]">{t.intro}</p>
      </header>
      {!ready ? <LoadingState message={commonTexts[language].loading} />
        : unavailable || user?.role !== "student" ? (
          <Card><p>{t.sessionUnavailable}</p><Link href="/login" className={LINK}>{commonTexts[language].login}</Link></Card>
        ) : user.suspended ? (
          <Card><p>{t.suspended}</p><Link href="/account" className={LINK}>{commonTexts[language].account}</Link></Card>
        ) : !user.verified ? (
          <Card className="space-y-3">
            <h2 className="text-lg font-semibold">{t.verifyTitle}</h2>
            <p>{t.verifyText}</p>
            <Link href="/account" className={PRIMARY}>{t.verifyAction}</Link>
          </Card>
        ) : (
          <VerifiedDashboard key={`${user.id}:${user.sessionGeneration}`} identity={user} />
        )}
    </main>
  );
}
