"use client";

// A language dropdown for the requirement form and the student profile: ISO 639-1 codes with
// their names in the page language ("en — English"), common languages first. A stored code
// outside the list (old data) stays selectable, so editing never loses it.
import { useLanguage } from "@/i18n/language-provider";
import { languageLabel, languageOptions } from "@/lib/languages";

const INPUT =
  "min-h-11 w-full min-w-0 rounded-lg border bg-[var(--surface)] px-3 py-2 text-sm";

export interface LanguageSelectTexts {
  choose: string;
  common: string;
  all: string;
}

export function LanguageSelect({
  id,
  label,
  value,
  onChange,
  texts,
  error,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (code: string) => void;
  texts: LanguageSelectTexts;
  error?: string;
}) {
  const { language } = useLanguage();
  const { common, others } = languageOptions(language);
  const code = value.trim().toLowerCase();
  const known = common.some((o) => o.code === code) || others.some((o) => o.code === code);

  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
        <span aria-hidden="true"> *</span>
      </label>
      <select
        id={id}
        value={code}
        required
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined}
        onChange={(e) => onChange(e.target.value)}
        className={`${INPUT} ${
          error ? "border-[var(--error-foreground)]" : "border-[var(--input-border)]"
        }`}
      >
        <option value="">{texts.choose}</option>
        {code && !known && <option value={code}>{languageLabel(code, language)}</option>}
        <optgroup label={texts.common}>
          {common.map((o) => <option key={o.code} value={o.code}>{o.label}</option>)}
        </optgroup>
        <optgroup label={texts.all}>
          {others.map((o) => <option key={o.code} value={o.code}>{o.label}</option>)}
        </optgroup>
      </select>
      {error && (
        <p id={`${id}-error`} className="text-sm text-[var(--error-foreground)]">
          {error}
        </p>
      )}
    </div>
  );
}
