"use client";

// What students read about an institution on every one of its opportunities: its type, city,
// website and description. The owner edits the institution that verified their account
// (InstitutionEditor, on My opportunities); an administrator chooses any institution
// (AdminInstitutions, in the administration area). The backend checks both rules.
import { useEffect, useState, type FormEvent } from "react";
import { useAuth } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState, LoadingState } from "@/components/ui/states";
import { useInstitutions } from "@/components/use-institutions";
import type { OpportunityTexts } from "@/i18n/resources/opportunities";
import {
  INSTITUTION_KINDS,
  myInstitution,
  updateInstitution,
  type Institution,
  type InstitutionKind,
} from "@/lib/opportunities";

const INPUT =
  "min-h-11 w-full min-w-0 rounded-lg border border-[var(--input-border)] bg-[var(--surface)] px-3 py-2 text-sm";

interface Draft { kind: string; city: string; website: string; about: string }

function draftOf(i: Institution): Draft {
  return { kind: i.kind ?? "", city: i.city ?? "", website: i.website ?? "", about: i.about ?? "" };
}

function blankToNull(value: string): string | null {
  return value.trim() === "" ? null : value.trim();
}

/** The form for one institution. */
export function InstitutionForm({
  institution: initial,
  t,
  title,
  onSaved,
}: {
  institution: Institution;
  t: OpportunityTexts;
  title: string;
  onSaved?: (saved: Institution) => void;
}) {
  const { request } = useAuth();
  const [institution, setInstitution] = useState<Institution>(initial);
  const [draft, setDraft] = useState<Draft>(() => draftOf(initial));
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<"saved" | "error" | null>(null);
  const it = t.institution;

  const change = (key: keyof Draft) => (value: string) => {
    setDraft((d) => ({ ...d, [key]: value }));
    setMessage(null);
  };

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const saved = await updateInstitution(request, institution.id, {
        kind: (draft.kind || null) as InstitutionKind | null,
        city: blankToNull(draft.city),
        website: blankToNull(draft.website),
        about: blankToNull(draft.about),
      });
      setInstitution(saved);
      setDraft(draftOf(saved));
      setMessage("saved");
      onSaved?.(saved);
    } catch {
      setMessage("error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card as="section" aria-labelledby="institution-editor-heading" className="mb-6">
      <h2 id="institution-editor-heading" className="text-lg font-semibold">{title}</h2>
      <p className="mb-4 text-sm text-[var(--muted)]">{it.editHint}</p>
      <form onSubmit={save} className="grid gap-4 sm:grid-cols-2">
        <label className="flex min-w-0 flex-col gap-1.5 text-sm font-medium">
          {it.kind}
          <select className={INPUT} value={draft.kind} onChange={(e) => change("kind")(e.target.value)}>
            <option value="">{it.noKind}</option>
            {INSTITUTION_KINDS.map((k) => <option key={k} value={k}>{it.kinds[k]}</option>)}
          </select>
        </label>
        <label className="flex min-w-0 flex-col gap-1.5 text-sm font-medium">
          {it.city}
          <input className={INPUT} maxLength={80} value={draft.city} onChange={(e) => change("city")(e.target.value)} />
        </label>
        <label className="flex min-w-0 flex-col gap-1.5 text-sm font-medium sm:col-span-2">
          {it.website}
          <input
            className={INPUT}
            type="url"
            inputMode="url"
            maxLength={300}
            placeholder="https://"
            value={draft.website}
            onChange={(e) => change("website")(e.target.value)}
          />
        </label>
        <label className="flex min-w-0 flex-col gap-1.5 text-sm font-medium sm:col-span-2">
          {it.about}
          <textarea
            className={`${INPUT} min-h-24`}
            maxLength={1000}
            value={draft.about}
            onChange={(e) => change("about")(e.target.value)}
          />
        </label>
        <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
          <Button type="submit" variant="secondary" busy={busy}>{it.save}</Button>
          <p role="status" className={message === "error" ? "text-sm text-[var(--error-foreground)]" : "text-sm"}>
            {message === "saved" ? it.saved : message === "error" ? it.saveError : ""}
          </p>
        </div>
      </form>
    </Card>
  );
}

/** The owner's own institution: hidden when the account has none. */
export function InstitutionEditor({ t }: { t: OpportunityTexts }) {
  const { request } = useAuth();
  const [institution, setInstitution] = useState<Institution | null>(null);

  useEffect(() => {
    let live = true;
    myInstitution(request)
      .then((found) => { if (live && found) setInstitution(found); })
      .catch(() => {});
    return () => { live = false; };
  }, [request]);

  if (!institution) return null;
  return (
    <InstitutionForm
      key={institution.id}
      institution={institution}
      t={t}
      title={`${t.institution.editTitle}: ${institution.name}`}
    />
  );
}

/** An administrator chooses any institution and describes it. */
export function AdminInstitutions({ t }: { t: OpportunityTexts }) {
  const institutions = useInstitutions();
  const [chosen, setChosen] = useState("");
  // What was saved here, so that choosing the institution again shows the new values.
  const [saved, setSaved] = useState<Record<string, Institution>>({});
  const it = t.institution;

  if (institutions === null) return <LoadingState message={t.loading} />;
  if (institutions.length === 0) return <EmptyState message={it.noInstitutions} />;
  const institution = saved[chosen] ?? institutions.find((i) => i.id === chosen);

  return (
    <div className="flex flex-col gap-4">
      <label className="flex min-w-0 flex-col gap-1.5 text-sm font-medium sm:max-w-md">
        {it.choose}
        <select className={INPUT} value={chosen} onChange={(e) => setChosen(e.target.value)}>
          <option value="">{it.chooseHint}</option>
          {institutions.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
        </select>
      </label>
      {institution && (
        <InstitutionForm
          key={institution.id}
          institution={institution}
          t={t}
          title={institution.name}
          onSaved={(i) => setSaved((s) => ({ ...s, [i.id]: i }))}
        />
      )}
    </div>
  );
}
