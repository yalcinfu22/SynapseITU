// The details of an opportunity on its page (WBS-5.1): working time, where, project status,
// topics and the contact the owner published. Nothing is shown for an empty detail.
import { Card } from "@/components/ui/card";
import type { OpportunityTexts } from "@/i18n/resources/opportunities";
import type { OpportunityDetails as Details } from "@/lib/opportunities";

const LINK = "font-medium text-[var(--primary)] underline";

export function OpportunityDetails({ opportunity, t }: { opportunity: Details; t: OpportunityTexts }) {
  const d = t.details;
  const where = opportunity.location_type === "remote"
    ? d.locationTypes.remote
    : [opportunity.location_type ? d.locationTypes[opportunity.location_type] : null, opportunity.city]
      .filter(Boolean).join(" · ");
  const facts: [string, string][] = [];
  if (opportunity.work_time) facts.push([d.workTime, d.workTimes[opportunity.work_time]]);
  if (where) facts.push([d.locationType, where]);
  if (opportunity.project_status) facts.push([d.projectStatus, d.projectStatuses[opportunity.project_status]]);
  const tags = opportunity.tags ?? [];
  const contact = opportunity.contact;
  if (!facts.length && !tags.length && !contact) return null;
  return (
    <Card as="section" aria-labelledby="details-heading">
      <h2 id="details-heading" className="mb-3 text-lg font-semibold">{d.title}</h2>
      {facts.length > 0 && (
        <dl className="grid gap-x-6 gap-y-2 sm:grid-cols-3">
          {facts.map(([label, value]) => (
            <div key={label}>
              <dt className="text-sm text-[var(--muted)]">{label}</dt>
              <dd className="font-medium">{value}</dd>
            </div>
          ))}
        </dl>
      )}
      {tags.length > 0 && (
        <div className="mt-4">
          <h3 className="text-sm text-[var(--muted)]">{d.tags}</h3>
          <ul className="mt-1 flex flex-wrap gap-2">
            {tags.map((tag) => (
              <li key={tag} className="rounded-full border border-[var(--border)] px-3 py-1 text-sm">{tag}</li>
            ))}
          </ul>
        </div>
      )}
      {contact && (
        <div className="mt-4">
          <h3 className="text-sm text-[var(--muted)]">{d.contact}</h3>
          <ul className="mt-1 flex flex-col gap-1">
            {contact.name && <li className="font-medium">{contact.name}</li>}
            {contact.email && <li><a className={LINK} href={`mailto:${contact.email}`}>{contact.email}</a></li>}
            {contact.phone && <li><a className={LINK} href={`tel:${contact.phone.replace(/[^+\d]/g, "")}`}>{contact.phone}</a></li>}
            {contact.url && /^https?:\/\//.test(contact.url) && (
              <li><a className={LINK} href={contact.url} target="_blank" rel="noopener noreferrer">{contact.url}</a></li>
            )}
          </ul>
        </div>
      )}
    </Card>
  );
}
