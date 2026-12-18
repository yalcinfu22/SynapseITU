
"use client";

import {
  useLanguage,
  type Language,
} from "@/i18n/language-provider";
import { commonTexts } from "@/i18n/resources/common";

const OPTIONS = [
  { value: "tr", label: "TR", name: "Türkçe" },
  { value: "en", label: "EN", name: "English" },
] as const;

export function LanguageSwitcher() {
  const { language, setLanguage } = useLanguage();
  const t = commonTexts[language];

  function selectLanguage(value: Language) {
    setLanguage(value);
  }

  return (
    <div
      role="group"
      aria-label={t.language}
      className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] p-1"
    >
      {OPTIONS.map((option) => (
        <button
          key={option.value}
          type="button"
          lang={option.value}
          aria-label={option.name}
          aria-pressed={language === option.value}
          onClick={() => selectLanguage(option.value)}
          className={`min-h-9 min-w-10 rounded-md px-3 py-1 text-sm font-medium transition-colors ${
            language === option.value
              ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
              : "text-[var(--muted)] hover:bg-[var(--surface-hover)]"
          }`}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
