"use client";

// Shows an owner page only to a signed-in, verified, active opportunity owner (FR-08, FR-25).
// The server checks the same rules; this only gives the right message instead of an error.
import Link from "next/link";
import type { ReactNode } from "react";
import { useAuth } from "@/components/auth-provider";
import { PerUser } from "@/components/per-user";
import { EmptyState, LoadingState } from "@/components/ui/states";
import { useLanguage } from "@/i18n/language-provider";
import { commonTexts } from "@/i18n/resources/common";
import { texts } from "@/i18n/resources/opportunities";

export function OwnerGate({ children }: { children: ReactNode }) {
  const { user, ready } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];

  if (!ready) return <LoadingState message={t.loading} />;
  if (!user) {
    return (
      <EmptyState message={t.loginRequired}>
        <Link href="/login" className="font-medium text-[var(--primary)] underline">
          {commonTexts[language].login}
        </Link>
      </EmptyState>
    );
  }
  if (user.suspended) return <EmptyState message={t.suspended} />;
  if (user.role !== "owner") return <EmptyState message={t.ownersOnly} />;
  if (!user.verified) return <EmptyState message={t.notVerified} />;
  return <PerUser>{children}</PerUser>;
}
