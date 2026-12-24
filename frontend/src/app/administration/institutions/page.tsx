"use client";

// An administrator describes any institution: its type, city, website and description (#269).
import { AdminInstitutions } from "@/components/institution-editor";
import { useAdminLanguage } from "@/components/admin-shell";
import { texts } from "@/i18n/resources/opportunities";

export default function Page() {
  const { language, t } = useAdminLanguage();
  return (
    <section className="space-y-4">
      <h2 className="text-xl font-semibold">{t.institutions}</h2>
      <AdminInstitutions t={texts[language]} />
    </section>
  );
}
