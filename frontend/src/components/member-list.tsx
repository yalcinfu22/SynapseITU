"use client";

// The accepted students of an opportunity (WBS-6.1, FR-50). Everyone sees how many there
// are; the owner and the members themselves also see their names (no contact data).
import { useEffect, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { Card } from "@/components/ui/card";
import { LoadingState } from "@/components/ui/states";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/applications";
import { formatDate } from "@/lib/format-date";
import { opportunityMembers, type Members } from "@/lib/applications";

export function MemberList({
  opportunityId,
  version = 0,
}: {
  opportunityId: string;
  /** A new number reads the members again (after an acceptance on the same page). */
  version?: number;
}) {
  const { user, ready, request } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];
  const [members, setMembers] = useState<Members | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!ready) return;
    let live = true;
    opportunityMembers(opportunityId, user ? request : undefined)
      // A later read that works shows the members again after one that failed.
      .then((result) => { if (live) { setMembers(result); setFailed(false); } })
      .catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [opportunityId, ready, user, request, version]);

  // The members are extra information: when they cannot be loaded, the page goes on without.
  if (failed) return null;
  return (
    <Card as="section" aria-labelledby="members-heading">
      <h2 id="members-heading" className="mb-3 text-lg font-semibold">{t.membersTitle}</h2>
      {members === null ? (
        <LoadingState message={t.loading} />
      ) : members.count === 0 ? (
        <p className="text-sm text-[var(--muted)]">{t.noMembers}</p>
      ) : (
        <>
          <p>{t.membersCount(members.count)}</p>
          {members.members === null ? (
            <p className="mt-1 text-sm text-[var(--muted)]">{t.membersHidden}</p>
          ) : (
            <ul className="mt-3 flex flex-col gap-1">
              {members.members.map((m, index) => (
                <li key={`${index}:${m.name}`} className="flex flex-wrap justify-between gap-x-3">
                  <span className="font-medium">{m.name}</span>
                  <span className="text-sm text-[var(--muted)]">{t.memberSince(formatDate(m.since, language))}</span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </Card>
  );
}
