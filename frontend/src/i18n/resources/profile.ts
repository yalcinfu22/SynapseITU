import { ApiRequestError } from "@/lib/api";
import type { Language } from "@/i18n/language-provider";

const en = {
  title: "My profile",
  intro: "Manage your academic profile and private CV.",

  loading: "Loading your profile…",
  retry: "Try again",
  refresh: "Refresh CV information",
  save: "Save section",
  saved: "Section saved.",
  saving: "Saving…",
  invalidField: "Check this field.",
  invalidSection: "Check the highlighted fields. Your changes have not been saved.",

  completeness: "Profile completeness",
  completedSections: "sections completed",
  rewardQualified: "Your saved profile meets the reward criteria.",
  rewardHint:
    "Complete at least four sections, including education and skills, to qualify for the initial profile reward.",

  education: "Education",
  educationEntry: "Education entry",
  addEducation: "Add education",
  institution: "Institution",
  degreeLevel: "Degree level",
  field: "Field of study",
  startDate: "Start date",
  endDate: "End date (optional)",
  grade: "Grade (optional)",
  gradeScale: "Grade scale (optional)",
  ongoing: "Leave the end date empty if you are still studying.",
  gradeHint: "Provide both grade and grading scale, or leave both empty.",

  degrees: {
    bachelor_student: "Bachelor's student",
    bachelor: "Bachelor's graduate",
    master_student: "Master's student",
    master: "Master's graduate",
    phd_student: "PhD student",
    phd: "PhD graduate",
  },

  skills: "Skills",
  languages: "Languages",
  languagesHint:
    "Opportunities with a language requirement check these levels (CEFR: A1 beginner to C2 mastery).",
  languageEntry: "Language",
  language: "Language",
  languageLevel: "Level",
  chooseLanguage: "Choose a language",
  commonLanguages: "Common languages",
  allLanguages: "All languages",
  addLanguage: "Add language",
  interests: "Interests",
  projects: "Projects",
  project: "Project",
  projectTitle: "Project title",
  projectDescription: "Project description",
  addProject: "Add project",

  preferences: "Preferences",
  locations: "Preferred locations",
  opportunityTypes: "Preferred opportunity types",
  addSkill: "Add skill",
  addInterest: "Add interest",
  addLocation: "Add location",
  addOpportunityType: "Add opportunity type",
  workTime: "Preferred working time",
  workTimeAny: "No preference",
  workTimes: { full_time: "Full-time", part_time: "Part-time", flexible: "Flexible" },
  workTimeHint: "The search marks the opportunities that fit it.",
  remove: "Remove",

  cv: "Private CV",
  cvIntro: "Your original PDF is stored privately.",
  cvLoading: "Loading private CV information…",
  noCv: "You have not uploaded a CV.",
  currentCv: "Current CV",
  uploadedAt: "Uploaded",
  fileSize: "File size",

  consent: "CV processing consent",
  consentIntro:
    "Review this disclosure before uploading. Processing may include extracting PDF text and generating a CV summary. An AI model on this system makes lists of your skills and interests and writes a short paragraph from your CV. The CV summary is used to match you with opportunities. An external matching model receives only the two lists, never the paragraph.",
  externalServices: "External services receiving CV data",
  localOnly: "The configured policy declares no external recipients.",
  consentVersion: "Processing policy version",
  accepted: "I consent to the disclosed CV processing.",
  oldConsent:
    "This CV was uploaded under a different processing policy. Upload it again with the current consent to enable compatible processing.",

  selectFile: "Select PDF",
  fileHint: "PDF files only, maximum 10 MB.",
  upload: "Upload CV",
  replace: "Replace CV",
  uploading: "Processing PDF…",
  uploaded: "Your CV was uploaded successfully.",
  replacementHint:
    "A successful replacement retires the previous CV and its summary. A failed replacement preserves your existing CV.",

  delete: "Delete CV",
  deleting: "Deleting CV…",
  deleteTitle: "Delete your private CV?",
  deleteMessage:
    "The current CV and summary will become unavailable. Private file cleanup will follow. This cannot be undone.",
  deleted: "CV removed. Private file cleanup is scheduled.",

  summary: "CV summary",
  pending: "Summary pending",
  pendingHint:
    "The summary is not available yet. Processing may be waiting, disabled or retrying. Refresh to check again.",
  summaryUnavailable: "Summary unavailable",
  unsupportedSummaryHint:
    "Your CV is still stored securely, but no unambiguous supported skills or interests could be extracted. Replace it with a CV containing clear Skills and Interests lists of your own qualifications.",
  exhaustedSummaryHint:
    "Automatic summary attempts have ended. Your CV is still stored securely. Try replacing your CV later, or contact support if the problem continues.",
  ready: "Summary ready",
  noSummary: "No CV summary is available.",
  emptySkills: "No skills were identified.",
  emptyInterests: "No interests were identified.",
  aiGenerated: "AI-generated",
  aiGeneratedHint:
    "An AI model wrote this part from your CV. It is used to match you with opportunities.",
  highlights: "Summary of your CV",
  inferredInterests: "Interests that your CV shows",

  errors: {
    loginRequired: "Sign in to manage your profile.",
    notVerified: "Verify your email address to manage your profile.",
    forbidden: "Only active, verified students can manage student profiles.",
    accountChanged: "Your account session changed. Reopen this page.",
    unavailable: "This service is temporarily unavailable. Please try again.",
    invalidProfile: "Some profile fields are invalid.",
    invalidUpload: "Select a valid PDF and complete the consent fields.",
    tooLarge: "The PDF must not exceed 10 MB.",
    emptyFile: "Select a non-empty PDF.",
    consentRequired: "Explicit consent is required before uploading.",
    consentOutdated: "The consent policy changed. Refresh and review it again.",
    invalidPdf: "The file could not be read as a valid PDF.",
    encryptedPdf: "Password-protected PDFs are not supported.",
    noText: "The PDF must contain extractable text.",
    tooManyPages: "The PDF exceeds the 20-page limit.",
    textTooLarge: "The PDF contains too much extractable text.",
    busy: "CV processing is busy. Please try again.",
    expired: "The upload expired. Please try again.",
    general: "Something went wrong. Please try again.",
  },
};

