
"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useState, type ReactNode } from "react";
import { useAuth } from "@/components/auth-provider";
import type { UserRole } from "@/lib/current-user";
import { useLanguage } from "@/i18n/language-provider";
import { commonTexts } from "@/i18n/resources/common";
import { LanguageSwitcher } from "./language-switcher";
import { RoleNavigation } from "./role-navigation";
import { Button } from "@/components/ui/button";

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

  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <div className="flex min-h-screen min-w-0 flex-col">
      <a
        href="#main-content"
        className="sr-only z-50 rounded-lg bg-[var(--primary)] px-4 py-3 text-[var(--primary-foreground)] focus:not-sr-only focus:absolute focus:top-2 focus:left-2"
      >
        {t.skipToContent}
      </a>

      <header className="border-b border-[var(--border)] bg-[var(--surface)]">
        <div className="mx-auto w-full max-w-6xl px-4 py-4 sm:px-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Link
              href="/"
              className="text-xl font-bold tracking-tight text-[var(--primary)]"
            >
              {t.brand}
            </Link>

            <div className="flex items-center gap-2">
              <LanguageSwitcher />

              <Button
                variant="secondary"
                className="md:hidden"
                aria-expanded={menuOpen}
                aria-controls="primary-navigation"
                onClick={() =>
                  setMenuOpen((previous) => !previous)
                }
              >
                {t.menu}
              </Button>
            </div>
          </div>

          <div
            id="primary-navigation"
            className={`mt-4 border-t border-[var(--border)] pt-3 ${
              menuOpen ? "block" : "hidden"
            } md:block`}
          >
            <RoleNavigation
              role={role}
              pathname={pathname}
              verified={verified}
              showInbox={showInbox}
              onNavigate={() => setMenuOpen(false)}
            />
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
