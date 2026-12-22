"use client";

// The text input of the term picker with its list of suggestions.
import { useState, type KeyboardEvent, type RefObject } from "react";
import { useLanguage } from "@/i18n/language-provider";
import { sameSpelling as same, termLabel, type Term } from "@/lib/catalogue";

const INPUT =
  "min-h-11 w-full min-w-0 rounded-md border bg-[var(--surface)] px-3 py-2 text-[0.95rem] transition-colors hover:border-[var(--foreground)]";

/** Beside the name of a suggestion: the name in the other language, and the spelling that
 *  matched when it is neither of the names ("dotnet" for .NET). */
function besideName(term: Term, language: "tr" | "en"): string {
  const name = termLabel(term, language);
  const other = language === "tr" ? term.name : term.tr;
  const parts = [other, term.matched ?? name].filter((text) => same(text) !== same(name));
  return parts.length === 2 && same(parts[0]) === same(parts[1]) ? parts[0] : parts.join(", ");
}

interface ComboboxProps {
  id: string;
  label: string;
  text: string;
  options: Term[] | null;
  onText: (text: string) => void;
  onPick: (term: Term) => void;
  /** Enter with no option chosen. Enter in this field never submits the form. */
  onEnter: () => void;
  onBlur?: () => void;
  inputRef?: RefObject<HTMLInputElement | null>;
  required?: boolean;
  invalid?: boolean;
  describedBy?: string;
}

/** The text input with its list of suggestions (ARIA combobox, list autocomplete). */
export function Combobox({
  id, label, text, options, onText, onPick, onEnter, onBlur, inputRef, required, invalid, describedBy,
}: ComboboxProps) {
  const { language } = useLanguage();
  const listId = `${id}-suggestions`;
  const [focused, setFocused] = useState(false);
  const [dismissed, setDismissed] = useState(false);
  // The chosen option by its name, so that a new answer cannot leave a wrong row chosen.
  const [chosen, setChosen] = useState<string | null>(null);

  const open = focused && !dismissed && options !== null && options.length > 0;
  const index = open ? options.findIndex((term) => term.name === chosen) : -1;

  function move(step: 1 | -1) {
    if (!options?.length) return;
    const next = index < 0
      ? (step > 0 ? 0 : options.length - 1)
      : (index + step + options.length) % options.length;
    setDismissed(false);
    setChosen(options[next].name);
  }

  function pick(term: Term) {
    setChosen(null);
    onPick(term);
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.nativeEvent.isComposing) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      if (!options?.length) return;
      event.preventDefault();
      move(event.key === "ArrowDown" ? 1 : -1);
    } else if (event.key === "Escape") {
      if (!open) return;
      event.preventDefault();
      setDismissed(true);
      setChosen(null);
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (index >= 0) pick(options![index]);
      else onEnter();
    }
  }

  return (
    <div className="relative min-w-0 flex-1">
      <input
        ref={inputRef}
        id={id}
        type="text"
        role="combobox"
        autoComplete="off"
        aria-autocomplete="list"
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        aria-activedescendant={index >= 0 ? `${listId}-${index}` : undefined}
        aria-invalid={invalid || undefined}
        aria-describedby={describedBy || undefined}
        required={required}
        value={text}
        onChange={(event) => {
          setDismissed(false);
          setChosen(null);
          onText(event.target.value);
        }}
        onKeyDown={onKeyDown}
        onFocus={() => setFocused(true)}
        onBlur={() => {
          setFocused(false);
          setChosen(null);
          onBlur?.();
        }}
        className={`${INPUT} ${
          invalid ? "border-[var(--error-foreground)]" : "border-[var(--input-border)]"
        }`}
      />

      {open && (
        <ul
          id={listId}
          role="listbox"
          aria-label={label}
          className="absolute inset-x-0 top-full z-20 mt-1 overflow-hidden rounded-md border border-[var(--border)] bg-[var(--surface)] py-1 shadow-[0_18px_40px_-16px_rgba(14,26,43,0.45)]"
        >
          {options.map((term, position) => {
            const name = termLabel(term, language);
            const more = besideName(term, language);
            return (
              <li
                key={term.name}
                id={`${listId}-${position}`}
                role="option"
                aria-selected={position === index}
                // The input keeps the focus, so the list stays open for the click.
                onMouseDown={(event) => event.preventDefault()}
                onMouseEnter={() => setChosen(term.name)}
                onClick={() => pick(term)}
                className={`flex min-h-11 cursor-pointer items-center px-3 py-2 text-[0.95rem] ${
                  position === index ? "bg-[var(--selected)]" : ""
                }`}
              >
                <span className="min-w-0 wrap-break-word">
                  {name}
                  {more && (
                    <>
                      {" "}
                      <span className="text-[var(--muted)]">{`(${more})`}</span>
                    </>
                  )}
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
