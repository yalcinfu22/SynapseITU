import type { Category, NotificationKind } from "@/lib/notifications";

export const english = {
  inbox: "Notifications", preferences: "Notification preferences", signIn: "Sign in to see your notifications.",
  login: "Sign in", loading: "Loading…", empty: "No notifications on this page.",
  loadError: "Could not load notifications.", retry: "Reload", unread: "Unread", read: "Read",
  markRead: "Mark as read", first: "First page", next: "Next page", language: "Language",
  enabled: "On", disabled: "Off", save: "Save preference", saved: "Preference saved.",
  unavailable: "The update could not be confirmed. Reload before trying again.",
  preferenceIntro: "Choose which categories appear in your in-app inbox.",
  unknown: "Notification",
  count: (count: number) => `${count} unread notifications`,
  kinds: {
    application_status: "An application status changed.",
    answer: "Someone answered your question.",
    interest_sent: "You received an interest request.",
    interest_accepted: "Your interest request was accepted.",
    interest_declined: "Your interest request was declined.",
    interest_withdrawn: "An interest request was withdrawn.",
    deadline: "An opportunity deadline is approaching.",
    post_hidden: "A moderator hid your post.",
    user_warned: "A moderator issued a warning.",
    question_boost: "You received a question boost payout.",
  } satisfies Record<NotificationKind, string>,
  categories: {
    application_status: "Application status", answers: "Answers to your questions",
    interest_requests: "Interest requests", deadlines: "Approaching deadlines",
    moderation_outcomes: "Moderation outcomes", question_boosts: "Question boost payouts",
  } satisfies Record<Category, string>,
};

export const turkish: typeof english = {
  inbox: "Bildirimler", preferences: "Bildirim tercihleri", signIn: "Bildirimlerinizi görmek için giriş yapın.",
  login: "Giriş yap", loading: "Yükleniyor…", empty: "Bu sayfada bildirim yok.",
  loadError: "Bildirimler yüklenemedi.", retry: "Yenile", unread: "Okunmadı", read: "Okundu",
  markRead: "Okundu olarak işaretle", first: "İlk sayfa", next: "Sonraki sayfa", language: "Dil",
  enabled: "Açık", disabled: "Kapalı", save: "Tercihi kaydet", saved: "Tercih kaydedildi.",
  unavailable: "Güncelleme doğrulanamadı. Tekrar denemeden önce sayfayı yenileyin.",
  preferenceIntro: "Uygulama içi gelen kutunuzda gösterilecek bildirim türlerini seçin.",
  unknown: "Bildirim",
  count: count => `${count} okunmamış bildirim`,
  kinds: {
    application_status: "Bir başvurunun durumu değişti.",
    answer: "Sorunuza yanıt verildi.",
    interest_sent: "Yeni bir ilgi isteği aldınız.",
    interest_accepted: "İlgi isteğiniz kabul edildi.",
    interest_declined: "İlgi isteğiniz reddedildi.",
    interest_withdrawn: "Bir ilgi isteği geri çekildi.",
    deadline: "Bir fırsatın son başvuru tarihi yaklaşıyor.",
    post_hidden: "Bir moderatör gönderinizi gizledi.",
    user_warned: "Bir moderatör uyarı verdi.",
    question_boost: "Soru desteğinden kredi kazandınız.",
  },
  categories: {
    application_status: "Başvuru durumu", answers: "Sorularınıza verilen yanıtlar",
    interest_requests: "İlgi istekleri", deadlines: "Yaklaşan son başvuru tarihleri",
    moderation_outcomes: "Moderasyon sonuçları", question_boosts: "Soru desteği ödemeleri",
  },
};
