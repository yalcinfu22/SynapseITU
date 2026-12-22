"use client";

// Skills and interests from the catalogue, as a list: the user types, sees the matching entries
// in their language and picks one; it is added as a chip. The stored text is the English name
// of the entry. A text that is not in the list is allowed and marked, so that the team can
// match it with an entry later.
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { useLanguage } from "@/i18n/language-provider";
import { catalogueTexts } from "@/i18n/resources/catalogue";
import { sameSpelling as same, termLabel, type TermKind } from "@/lib/catalogue";
import { Combobox } from "./combobox";
import { useCatalogue, useSuggestions } from "./use-catalogue";

export interface TermPickerProps {
  id: string;
  label: string;
  kind: TermKind;
  values: string[];
  onChange: (values: string[]) => void;
  error?: string;
}

/** A list of terms: one is added at a time, as a chip that can be removed. */
export function TermPicker({ id, label, kind, values, onChange, error }: TermPickerProps) {
  const { language } = useLanguage();
  const t = catalogueTexts[language];
  const [text, setText] = useState("");
  const [message, setMessage] = useState<{ text: string; shown: boolean } | null>(null);
  const input = useRef<HTMLInputElement>(null);
  // The texts typed here. Saved texts are never rewritten; these become their entry.
  const typed = useRef(new Set<string>());
  const { ready, unavailable, entry } = useCatalogue(kind, values);
  const answer = useSuggestions(kind, text, ready);

  const identity = (value: string) => same(entry(value)?.name ?? value);
  const taken = new Set(values.map(identity));
  const options = answer?.filter((term) => !taken.has(same(term.name))) ?? null;
  const shown = (value: string) => {
    const term = entry(value);
    return term ? termLabel(term, language) : value;
  };

  // The save button must not drop a text that waits in the field: the browser asks first.
  useEffect(() => {
    input.current?.setCustomValidity(text.trim() ? t.pending : "");
  }, [text, t]);

  // A text typed here that the catalogue knows by another spelling becomes the entry.
  useEffect(() => {
    const next = values.map((value) =>
      typed.current.has(value) ? entry(value)?.name ?? value : value,
    );
    if (next.every((value, position) => value === values[position])) return;
    onChange(next.filter((value, position) =>
      next.findIndex((other) => same(other) === same(value)) === position,
    ));
  }, [values, entry, onChange]);

  function add(value: string, name: string) {
    setText("");
    if (taken.has(identity(value))) {
      setMessage({ text: t.duplicate(name), shown: true });
      return;
    }
    onChange([...values, value]);
    setMessage({ text: t.added(name), shown: false });
  }

  function addTyped() {
    const value = text.trim();
    if (!value) return;
    const term = entry(value);
    if (term) {
      add(term.name, termLabel(term, language));
    } else {
      typed.current.add(value);
      add(value, shown(value));
    }
    input.current?.focus();
  }

  function remove(position: number) {
    setMessage({ text: t.removed(shown(values[position])), shown: false });
    onChange(values.filter((_, other) => other !== position));
    input.current?.focus();
  }

  const waiting = text.trim() !== "";
  const status = !waiting
    ? message
    : options === null
      ? null
      : options.length > 0
        ? { text: t.suggestions(options.length), shown: false }
        : answer?.length === 0
          ? { text: t.noMatch, shown: true }
          : null;
  const hasUnlisted = values.some((value) => entry(value) === null);
  const describedBy = [`${id}-hint`, error ? `${id}-error` : ""].filter(Boolean).join(" ");

  return (
    <div className="flex min-w-0 flex-col gap-2">
      <label htmlFor={id} className="text-sm font-semibold">
        {label}
      </label>

      <div className="flex min-w-0 items-start gap-2">
        <Combobox
          id={id}
          label={label}
          text={text}
          options={options}
          inputRef={input}
          invalid={Boolean(error)}
          describedBy={describedBy}
          onText={(next) => {
            setText(next);
            setMessage(null);
          }}
          onPick={(term) => add(term.name, termLabel(term, language))}
          onEnter={addTyped}
        />
        <Button variant="secondary" onClick={addTyped}>
          {t.add}
        </Button>
      </div>

      {/* A message that is shown takes the place of the hint, so the chips do not move. */}
      <p id={`${id}-hint`} className={status?.shown ? "sr-only" : "text-sm text-[var(--muted)]"}>
        {unavailable ? t.unavailable : t.hint}
      </p>

      <p
        role="status"
        className={status?.shown ? "text-sm text-[var(--foreground)]" : "sr-only"}
      >
        {status?.text}
      </p>

      {values.length === 0 ? (
        <p className="text-sm text-[var(--muted)]">{t.empty}</p>
      ) : (
        <ul aria-label={t.chosen(label)} className="flex min-w-0 flex-wrap gap-2">
          {values.map((value, position) => {
            const name = shown(value);
            const unlisted = entry(value) === null;
            return (
              <li
                key={`${position}-${value}`}
                className={`inline-flex min-h-10 max-w-full items-center gap-1.5 rounded-full border py-1 pr-1 pl-3.5 text-sm ${
                  unlisted
                    ? "border-[var(--warning-foreground)] bg-[var(--warning-background)]"
                    : "border-[var(--border)] bg-[var(--selected)]"
                }`}
              >
                <span className="min-w-0 font-medium wrap-break-word">{name}</span>
                {unlisted && (
                  <span className="shrink-0 text-xs text-[var(--warning-foreground)]">
                    {`(${t.unlisted})`}
                  </span>
                )}
                <button
                  type="button"
                  aria-label={t.remove(name)}
                  onClick={() => remove(position)}
                  className="grid size-8 shrink-0 place-items-center rounded-full text-[var(--muted)] hover:bg-[var(--surface)] hover:text-[var(--foreground)]"
                >
                  <Icon name="close" />
                </button>
              </li>
            );
          })}
        </ul>
      )}

      {hasUnlisted && (
        <p className="text-sm text-[var(--warning-foreground)]">{t.unlistedNote}</p>
      )}

      {error && (
        <p id={`${id}-error`} className="text-sm text-[var(--error-foreground)]">
          {error}
        </p>
      )}
    </div>
  );
}
