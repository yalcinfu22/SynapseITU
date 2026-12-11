
"use client";

import Link from "next/link";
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
    available: false,
  },
  {
    label: "register",
    href: "/register",
    available: false,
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
    available: false,
  },
];

const OWNER_ITEMS: NavigationItem[] = [
  {
    label: "opportunities",
    href: "/owner/opportunities",
    available: false,
  },
];

const ADMIN_ITEMS: NavigationItem[] = [
  {
    label: "admin",
    href: "/admin",
    available: false,
  },
];

const COMMON_ITEMS: NavigationItem[] = [
  {
    label: "boards",
    href: "/boards",
    available: false,
  },
  {
    label: "chat",
    href: "/chat",
    available: false,
  },
  {
    label: "notifications",
    href: "/notifications",
    available: false,
  },
];

function navigationFor(
  role: UserRole | null,
): NavigationItem[] {
  switch (role) {
    case "student":
      return [HOME, ...STUDENT_ITEMS, ...COMMON_ITEMS];

    case "owner":
      return [HOME, ...OWNER_ITEMS, ...COMMON_ITEMS];

    case "admin":
      return [HOME, ...ADMIN_ITEMS];

    default:
      return [HOME, ...VISITOR_ITEMS];
  }
}

interface RoleNavigationProps {
  role: UserRole | null;
  pathname: string;
  onNavigate?: () => void;
}

export function RoleNavigation({
  role,
  pathname,
  onNavigate,
}: RoleNavigationProps) {
  const { language } = useLanguage();
  const t = commonTexts[language];

  return (
    <nav aria-label={t.navigation}>
      <ul className="flex flex-col gap-1 md:flex-row md:flex-wrap">
        {navigationFor(role).map((item) => {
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
      </ul>
    </nav>
  );
}
