"use client";

// The optional details of an opportunity in its form (WBS-5.1): working time, where the
// work happens, project status, topics and the contact the owner chooses to publish.
import { FormField } from "@/components/ui/form-field";
import type { OpportunityTexts } from "@/i18n/resources/opportunities";
import {
  LOCATION_TYPES,
  MAX_TAGS,
  PROJECT_STATUSES,
  WORK_TIMES,
  type Contact,
  type LocationType,
  type OpportunityDetails,
  type ProjectStatus,
  type WorkTime,
} from "@/lib/opportunities";

export interface DetailsDraft {
  work_time: WorkTime | "";
  location_type: LocationType | "";
  city: string;
  project_status: ProjectStatus | "";
  tags: string;
  contact: Required<Contact>;
}

export function detailsDraftOf(initial?: OpportunityDetails): DetailsDraft {
  return {
    work_time: initial?.work_time ?? "",
    location_type: initial?.location_type ?? "",
    city: initial?.city ?? "",
    project_status: initial?.project_status ?? "",
    tags: (initial?.tags ?? []).join(", "),
    contact: {
      name: initial?.contact?.name ?? "",
      email: initial?.contact?.email ?? "",
      phone: initial?.contact?.phone ?? "",
      url: initial?.contact?.url ?? "",
    },
  };
}

/** Each topic once (case is ignored), at most MAX_TAGS, as the API keeps them. */
export function tagsOf(text: string): string[] {
  const seen = new Set<string>();
  const tags: string[] = [];
  for (const part of text.split(",")) {
    const tag = part.trim();
    const key = tag.toLocaleLowerCase("tr");
    if (tag && !seen.has(key)) {
      seen.add(key);
      tags.push(tag);
    }
  }
  return tags.slice(0, MAX_TAGS);
}

/** What the API receives: every detail, null for an empty one (that also clears it). */
export function detailsInput(draft: DetailsDraft): OpportunityDetails {
  const contact = Object.fromEntries(
    Object.entries(draft.contact).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v),
  ) as Contact;
  const remote = draft.location_type === "remote";
  return {
    work_time: draft.work_time || null,
    location_type: draft.location_type || null,
    city: remote ? null : draft.city.trim() || null,
    project_status: draft.project_status || null,
    tags: tagsOf(draft.tags),
    contact: Object.keys(contact).length ? contact : null,
  };
}

const INPUT =
  "min-h-11 w-full min-w-0 rounded-md border bg-[var(--surface)] px-3 py-2 text-[var(--foreground)] " +
  "focus:outline-none focus:ring-2 focus:ring-[var(--focus)] disabled:opacity-60";

function Choice<T extends string>({ id, label, value, options, names, notSet, error, onChange }: {
  id: string; label: string; value: T | ""; options: readonly T[]; names: Record<T, string>;
  notSet: string; error?: string; onChange: (value: T | "") => void;
}) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium">{label}</label>
      <select id={id} value={value} aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined}
        onChange={(e) => onChange(e.target.value as T | "")}
        className={`${INPUT} ${error ? "border-[var(--error-foreground)]" : "border-[var(--input-border)]"}`}>
        <option value="">{notSet}</option>
        {options.map((o) => <option key={o} value={o}>{names[o]}</option>)}
      </select>
      {error && <p id={`${id}-error`} className="text-sm text-[var(--error-foreground)]">{error}</p>}
    </div>
  );
}

export function OpportunityDetailsFields({ draft, onChange, t, error, disabled }: {
  draft: DetailsDraft;
  onChange: (draft: DetailsDraft) => void;
  t: OpportunityTexts;
  /** The message for a field the API refused, by its name. */
  error: (name: string) => string | undefined;
  disabled?: boolean;
}) {
  const d = t.details;
  const set = (change: Partial<DetailsDraft>) => onChange({ ...draft, ...change });
  const contact = (change: Partial<Contact>) => set({ contact: { ...draft.contact, ...change } });
  return (
    <fieldset className="flex flex-col gap-4" disabled={disabled}>
      <legend className="mb-1 text-sm font-medium">{d.title}</legend>
      <p className="-mt-2 text-sm text-[var(--muted)]">{d.hint}</p>
      <div className="grid gap-4 sm:grid-cols-3">
        <Choice id="opportunity-work-time" label={d.workTime} value={draft.work_time} options={WORK_TIMES}
          names={d.workTimes} notSet={d.notSet} error={error("work_time")}
          onChange={(work_time) => set({ work_time })} />
        <Choice id="opportunity-location-type" label={d.locationType} value={draft.location_type}
          options={LOCATION_TYPES} names={d.locationTypes} notSet={d.notSet} error={error("location_type")}
          onChange={(location_type) => set({ location_type })} />
        {draft.location_type !== "remote" && (
          <FormField id="opportunity-city" label={d.city} value={draft.city} maxLength={80}
            error={error("city")} onChange={(e) => set({ city: e.target.value })} />
        )}
      </div>
      <div className="grid gap-4 sm:grid-cols-[1fr_2fr]">
        <Choice id="opportunity-project-status" label={d.projectStatus} value={draft.project_status}
          options={PROJECT_STATUSES} names={d.projectStatuses} notSet={d.notSet}
          error={error("project_status")} onChange={(project_status) => set({ project_status })} />
        <FormField id="opportunity-tags" label={d.tags} hint={d.tagsHint} value={draft.tags}
          error={error("tags")} onChange={(e) => set({ tags: e.target.value })} />
      </div>
      <fieldset className="flex flex-col gap-3">
        <legend className="mb-1 text-sm font-medium">{d.contact}</legend>
        <p className="-mt-1 text-sm text-[var(--muted)]">{d.contactHint}</p>
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField id="opportunity-contact-name" label={d.contactName} value={draft.contact.name}
            maxLength={100} error={error("contact.name")} onChange={(e) => contact({ name: e.target.value })} />
          <FormField id="opportunity-contact-email" label={d.contactEmail} type="email" value={draft.contact.email}
            maxLength={254} error={error("contact.email")} onChange={(e) => contact({ email: e.target.value })} />
          <FormField id="opportunity-contact-phone" label={d.contactPhone} type="tel" value={draft.contact.phone}
            maxLength={30} error={error("contact.phone")} onChange={(e) => contact({ phone: e.target.value })} />
          <FormField id="opportunity-contact-url" label={d.contactUrl} type="url" value={draft.contact.url}
            maxLength={300} placeholder="https://" error={error("contact.url")}
            onChange={(e) => contact({ url: e.target.value })} />
        </div>
      </fieldset>
    </fieldset>
  );
}
