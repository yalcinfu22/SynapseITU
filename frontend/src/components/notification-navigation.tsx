"use client";

import Link from "next/link";
import { createContext, useContext, useEffect, useState } from "react";
import { useAuth } from "./auth-provider";
import { english, turkish } from "./notification-texts";

type Language = "en" | "tr";
const NotificationContext = createContext<{
  language: Language;
  setLanguage: (language: Language) => void;
  refreshBadge: () => void;
  badgeRevision: number;
} | null>(null);

export function NotificationProvider({ children }: { children: React.ReactNode }) {
  const [language, setLanguage] = useState<Language>("en");
  const [badgeRevision, setBadgeRevision] = useState(0);
  return <NotificationContext.Provider value={{
    language, setLanguage, badgeRevision, refreshBadge: () => setBadgeRevision(n => n + 1),
  }}>{children}</NotificationContext.Provider>;
}
export function useNotificationLanguage() {
  const context = useContext(NotificationContext);
  if (!context) throw new Error("Notification provider is required.");
  return { ...context, t: context.language === "tr" ? turkish : english };
}

export function NotificationLink() {
  const { ready, user } = useAuth();
  return ready && user && !user.suspended ? <UnreadLink key={user.id} /> : null;
}

function UnreadLink() {
  const { get } = useAuth();
  const { language, t, badgeRevision } = useNotificationLanguage();
  const [count, setCount] = useState<number | null>(null);
  useEffect(() => {
    let live = true;
    let reading = false;
    async function load() {
      if (reading) return;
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

  return <Link href="/inbox" lang={language} className="inline-flex items-center gap-2">
    {t.inbox}
    {count !== null && count > 0 && <span className="rounded-full border px-2 text-sm">
      <span aria-hidden="true">{count}</span><span className="sr-only">{t.count(count)}</span>
    </span>}
  </Link>;
}
