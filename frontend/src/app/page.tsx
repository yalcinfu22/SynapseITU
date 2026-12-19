
"use client";

import { useLanguage } from "@/i18n/language-provider";
import { commonTexts } from "@/i18n/resources/common";
import { useAuth } from "@/components/auth-provider";
import { StudentDashboard } from "@/components/student-dashboard";
import { Card } from "@/components/ui/card";

export default function Home() {
  const { language } = useLanguage();
  const t = commonTexts[language];
  const { ready, user } = useAuth();
  if (ready && user?.role === "student") return <StudentDashboard />;

  return (
    <main
      id="main-content"
      tabIndex={-1}
      className="mx-auto flex w-full max-w-6xl flex-col gap-6 px-4 py-10 sm:px-6 sm:py-16"
    >
      <Card className="py-12 sm:p-12">
        <p className="mb-3 text-sm font-medium text-[var(--primary)]">
          {t.home}
        </p>

        <h1 className="text-3xl font-bold tracking-tight sm:text-5xl">
          {t.brand}
        </h1>

        <p className="mt-5 max-w-2xl text-base leading-relaxed text-[var(--muted)] sm:text-lg">
          {t.homeDescription}
        </p>
      </Card>
    </main>
  );
}
