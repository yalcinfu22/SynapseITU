// Texts of the chat page in Turkish and English (NFR-16, MC-11).
// Follow-up (#91): move them to the text resources of WBS-14.4 when they exist.

export const texts = {
  tr: {
    title: "Üniversite asistanı",
    intro: "Fırsatlar, programlar, laboratuvarlar ve pozisyonlar hakkında sorun. Cevaplar yalnızca platformdaki kayıtlara dayanır.",
    question: "Sorunuz",
    placeholder: "Örneğin: Robotik üzerine çalışan bir laboratuvar var mı?",
    send: "Gönder",
    writing: "Asistan yazıyor…",
    newConversation: "Yeni sohbet",
    tryAgain: "Tekrar dene",
    sources: "Kaynaklar",
    you: "Siz",
    assistant: "Asistan",
    errors: {
      ai_unavailable: "Asistan şu anda cevap veremedi. Sorunuz duruyor; tekrar deneyebilirsiniz.",
      loginRequired: "Sohbet etmek için giriş yapın.",
      notVerified: "Asistanı kullanmak için e-posta adresinizi doğrulayın.",
      notConfigured: "Asistan henüz kullanılamıyor.",
      general: "Bir şeyler ters gitti. Lütfen daha sonra tekrar deneyin.",
    },
    outcomes: {
      switch_off: "Asistan şu anda kapalı.",
      limit_reached: "Bu ayki AI kullanım hakkınız doldu.",
      conversation_full: "Bu sohbet en fazla soru sayısına ulaştı. Yeni bir sohbet başlatın.",
    },
  },
  en: {
    title: "University assistant",
    intro: "Ask about opportunities, programs, labs and positions. The answers come only from the records on the platform.",
    question: "Your question",
    placeholder: "For example: Is there a lab that works on robotics?",
    send: "Send",
    writing: "The assistant is writing…",
    newConversation: "New conversation",
    tryAgain: "Try again",
    sources: "Sources",
    you: "You",
    assistant: "Assistant",
    errors: {
      ai_unavailable: "The assistant could not answer. Your question is kept; you can try again.",
      loginRequired: "Log in to chat.",
      notVerified: "Verify your e-mail address to use the assistant.",
      notConfigured: "The assistant is not available yet.",
      general: "Something went wrong. Please try again later.",
    },
    outcomes: {
      switch_off: "The assistant is switched off.",
      limit_reached: "You have used your AI runs for this month.",
      conversation_full: "This conversation has reached its question limit. Start a new conversation.",
    },
  },
};

export const LANG: keyof typeof texts = "tr";
