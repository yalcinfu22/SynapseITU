"use client";

// Create an opportunity as a draft, or publish it (WBS-5.1, UC-05, FR-25; UI-06).
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { OpportunityForm } from "@/components/opportunity-form";
import { OwnerGate } from "@/components/owner-gate";
import { useInstitutions } from "@/components/use-institutions";
import { Card } from "@/components/ui/card";
import { LoadingState } from "@/components/ui/states";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/opportunities";
import { createOpportunity, type OpportunityInput } from "@/lib/opportunities";

function CreateForm() {
  const { request } = useAuth();
  const router = useRouter();
  const institutions = useInstitutions();
  const { language } = useLanguage();
  const t = texts[language];

  async function submit(data: OpportunityInput, publish: boolean) {
    const created = await createOpportunity(request, data, publish);
    router.push(`/owner/opportunities/${created.id}`);
  }

  if (institutions === null) return <LoadingState message={t.loading} />;
  return (
    <Card>
      <OpportunityForm institutions={institutions} onSubmit={submit} />
    </Card>
  );
}

export default function NewOpportunityPage() {
  const { language } = useLanguage();
  const t = texts[language];
  return (
    <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-3xl px-4 py-8 sm:px-6">
      <Link href="/owner/opportunities" className="text-sm font-medium text-[var(--primary)] underline">
        {t.back}
      </Link>
      <h1 className="mb-6 mt-3 text-2xl font-semibold sm:text-3xl">{t.createTitle}</h1>
      <OwnerGate>
        <CreateForm />
      </OwnerGate>
    </main>
  );
}
