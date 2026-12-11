import type { Language } from "@/i18n/language-provider";

interface DiscoveryTexts {
  title: string;
  introduction: string;
  searchSummary: string;
  searchInterests: string;
  loading: string;
  unavailable: string;
  retry: string;
  openProfile: string;
  noSummary: string;
  noInterests: string;
  empty: string;
  degradedEmpty: string;
  degraded: string;
  results: string;
  deadline: string;
  mode: {
    similarity: string;
    full_text: string;
  };
  status: {
    open: string;
    closed: string;
    archived: string;
  };
}

export const discoveryTexts = {
  en: {
    title: "Also interesting",
    introduction:
      "Explore previously published opportunities using your CV summary or interests. A match does not establish eligibility.",
    searchSummary: "Search with CV summary",
    searchInterests: "Discover by interests",
    loading: "Searching discovery opportunities\u2026",
    unavailable: "Discovery is temporarily unavailable.",
    retry: "Retry discovery",
    openProfile: "Open profile",
    noSummary: "No ready CV summary is available.",
    noInterests: "Add interests to your profile first.",
    empty: "No matching opportunities found.",
    degradedEmpty: "No matches in the searched opportunities.",
    degraded: "Some opportunities could not be searched safely.",
    results: "Discovery results:",
    deadline: "Deadline",
    mode: {
      similarity: "Semantic matching",
      full_text: "Keyword matching",
    },
    status: {
      open: "Open",
      closed: "Closed",
      archived: "Archived",
    },
  },
  tr: {
    title: "\u0130lginizi \u00e7ekebilecek di\u011fer f\u0131rsatlar",
    introduction:
      "CV \u00f6zetiniz veya ilgi alanlar\u0131n\u0131z ile daha \u00f6nce yay\u0131mlanm\u0131\u015f f\u0131rsatlar\u0131 ke\u015ffedin. E\u015fle\u015fme, ba\u015fvuruya uygun oldu\u011funuz anlam\u0131na gelmez.",
    searchSummary: "CV \u00f6zeti ile ara",
    searchInterests: "\u0130lgi alanlar\u0131na g\u00f6re ke\u015ffet",
    loading: "F\u0131rsatlar aran\u0131yor\u2026",
    unavailable: "Ke\u015fif ge\u00e7ici olarak kullan\u0131lam\u0131yor.",
    retry: "Ke\u015ffi tekrar dene",
    openProfile: "Profili a\u00e7",
    noSummary: "Haz\u0131r bir CV \u00f6zeti bulunmuyor.",
    noInterests: "\u00d6nce profilinize ilgi alanlar\u0131 ekleyin.",
    empty: "E\u015fle\u015fen f\u0131rsat bulunamad\u0131.",
    degradedEmpty: "Aranabilen f\u0131rsatlarda e\u015fle\u015fme bulunamad\u0131.",
    degraded: "Baz\u0131 f\u0131rsatlar g\u00fcvenli bir \u015fekilde aranamad\u0131.",
    results: "Ke\u015fif sonu\u00e7lar\u0131:",
    deadline: "Son ba\u015fvuru tarihi",
    mode: {
      similarity: "Anlamsal e\u015fle\u015ftirme",
      full_text: "Anahtar kelime e\u015fle\u015ftirmesi",
    },
    status: {
      open: "A\u00e7\u0131k",
      closed: "Kapal\u0131",
      archived: "Ar\u015fivlenmi\u015f",
    },
  },
} as const satisfies Record<Language, DiscoveryTexts>;
