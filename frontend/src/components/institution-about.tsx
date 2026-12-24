// What students read about the institution of an opportunity: its type, city, website and
// description. Nothing is shown while the institution has no information.
import { Card } from "@/components/ui/card";
import type { OpportunityTexts } from "@/i18n/resources/opportunities";
import type { Institution } from "@/lib/opportunities";

export function InstitutionAbout({ institution, t }: { institution: Institution; t: OpportunityTexts }) {
  const { kind, city, website, about } = institution;
  if (!kind && !city && !website && !about) return null;
  const facts = [kind ? t.institution.kinds[kind] : null, city].filter(Boolean).join(" · ");
  return (
    <Card as="section" aria-labelledby="institution-heading">
      <h2 id="institution-heading" className="mb-2 text-lg font-semibold">
        {t.institution.aboutTitle(institution.name)}
      </h2>
      {facts && <p className="text-sm text-[var(--muted)]">{facts}</p>}
      {about && <p className="mt-2 leading-relaxed whitespace-pre-line">{about}</p>}
      {website && /^https?:\/\//i.test(website) && (
        <p className="mt-2 text-sm">
          {`${t.institution.website}: `}
          <a href={website} target="_blank" rel="noopener noreferrer" className="text-action break-all">
            {website}
          </a>
        </p>
      )}
    </Card>
  );
}
