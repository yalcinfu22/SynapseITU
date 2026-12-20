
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
      className="inline-flex items-center rounded-full border border-gold/60 p-0.5"
    >
      {OPTIONS.map((option) => (
        <button
          key={option.value}
          type="button"
          lang={option.value}
          aria-label={`${option.label} ${option.name}`}
          aria-pressed={language === option.value}
          onClick={() => selectLanguage(option.value)}
          className={`min-h-9 min-w-10 rounded-full px-3 py-1 text-xs font-semibold tracking-wide transition-colors ${
            language === option.value
              ? "bg-gold text-navy"
              : "text-nav hover:text-white"
          }`}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
