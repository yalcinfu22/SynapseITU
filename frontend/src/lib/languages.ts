// Languages for the requirement form and the student profile: ISO 639-1 codes, the vocabulary
// of the language requirement (opportunities/requirements.py), shown with their names in the
// language of the page. The names come from the browser (Intl.DisplayNames), not from a list
// of our own.
import type { Language } from "@/i18n/language-provider";

/** Every ISO 639-1 code. */
export const LANGUAGE_CODES = [
  "aa", "ab", "ae", "af", "ak", "am", "an", "ar", "as", "av", "ay", "az", "ba", "be", "bg", "bi",
  "bm", "bn", "bo", "br", "bs", "ca", "ce", "ch", "co", "cr", "cs", "cu", "cv", "cy", "da", "de",
  "dv", "dz", "ee", "el", "en", "eo", "es", "et", "eu", "fa", "ff", "fi", "fj", "fo", "fr", "fy",
  "ga", "gd", "gl", "gn", "gu", "gv", "ha", "he", "hi", "ho", "hr", "ht", "hu", "hy", "hz", "ia",
  "id", "ie", "ig", "ii", "ik", "io", "is", "it", "iu", "ja", "jv", "ka", "kg", "ki", "kj", "kk",
  "kl", "km", "kn", "ko", "kr", "ks", "ku", "kv", "kw", "ky", "la", "lb", "lg", "li", "ln", "lo",
  "lt", "lu", "lv", "mg", "mh", "mi", "mk", "ml", "mn", "mr", "ms", "mt", "my", "na", "nb", "nd",
  "ne", "ng", "nl", "nn", "no", "nr", "nv", "ny", "oc", "oj", "om", "or", "os", "pa", "pi", "pl",
  "ps", "pt", "qu", "rm", "rn", "ro", "ru", "rw", "sa", "sc", "sd", "se", "sg", "si", "sk", "sl",
  "sm", "sn", "so", "sq", "sr", "ss", "st", "su", "sv", "sw", "ta", "te", "tg", "th", "ti", "tk",
  "tl", "tn", "to", "tr", "ts", "tt", "tw", "ty", "ug", "uk", "ur", "uz", "ve", "vi", "vo", "wa",
  "wo", "xh", "yi", "yo", "za", "zh", "zu",
] as const;

/** Listed first, because most opportunities ask for one of them. */
export const COMMON_LANGUAGE_CODES = ["tr", "en", "de", "fr", "es", "ar", "ru", "zh"] as const;

// One formatter and one option list per page language: a form renders them often.
const displayNames = new Map<Language, Intl.DisplayNames>();
const optionLists = new Map<Language, { common: LanguageOption[]; others: LanguageOption[] }>();

/** The name of the language with this code, in the page language; the code when unknown. */
export function languageName(code: string, language: Language): string {
  const normalized = code.trim().toLowerCase();
  if (!normalized) return "";
  try {
    let names = displayNames.get(language);
    if (!names) {
      names = new Intl.DisplayNames([language], { type: "language" });
      displayNames.set(language, names);
    }
    return names.of(normalized) ?? normalized;
  } catch {
    // An invalid code (for example "e1" in old data) has no name.
    return normalized;
  }
}

/** "en — English": the code the backend stores and the name the user reads. */
export function languageLabel(code: string, language: Language): string {
  const normalized = code.trim().toLowerCase();
  const name = languageName(normalized, language);
  return name && name !== normalized ? `${normalized} — ${name}` : normalized;
}

export interface LanguageOption {
  code: string;
  label: string;
}

/** The common languages, then all the others sorted by their name in the page language. */
export function languageOptions(language: Language): {
  common: LanguageOption[];
  others: LanguageOption[];
} {
  const cached = optionLists.get(language);
  if (cached) return cached;
  const option = (code: string) => ({ code, label: languageLabel(code, language) });
  const common = new Set<string>(COMMON_LANGUAGE_CODES);
  const others = LANGUAGE_CODES.filter((code) => !common.has(code))
    .map((code) => ({ code, name: languageName(code, language) }))
    .sort((a, b) => a.name.localeCompare(b.name, language))
    .map(({ code }) => option(code));
  const lists = { common: COMMON_LANGUAGE_CODES.map(option), others };
  optionLists.set(language, lists);
  return lists;
}
