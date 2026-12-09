// Texts of the "Most fitting for me" page in Turkish and English (NFR-16, MC-11).
// Follow-up (#51): move them to the text resources of WBS-14.4 when they exist.

export const texts = {
  tr: {
    title: "Bana en uygunlar",
    loading: "Fırsatlarınız sıralanıyor…",
    error: "Bir şeyler ters gitti. Lütfen tekrar deneyin.",
    requestAlreadyClaimed: "Bu arama zaten başlatıldı.",
    loginRequired: "Bu sayfayı görmek için giriş yapın.",
    notVerified: "Yapay zekâ aramasını kullanmak için e-posta adresinizi doğrulayın.",
    forbidden: "Bu sayfa yalnızca öğrenciler içindir.",
    profileMissing: "Önce profilinizi doldurun.",
    completeProfile: "Profilini tamamla",
    runAgain: "Yeniden çalıştır",
    ranAt: "Çalıştırma zamanı",
    addCv: "CV yükle",
    openSearch: "Filtreli aramaya git",
    missingPlus: "Eksik ek nitelikler",
    fallbackNotice: "Yapay zekâ sıralaması şu an kullanılamıyor. Sonuçlar daha basit bir yöntemle sıralandı.",
    modeNote: {
      similarity: "CV özetinize benzerliğe göre sıralandı.",
      full_text: "CV özetinizdeki kelimelere göre sıralandı.",
    },
    status: {
      not_met: "eksik",
      cannot_check: "profilinizde yok",
    },
    outcomes: {
      switch_off: "Yapay zekâ araması şu an kapalı.",
      no_cv_summary: "Yapay zekâ araması CV özetinizi kullanır. Önce CV'nizi yükleyin.",
      limit_reached: "Bu ayki yapay zekâ çalıştırma hakkınız bitti.",
      empty_pool: "Henüz uygun olduğunuz açık bir fırsat yok.",
    },
  },
  en: {
    title: "Most fitting for me",
    loading: "Ranking your opportunities…",
    error: "Something went wrong. Please try again.",
    requestAlreadyClaimed: "This search request has already started.",
    loginRequired: "Log in to see this page.",
    notVerified: "Verify your e-mail address to use the AI search.",
    forbidden: "This page is for students only.",
    profileMissing: "Complete your profile first.",
    completeProfile: "Complete your profile",
    runAgain: "Run again",
    ranAt: "Run time",
    addCv: "Upload your CV",
    openSearch: "Go to the filtered search",
    missingPlus: "Missing plus qualifications",
    fallbackNotice: "The AI ranking is not available now. A simpler method ranked the results.",
    modeNote: {
      similarity: "Ranked by similarity to your CV summary.",
      full_text: "Ranked by the words of your CV summary.",
    },
    status: {
      not_met: "missing",
      cannot_check: "not in your profile",
    },
    outcomes: {
      switch_off: "The AI search is switched off now.",
      no_cv_summary: "The AI search uses your CV summary. Upload your CV first.",
      limit_reached: "You used all AI runs of this month.",
      empty_pool: "You are not eligible for any open opportunity yet.",
    },
  },
} as const;
