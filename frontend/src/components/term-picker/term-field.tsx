"use client";

// One skill or interest from the catalogue, as a text field with suggestions (a skill
// requirement). The stored text is the English name of the entry; a text that is not in the
// list is allowed and gets a note.
import { useEffect, useMemo, useRef, useState } from "react";
import { useLanguage } from "@/i18n/language-provider";
import { catalogueTexts } from "@/i18n/resources/catalogue";
import { termLabel, type TermKind } from "@/lib/catalogue";
import { Combobox } from "./combobox";
import { useCatalogue, useSuggestions } from "./use-catalogue";

export interface TermFieldProps {
  id: string;
  label: string;
  kind: TermKind;
  value: string;
  onChange: (value: string) => void;
  required?: boolean;
}

/** One term: a text field with the suggestions of the catalogue. */
export function TermField({ id, label, kind, value, onChange, required }: TermFieldProps) {
  const { language } = useLanguage();
  const t = catalogueTexts[language];
  // The text in the field while the user types; null when the field shows the stored value.
  const [typing, setTyping] = useState<string | null>(null);
  // A stored value is not rewritten before the user changes the field.
  const edited = useRef(false);
  const settled = useMemo(() => (typing === null && value ? [value] : []), [typing, value]);
  const { ready, entry } = useCatalogue(kind, settled);
  const options = useSuggestions(kind, typing ?? "", ready);
  const term = entry(value);
  const unlisted = typing === null && value.trim() !== "" && term === null;

  // A text typed here that the catalogue knows by another spelling becomes the entry.
  useEffect(() => {
    if (typing === null && edited.current && term && term.name !== value) onChange(term.name);
  }, [typing, term, value, onChange]);

  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-semibold">
        {label}
        {required && <span aria-hidden="true"> *</span>}
      </label>

      <div className="flex min-w-0">
        <Combobox
          id={id}
          label={label}
          text={typing ?? (term ? termLabel(term, language) : value)}
          options={options}
          required={required}
          describedBy={unlisted ? `${id}-note` : undefined}
          onText={(next) => {
            edited.current = true;
            setTyping(next);
            onChange(entry(next)?.name ?? next);
          }}
          onPick={(picked) => {
            edited.current = true;
            setTyping(null);
            onChange(picked.name);
          }}
          onEnter={() => setTyping(null)}
          onBlur={() => setTyping(null)}
        />
      </div>

      <p role="status" className="sr-only">
        {options && options.length > 0 ? t.suggestions(options.length) : ""}
      </p>

      {unlisted && (
        <p id={`${id}-note`} className="text-sm text-[var(--warning-foreground)]">
          {t.unlistedField}
        </p>
      )}
    </div>
  );
}
