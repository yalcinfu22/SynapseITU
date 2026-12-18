
"use client";

import Link from "next/link";
import { NotificationLink } from "@/components/notification-navigation";
import type { UserRole } from "@/lib/current-user";
import { useLanguage } from "@/i18n/language-provider";
import { commonTexts } from "@/i18n/resources/common";

type TextKey = keyof typeof commonTexts.tr;

interface NavigationItem {
  label: TextKey;
  href: string;
  available: boolean;
}

const HOME: NavigationItem = {
  label: "home",
  href: "/",
  available: true,
};

const VISITOR_ITEMS: NavigationItem[] = [
  {
    label: "login",
    href: "/login",
    available: true,
  },
  {
    label: "register",
    href: "/register",
    available: true,
  },
];

const STUDENT_ITEMS: NavigationItem[] = [
  {
    label: "search",
    href: "/search",
    available: true,
  },
  {
    label: "mostFitting",
    href: "/most-fitting",
    available: true,
  },
  {
    label: "profile",
    href: "/profile",
    available: false,
  },
  {
    label: "applications",
    href: "/applications",
    available: true,
  },
  {
    label: "interestRequests",
    href: "/interest-requests",
    available: true,
  },
];

const OWNER_ITEMS: NavigationItem[] = [
  {
    label: "opportunities",
    href: "/owner/opportunities",
    available: true,
  },
  {
    label: "interestRequests",
    href: "/interest-requests",
    available: true,
  },
];

const ADMIN_ITEMS: NavigationItem[] = [
  {
    label: "admin",
    href: "/administration",
    available: true,
  },
];

const BOARDS: NavigationItem = { label: "boards", href: "/boards", available: true };

const COMMON_ITEMS: NavigationItem[] = [
  BOARDS,
  {
    label: "chat",
    href: "/chat",
    available: false,
  },
];

const ACCOUNT: NavigationItem = { label: "account", href: "/account", available: true };

function navigationFor(
  role: UserRole | null,
  verified: boolean,
): NavigationItem[] {
  switch (role) {
    case "student":
      return [HOME, ...STUDENT_ITEMS.filter(item => verified || item.label !== "mostFitting"), ...COMMON_ITEMS, ACCOUNT];

    case "owner":
      return [HOME, ...OWNER_ITEMS, ...COMMON_ITEMS, ACCOUNT];

    case "admin":
      return [HOME, ...ADMIN_ITEMS, ACCOUNT];

    default:
      // Anyone reads the boards without an account (FR-46).
      return [HOME, BOARDS, ...VISITOR_ITEMS, ACCOUNT];
  }
}

interface RoleNavigationProps {
  role: UserRole | null;
  pathname: string;
  onNavigate?: () => void;
  verified?: boolean;
  showInbox?: boolean;
}

export function RoleNavigation({
  role,
  pathname,
  onNavigate,
  verified = false,
  showInbox = false,
}: RoleNavigationProps) {
  const { language } = useLanguage();
  const t = commonTexts[language];

  return (
    <nav aria-label={t.navigation}>
      <ul className="flex flex-col gap-1 md:flex-row md:flex-wrap">
        {navigationFor(role, verified).map((item) => {
          const active = pathname === item.href;

          return (
            <li key={item.href}>
              {item.available ? (
                <Link
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  onClick={onNavigate}
                  className={`flex min-h-11 items-center rounded-lg px-3 py-2 text-sm font-medium ${
                    active
                      ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                      : "text-[var(--foreground)] hover:bg-[var(--surface-hover)]"
                  }`}
                >
                  {t[item.label]}
                </Link>
              ) : (
                <span
                  className="flex min-h-11 flex-wrap items-center gap-1 rounded-lg px-3 py-2 text-sm text-[var(--muted)]"
                >
                  {t[item.label]}

                  <span className="text-xs">
                    ({t.planned})
                  </span>
                </span>
              )}
            </li>
          );
        })}
        {showInbox && <li>
          <NotificationLink active={pathname === "/inbox" || pathname.startsWith("/inbox/")}
            onNavigate={onNavigate} />
        </li>}
      </ul>
    </nav>
  );
}
