// Texts of the knowledge search box (WBS-10.1, UC-14, FR-52; UI-07).

const en = {
  title: "Search past answers",
  label: "Your question",
  placeholder: "For example: Can 2nd-year students apply to the vision lab?",
  search: "Search",
  searching: "Searching…",
  results: "Answers from past posts",
  noAnswer: "No answer found in past posts.",
  askInstead: "Ask it on the board",
  wordsOnly: "The AI search is not available right now; these results match your words only.",
  error: "The search could not be done. Try again.",
  unavailable: "The search is not available yet.",
  tooShort: "Write a question to search for.",
};

type Texts = typeof en;

const tr: Texts = {
  title: "Geçmiş yanıtlarda ara",
  label: "Sorunuz",
  placeholder: "Örneğin: 2. sınıf öğrencileri görüntü işleme laboratuvarına başvurabilir mi?",
  search: "Ara",
  searching: "Aranıyor…",
  results: "Geçmiş gönderilerden yanıtlar",
  noAnswer: "Geçmiş gönderilerde yanıt bulunamadı.",
  askInstead: "Panoda sorun",
  wordsOnly: "Yapay zekâ araması şu an kullanılamıyor; bu sonuçlar yalnızca sözcüklerinizle eşleşiyor.",
  error: "Arama yapılamadı. Tekrar deneyin.",
  unavailable: "Arama henüz kullanılamıyor.",
  tooShort: "Aramak için bir soru yazın.",
};

export const texts = { tr, en };
