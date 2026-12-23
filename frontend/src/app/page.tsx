
"use client";

import { useLanguage } from "@/i18n/language-provider";
import { commonTexts } from "@/i18n/resources/common";
import { useAuth } from "@/components/auth-provider";
import { StudentDashboard } from "@/components/student-dashboard";
import Link from "next/link";
import { HomeHero } from "@/components/home-hero";

export default function Home() {
  const { language } = useLanguage();
  const t = commonTexts[language];
  const { ready, user } = useAuth();
  if (ready && user?.role === "student") return <StudentDashboard />;

  return (
    <main
      id="main-content"
      tabIndex={-1}
      className="mx-auto flex w-full max-w-6xl flex-col gap-6 px-4 py-6 sm:px-6 sm:py-8"
    >
      <HomeHero size="hero" title={t.brand} text={t.homeDescription}>
        {ready && !user && (
          <>
            <Link
              href="/register"
              className="inline-flex min-h-11 items-center rounded-full bg-gold px-6 font-semibold text-navy hover:bg-[#d8bd89]"
            >
              {t.register}
            </Link>
            <Link
              href="/login"
              className="inline-flex min-h-11 items-center rounded-full border border-white/40 px-6 font-semibold text-white hover:bg-white/10"
            >
              {t.login}
            </Link>
          </>
        )}
      </HomeHero>
    </main>
  );
}
