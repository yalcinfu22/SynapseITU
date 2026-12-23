"use client";

import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";
import { NotificationLink } from "@/components/notification-navigation";
import { Icon, type IconName } from "@/components/ui/icons";
import type { UserRole } from "@/lib/current-user";
import { useLanguage } from "@/i18n/language-provider";
import { commonTexts } from "@/i18n/resources/common";
import { navItemClass } from "./nav-styles";

type TextKey = keyof typeof commonTexts.tr;

interface NavigationItem {
  label: TextKey;
  href: string;
  available: boolean;
  icon: IconName;
  /** Shown in the bar itself. The other items are in the menu. */
  primary?: boolean;
}

const HOME: NavigationItem = {
  label: "home",
  href: "/",
  available: true,
  icon: "home",
  primary: true,
};

const VISITOR_ITEMS: NavigationItem[] = [
  {
    label: "login",
    href: "/login",
    available: true,
    icon: "login",
    primary: true,
  },
  {
    label: "register",
    href: "/register",
    available: true,
    icon: "userPlus",
    primary: true,
  },
];

const STUDENT_ITEMS: NavigationItem[] = [
  {
    label: "search",
    href: "/search",
    available: true,
    icon: "search",
    primary: true,
  },
  {
    label: "mostFitting",
    href: "/most-fitting",
    available: true,
    icon: "spark",
    primary: true,
  },
  {
    label: "profile",
    href: "/profile",
    available: true,
    icon: "user",
  },
  {
    label: "applications",
    href: "/applications",
    available: true,
    icon: "file",
  },
  {
    label: "interestRequests",
    href: "/interest-requests",
    available: true,
    icon: "send",
  },
];

const OWNER_ITEMS: NavigationItem[] = [
  {
    label: "opportunities",
    href: "/owner/opportunities",
    available: true,
    icon: "briefcase",
    primary: true,
  },
  {
    label: "interestRequests",
    href: "/interest-requests",
    available: true,
    icon: "send",
  },
];

const ADMIN_ITEMS: NavigationItem[] = [
  {
    label: "admin",
    href: "/administration",
    available: true,
    icon: "shield",
    primary: true,
  },
];

const BOARDS: NavigationItem = { label: "boards", href: "/boards", available: true, icon: "boards", primary: true };

const COMMON_ITEMS: NavigationItem[] = [BOARDS];

const CHAT: NavigationItem = { label: "chat", href: "/chat", available: true, icon: "assistant" };

const ACCOUNT: NavigationItem = { label: "account", href: "/account", available: true, icon: "settings" };

function navigationFor(
  role: UserRole | null,
  verified: boolean,
): NavigationItem[] {
  switch (role) {
    case "student":
      return [HOME, ...STUDENT_ITEMS.filter(item => verified || item.label !== "mostFitting"), ...COMMON_ITEMS, ...(verified ? [CHAT] : []), ACCOUNT];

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

/**
 * The main navigation: one list, so every destination is one link. On a phone it is a tab
 * bar at the bottom of the screen; on wider screens it sits in the header. The items that
 * are not in the bar are in the menu.
 */
export function RoleNavigation({
  role,
  pathname,
  onNavigate,
  verified = false,
  showInbox = false,
}: RoleNavigationProps) {
  const { language } = useLanguage();
  const t = commonTexts[language];

  const [open, setOpen] = useState(false);
  const menuId = useId();
  const wrapper = useRef<HTMLLIElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  const items = navigationFor(role, verified);
  const primary = items.filter((item) => item.primary);
  const secondary = items.filter((item) => !item.primary);
  const secondaryActive = secondary.some((item) => item.available && pathname === item.href);

  // A press outside the open menu closes it.
  useEffect(() => {
    if (!open) return;
    const close = (event: PointerEvent) => {
      if (!wrapper.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, [open]);

  function navigate() {
    setOpen(false);
    onNavigate?.();
  }

  return (
    <nav
      aria-label={t.navigation}
      className="fixed inset-x-0 bottom-0 z-40 border-t border-[var(--border)] bg-[var(--surface)] md:static md:border-0 md:bg-transparent"
    >
      <ul className="mx-auto flex max-w-lg md:max-w-none">
        {primary.map((item) => {
          const active = pathname === item.href;

          return (
            <li key={item.href} className="min-w-0 flex-1 md:flex-none">
              {item.available ? (
                <Link
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  onClick={navigate}
                  className={navItemClass(active)}
                >
                  <Icon name={item.icon} className="size-6" />
                  <span>{t[item.label]}</span>
                </Link>
              ) : (
                <span className={navItemClass(false)}>
                  <Icon name={item.icon} className="size-6" />
                  <span>{t[item.label]}</span>
                  <span className="sr-only">({t.planned})</span>
                </span>
              )}
            </li>
          );
        })}

        {showInbox && (
          <li className="min-w-0 flex-1 md:flex-none">
            <NotificationLink
              active={pathname === "/inbox" || pathname.startsWith("/inbox/")}
              onNavigate={navigate}
            />
          </li>
        )}

        <li
          ref={wrapper}
          className="relative min-w-0 flex-1 md:flex-none"
          onKeyDown={(event) => {
            if (event.key === "Escape" && open) {
              setOpen(false);
              button.current?.focus();
            }
          }}
        >
          <button
            ref={button}
            type="button"
            aria-expanded={open}
            aria-controls={menuId}
            onClick={() => setOpen((previous) => !previous)}
            className={`w-full ${navItemClass(secondaryActive)}`}
          >
            <Icon name="user" className="size-6" />
            <span className="flex items-center gap-0.5">
              {t.menu}
              <Icon name="chevron" className="hidden size-3.5 md:block" />
            </span>
          </button>

          <ul
            id={menuId}
            className={`${open ? "block" : "hidden"} fixed inset-x-0 bottom-16 z-50 max-h-[70dvh] overflow-y-auto rounded-t-2xl border-t border-[var(--border)] bg-[var(--surface)] py-2 text-[var(--foreground)] shadow-[0_-12px_30px_-12px_rgba(14,26,43,0.35)] md:absolute md:inset-x-auto md:top-full md:right-0 md:bottom-auto md:mt-1 md:w-64 md:rounded-xl md:border md:shadow-[0_18px_40px_-16px_rgba(14,26,43,0.45)]`}
          >
            {secondary.map((item) => {
              const active = pathname === item.href;

              return (
                <li key={item.href}>
                  {item.available ? (
                    <Link
                      href={item.href}
                      aria-current={active ? "page" : undefined}
                      onClick={navigate}
                      className={`flex min-h-12 items-center gap-3 px-4 text-[0.95rem] hover:bg-[var(--surface-hover)] ${
                        active ? "bg-[var(--selected)] font-semibold text-[var(--primary)]" : ""
                      }`}
                    >
                      <Icon name={item.icon} className="size-5 text-[var(--muted)]" />
                      {t[item.label]}
                    </Link>
                  ) : (
                    <span className="flex min-h-12 flex-wrap items-center gap-x-3 px-4 text-[0.95rem] text-[var(--muted)]">
                      <Icon name={item.icon} className="size-5" />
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
        </li>
      </ul>
    </nav>
  );
}

