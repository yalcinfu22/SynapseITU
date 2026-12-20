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
    loading: "Searching discovery opportunities…",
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
    title: "İlginizi çekebilecek diğer fırsatlar",
    introduction:
      "CV özetiniz veya ilgi alanlarınız ile daha önce yayımlanmış fırsatları keşfedin. Eşleşme, başvuruya uygun olduğunuz anlamına gelmez.",
    searchSummary: "CV özeti ile ara",
    searchInterests: "İlgi alanlarına göre keşfet",
    loading: "Fırsatlar aranıyor…",
    unavailable: "Keşif geçici olarak kullanılamıyor.",
    retry: "Keşfi tekrar dene",
    openProfile: "Profili aç",
    noSummary: "Hazır bir CV özeti bulunmuyor.",
    noInterests: "Önce profilinize ilgi alanları ekleyin.",
    empty: "Eşleşen fırsat bulunamadı.",
    degradedEmpty: "Aranabilen fırsatlarda eşleşme bulunamadı.",
    degraded: "Bazı fırsatlar güvenli bir şekilde aranamadı.",
    results: "Keşif sonuçları:",
    deadline: "Son başvuru tarihi",
    mode: {
      similarity: "Anlamsal eşleştirme",
      full_text: "Anahtar kelime eşleştirmesi",
    },
    status: {
      open: "Açık",
      closed: "Kapalı",
      archived: "Arşivlenmiş",
    },
  },
} as const satisfies Record<Language, DiscoveryTexts>;
