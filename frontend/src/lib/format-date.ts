import type { Language } from "@/i18n/language-provider";

const LOCALES: Record<Language, string> = { tr: "tr-TR", en: "en-GB" };

/**
 * A date of the API in the selected language, for example "31 Aralık 2026".
 * A calendar date ("YYYY-MM-DD") is shown as that day in every time zone; a time
 * stamp is shown as the local day. Text that is not a valid date stays as it is.
 */
export function formatDate(value: string, language: Language): string {
  const day = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  const options: Intl.DateTimeFormatOptions = {
    day: "numeric",
    month: "long",
    year: "numeric",
  };

  if (day) {
    const [year, month, date] = day.slice(1).map(Number);
    const at = new Date(Date.UTC(year, month - 1, date));
    if (at.getUTCMonth() !== month - 1 || at.getUTCDate() !== date) return value;
    return at.toLocaleDateString(LOCALES[language], { ...options, timeZone: "UTC" });
  }

  const at = new Date(value);
  return Number.isNaN(at.getTime())
    ? value
    : at.toLocaleDateString(LOCALES[language], options);
}

/** A time stamp of the API as a local date and time, for example "15 Şubat 2027 17:00". */
export function formatDateTime(value: string, language: Language): string {
  const at = new Date(value);
  if (Number.isNaN(at.getTime())) return value;
  return at.toLocaleString(LOCALES[language], {
    day: "numeric",
    month: "long",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}
