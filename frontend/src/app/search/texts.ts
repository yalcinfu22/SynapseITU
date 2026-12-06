// Texts of the search page in Turkish and English (NFR-16, MC-11).
// Follow-up (#46): move them to the text resources of WBS-14.4 when they exist.

export const texts = {
  tr: {
    title: "Fırsat ara",
    keywords: "Anahtar kelimeler",
    institution: "Kurum",
    eligibleOnly: "Yalnızca uygun olduklarım",
    search: "Ara",
    loading: "Aranıyor…",
    empty: "Sonuç yok. Filtreleri genişletmeyi deneyin.",
    error: "Bir şeyler ters gitti. Lütfen daha sonra tekrar deneyin.",
    loginRequired: "Aramak için giriş yapın.",
    profileMissing: "Uygunluğunuzu görmek için önce profilinizi doldurun.",
    completeProfile: "Profilini tamamla",
    deadline: "Son başvuru",
    verdict: {
      eligible: "Uygun",
      not_eligible: "Uygun değil",
      cannot_check: "Kontrol edilemiyor",
    },
    blockers: {
      not_open: "Bu fırsat başvuruya açık değil.",
      deadline_passed: "Başvuru tarihi geçti.",
    },
    reasons: {
      degree_too_low: "Gereken öğrenim düzeyi",
      field_not_accepted: "Kabul edilen bölümler",
      skill_missing: "Gereken beceri",
      language_too_low: "Gereken dil düzeyi",
      grade_too_low: "Gereken en düşük not",
      missing_profile_data: "Profilinizde bu bilgi yok",
      grade_scale_differs: "Notunuz başka bir not ölçeğinde",
      language_missing: "Gereken dil",
      invalid_requirement: "İlandaki bu gereksinim okunamadı",
    },
  },
  en: {
    title: "Search opportunities",
    keywords: "Keywords",
    institution: "Institution",
    eligibleOnly: "Eligible only",
    search: "Search",
    loading: "Searching…",
    empty: "No results. Try fewer filters.",
    error: "Something went wrong. Please try again later.",
    loginRequired: "Log in to search.",
    profileMissing: "Complete your profile to see your eligibility.",
    completeProfile: "Complete your profile",
    deadline: "Deadline",
    verdict: {
      eligible: "Eligible",
      not_eligible: "Not eligible",
      cannot_check: "Cannot be checked",
    },
    blockers: {
      not_open: "This opportunity is not open for applications.",
      deadline_passed: "The application deadline has passed.",
    },
    reasons: {
      degree_too_low: "Required degree level",
      field_not_accepted: "Accepted fields",
      skill_missing: "Required skill",
      language_too_low: "Required language level",
      grade_too_low: "Minimum grade",
      missing_profile_data: "Your profile does not have this data",
      grade_scale_differs: "Your grade uses another scale",
      language_missing: "Required language",
      invalid_requirement: "This requirement in the opportunity cannot be read",
    },
  },
} as const;

// The language switch is part of WBS-14.4. Until then the page uses Turkish.
export const LANG: keyof typeof texts = "tr";
