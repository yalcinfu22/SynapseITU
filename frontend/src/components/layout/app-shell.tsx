"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, type ReactNode } from "react";
import { useAuth } from "@/components/auth-provider";
import type { UserRole } from "@/lib/current-user";
import { useLanguage } from "@/i18n/language-provider";
import { commonTexts } from "@/i18n/resources/common";
import { FrostCanvas } from "./frost-canvas";
import { StarChart } from "./star-chart";
import { LanguageSwitcher } from "./language-switcher";
import { RoleNavigation } from "./role-navigation";

interface AppShellProps {
  children: ReactNode;
  role: UserRole | null;
  pathname: string;
  verified?: boolean;
  showInbox?: boolean;
}

export function AppShell({
  children,
  role,
  pathname,
  verified,
  showInbox,
}: AppShellProps) {
  const { language } = useLanguage();
  const t = commonTexts[language];

  return (
    // On a phone the navigation is a bar at the bottom; the padding keeps content above it.
    <div className="flex min-h-screen min-w-0 flex-col pb-16 md:pb-0">
      <a
        href="#main-content"
        className="sr-only z-50 rounded-full bg-[var(--primary)] px-5 py-3 text-[var(--primary-foreground)] focus:not-sr-only focus:absolute focus:top-2 focus:left-2"
      >
        {t.skipToContent}
      </a>

      <header className="relative isolate z-30 bg-navy text-white">
        <FrostCanvas />

        <div className="mx-auto flex min-h-14 w-full max-w-6xl items-center gap-3 px-4 sm:px-6 md:min-h-16">
          <Link
            href="/"
            className="flex shrink-0 items-center gap-2.5 text-lg font-semibold tracking-tight text-white"
          >
            <span
              aria-hidden="true"
              className="flex size-9 items-center justify-center rounded-md bg-gold text-lg font-bold text-navy"
            >
              S
            </span>
            {t.brand}
          </Link>

          {/* The star chart fills the empty space between the name and the menu. */}
          <div aria-hidden="true" className="relative min-w-0 flex-1 self-stretch">
            <StarChart />
          </div>

          <div className="flex items-center gap-2 md:gap-4">
            <RoleNavigation
              role={role}
              pathname={pathname}
              verified={verified}
              showInbox={showInbox}
            />

            <LanguageSwitcher />
          </div>
        </div>
      </header>

      <div className="min-w-0 flex-1">
        {children}
      </div>

      <footer className="border-t border-[var(--border)] bg-[var(--surface)]">
        <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-2 px-4 py-5 text-sm text-[var(--muted)] sm:px-6">
          <span>{t.brand}</span>
        </div>
      </footer>
    </div>
  );
}

/** Connects the shell to the existing authentication port. */
export function CurrentUserShell({
  children,
}: {
  children: ReactNode;
}) {
  // The path only marks the active link. A route with parameters (for example
  // /opportunities/[id]) knows its path only at request time, so the shell renders inside a
  // Suspense boundary; until the path is known, no link is marked active.
  return (
    <Suspense fallback={<UserShell pathname={null}>{children}</UserShell>}>
      <PathnameShell>{children}</PathnameShell>
    </Suspense>
  );
}

function PathnameShell({ children }: { children: ReactNode }) {
  return <UserShell pathname={usePathname()}>{children}</UserShell>;
}

function UserShell({
  children,
  pathname,
}: {
  children: ReactNode;
  pathname: string | null;
}) {
  const { ready, unavailable, user } = useAuth();
  const active = ready && !unavailable && user?.id && !user.suspended ? user : null;

  return (
    <AppShell
      role={active?.role ?? null}
      verified={active?.verified}
      showInbox={active !== null}
      pathname={pathname ?? ""}
    >
      {children}
    </AppShell>
  );
}