export type ProfileTexts = typeof en;
export type ErrorKey = keyof ProfileTexts["errors"];

const tr: ProfileTexts = {
  title: "Profilim",
  intro: "Akademik profilinizi ve özel CV'nizi yönetin.",

  loading: "Profiliniz yükleniyor…",
  retry: "Tekrar dene",
  refresh: "CV bilgilerini yenile",
  save: "Bölümü kaydet",
  saved: "Bölüm kaydedildi.",
  saving: "Kaydediliyor…",
  invalidField: "Bu alanı kontrol edin.",
  invalidSection:
    "İşaretlenen alanları kontrol edin. Değişiklikleriniz kaydedilmedi.",

  completeness: "Profil tamamlanma durumu",
  completedSections: "bölüm tamamlandı",
  rewardQualified: "Kaydedilen profiliniz ödül koşullarını karşılıyor.",
  rewardHint:
    "İlk profil ödülüne hak kazanmak için eğitim ve beceriler dahil en az dört bölümü tamamlayın.",

  education: "Eğitim",
  educationEntry: "Eğitim kaydı",
  addEducation: "Eğitim ekle",
  institution: "Kurum",
  degreeLevel: "Eğitim düzeyi",
  field: "Öğrenim alanı",
  startDate: "Başlangıç tarihi",
  endDate: "Bitiş tarihi (isteğe bağlı)",
  grade: "Not ortalaması (isteğe bağlı)",
  gradeScale: "Not ölçeği (isteğe bağlı)",
  ongoing: "Eğitiminiz devam ediyorsa bitiş tarihini boş bırakın.",
  gradeHint: "Not ve not ölçeğini birlikte girin veya ikisini de boş bırakın.",

  degrees: {
    bachelor_student: "Lisans öğrencisi",
    bachelor: "Lisans mezunu",
    master_student: "Yüksek lisans öğrencisi",
    master: "Yüksek lisans mezunu",
    phd_student: "Doktora öğrencisi",
    phd: "Doktora mezunu",
  },

  skills: "Beceriler",
  languages: "Diller",
  languagesHint:
    "Dil gereksinimi olan fırsatlar bu seviyelere bakar (CEFR: A1 başlangıçtan C2 ustalığa).",
  languageEntry: "Dil",
  language: "Dil",
  languageLevel: "Seviye",
  chooseLanguage: "Bir dil seçin",
  commonLanguages: "Sık kullanılan diller",
  allLanguages: "Tüm diller",
  addLanguage: "Dil ekle",
  interests: "İlgi alanları",
  projects: "Projeler",
  project: "Proje",
  projectTitle: "Proje adı",
  projectDescription: "Proje açıklaması",
  addProject: "Proje ekle",

  preferences: "Tercihler",
  locations: "Tercih edilen konumlar",
  opportunityTypes: "Tercih edilen fırsat türleri",
  addSkill: "Beceri ekle",
  addInterest: "İlgi alanı ekle",
  addLocation: "Konum ekle",
  addOpportunityType: "Fırsat türü ekle",
  workTime: "Tercih edilen çalışma süresi",
  workTimeAny: "Tercih yok",
  workTimes: { full_time: "Tam zamanlı", part_time: "Yarı zamanlı", flexible: "Esnek" },
  workTimeHint: "Arama, buna uyan fırsatları işaretler.",
  remove: "Kaldır",

  cv: "Özel CV",
  cvIntro: "Orijinal PDF dosyanız özel olarak saklanır.",
  cvLoading: "Özel CV bilgileri yükleniyor…",
  noCv: "Henüz bir CV yüklemediniz.",
  currentCv: "Mevcut CV",
  uploadedAt: "Yükleme tarihi",
  fileSize: "Dosya boyutu",

  consent: "CV işleme onayı",
  consentIntro:
    "Yükleme öncesinde bu bilgilendirmeyi inceleyin. İşleme, PDF metninin çıkarılmasını ve CV özeti oluşturulmasını içerebilir. Bu sistemdeki bir yapay zekâ modeli, CV’nizden beceri ve ilgi alanı listeleri çıkarır ve kısa bir paragraf yazar. CV özeti, sizi fırsatlarla eşleştirmek için kullanılır. Harici bir eşleştirme modeli yalnızca iki listeyi alır, paragrafı almaz.",
  externalServices: "CV verilerini alan harici hizmetler",
  localOnly:
    "Yapılandırılan politika herhangi bir harici veri alıcısı belirtmiyor.",
  consentVersion: "İşleme politikası sürümü",
  accepted: "Açıklanan CV işleme işlemlerine onay veriyorum.",
  oldConsent:
    "Bu CV farklı bir işleme politikası altında yüklendi. Uyumlu işleme için güncel onayla yeniden yükleyin.",

  selectFile: "PDF seç",
  fileHint: "Yalnızca PDF, en fazla 10 MB.",
  upload: "CV yükle",
  replace: "CV'yi değiştir",
  uploading: "PDF işleniyor…",
  uploaded: "CV'niz başarıyla yüklendi.",
  replacementHint:
    "Başarılı değişiklik önceki CV'yi ve özetini kaldırır. Başarısız bir değişiklik mevcut CV'nizi korur.",

  delete: "CV'yi sil",
  deleting: "CV siliniyor…",
  deleteTitle: "Özel CV'niz silinsin mi?",
  deleteMessage:
    "Mevcut CV ve özeti erişilemez olacaktır. Özel dosya daha sonra temizlenecektir. Bu işlem geri alınamaz.",
  deleted: "CV kaldırıldı. Özel dosyanın temizlenmesi planlandı.",

  summary: "CV özeti",
  pending: "Özet bekleniyor",
  pendingHint:
    "Özet henüz hazır değil. İşleme bekliyor, devre dışı veya yeniden deneniyor olabilir. Durumu kontrol etmek için yenileyin.",
  summaryUnavailable: "Özet oluşturulamadı",
  unsupportedSummaryHint:
    "CV’niz güvenli şekilde saklanıyor, ancak açık ve desteklenen beceri veya ilgi alanları çıkarılamadı. Kendi niteliklerinizi açık Beceri ve İlgi Alanları listeleriyle belirten bir CV yükleyin.",
  exhaustedSummaryHint:
    "Otomatik özet denemeleri sona erdi. CV’niz güvenli şekilde saklanıyor. Daha sonra CV’nizi yeniden yükleyin veya sorun devam ederse destekle iletişime geçin.",
  ready: "Özet hazır",
  noSummary: "Kullanılabilir CV özeti bulunmuyor.",
  emptySkills: "Herhangi bir beceri belirlenmedi.",
  emptyInterests: "Herhangi bir ilgi alanı belirlenmedi.",
  aiGenerated: "AI ile oluşturuldu",
  aiGeneratedHint:
    "Bu bölümü bir yapay zekâ modeli CV’nizden yazdı. Sizi fırsatlarla eşleştirmek için kullanılır.",
  highlights: "CV’nizin özeti",
  inferredInterests: "CV’nizin gösterdiği ilgi alanları",

  errors: {
    loginRequired: "Profilinizi yönetmek için giriş yapın.",
    notVerified:
      "Profilinizi yönetmek için e-posta adresinizi doğrulayın.",
    forbidden:
      "Yalnızca aktif ve doğrulanmış öğrenciler öğrenci profillerini yönetebilir.",
    accountChanged:
      "Hesap oturumunuz değişti. Bu sayfayı yeniden açın.",
    unavailable:
      "Bu hizmet geçici olarak kullanılamıyor. Lütfen tekrar deneyin.",
    invalidProfile: "Bazı profil alanları geçersiz.",
    invalidUpload:
      "Geçerli bir PDF seçin ve onay alanlarını tamamlayın.",
    tooLarge: "PDF dosyası 10 MB'ı aşmamalıdır.",
    emptyFile: "Boş olmayan bir PDF seçin.",
    consentRequired: "Yükleme öncesinde açık onay gereklidir.",
    consentOutdated:
      "Onay politikası değişti. Yenileyin ve tekrar inceleyin.",
    invalidPdf: "Dosya geçerli bir PDF olarak okunamadı.",
    encryptedPdf: "Parola korumalı PDF dosyaları desteklenmiyor.",
    noText: "PDF, çıkarılabilir metin içermelidir.",
    tooManyPages: "PDF, 20 sayfa sınırını aşıyor.",
    textTooLarge: "PDF çok fazla çıkarılabilir metin içeriyor.",
    busy: "CV işleme kapasitesi dolu. Lütfen tekrar deneyin.",
    expired: "Yükleme süresi doldu. Lütfen tekrar deneyin.",
    general: "Bir hata oluştu. Lütfen tekrar deneyin.",
  },
};

export const profileTexts: Record<Language, ProfileTexts> = {
  en,
  tr,
};

export function profileErrorKey(error: unknown): ErrorKey {
  if (!(error instanceof ApiRequestError)) {
    return "general";
  }

  if (error.status === 401) {
    return "loginRequired";
  }

  const codes: Record<string, ErrorKey> = {
    not_verified: "notVerified",
    forbidden: "forbidden",
    account_suspended: "forbidden",
    validation_failed: "invalidProfile",
    invalid_cv_upload: "invalidUpload",
    pdf_too_large: "tooLarge",
    cv_request_too_large: "tooLarge",
    cv_consent_required: "consentRequired",
    cv_consent_outdated: "consentOutdated",
    invalid_pdf: "invalidPdf",
    encrypted_pdf: "encryptedPdf",
    pdf_no_text: "noText",
    pdf_too_many_pages: "tooManyPages",
    pdf_text_too_large: "textTooLarge",
    cv_upload_busy: "busy",
    cv_upload_expired: "expired",
  };

  if (codes[error.code]) {
    return codes[error.code];
  }

  if (error.status === 403) return "forbidden";
  if (error.status === 413) return "tooLarge";
  if (error.status === 503) return "unavailable";

  return "general";
}
