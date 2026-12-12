"use client";

import Link from "next/link";
import { useLanguage } from "@/i18n/language-provider";
import { createContext, useContext, useEffect, useState } from "react";
import { useAuth } from "./auth-provider";
import { english, turkish } from "./notification-texts";

const NotificationContext = createContext<{
  refreshBadge: () => void;
  badgeRevision: number;
} | null>(null);

export function NotificationProvider({ children }: { children: React.ReactNode }) {
  const [badgeRevision, setBadgeRevision] = useState(0);
  return <NotificationContext.Provider value={{
    badgeRevision, refreshBadge: () => setBadgeRevision(n => n + 1),
  }}>{children}</NotificationContext.Provider>;
}
export function useNotificationLanguage() {
  const context = useContext(NotificationContext);
  const { language, setLanguage } = useLanguage();
  if (!context) throw new Error("Notification provider is required.");
  return { ...context, language, setLanguage, t: language === "tr" ? turkish : english };
}

type NotificationLinkProps = { active?: boolean; onNavigate?: () => void };

export function NotificationLink(props: NotificationLinkProps) {
  const { ready, user, unavailable } = useAuth();
  return ready && !unavailable && user?.id && !user.suspended
    ? <UnreadLink key={`${user.id}:${user.sessionGeneration}`} {...props} /> : null;
}

function UnreadLink({ active, onNavigate }: NotificationLinkProps) {
  const { get } = useAuth();
  const { language, t, badgeRevision } = useNotificationLanguage();
  const [count, setCount] = useState<number | null>(null);
  useEffect(() => {
    let live = true;
    let reading = false;
    async function load() {
      if (!live || reading) return;
      reading = true;
      try {
        const { count } = await get<{ count: number }>("/notifications/unread-count");
        if (live) setCount(count);
      } catch {
        if (live) setCount(null);
      } finally {
        reading = false;
      }
    }
    void load();
    const onFocus = () => { void load(); };
    window.addEventListener("focus", onFocus);
    const timer = window.setInterval(onFocus, 60_000);
    return () => {
      live = false;
      clearInterval(timer);
      window.removeEventListener("focus", onFocus);
    };
  }, [get, badgeRevision]);

  return <Link href="/inbox" lang={language} aria-current={active ? "page" : undefined}
    onClick={onNavigate}
    className={`flex min-h-11 items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium ${
      active ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
        : "text-[var(--foreground)] hover:bg-[var(--surface-hover)]"
    }`}>
    {t.inbox}
    {count !== null && count > 0 && <span className="rounded-full border px-2 text-sm">
      <span aria-hidden="true">{count}</span><span className="sr-only">{t.count(count)}</span>
    </span>}
  </Link>;
}
