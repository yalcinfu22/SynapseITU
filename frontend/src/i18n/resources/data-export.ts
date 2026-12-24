// Texts of "Export my data" on the account page in Turkish and English (#140, NFR-16).

export const texts = {
  tr: {
    title: "Verilerimi dışa aktar",
    intro:
      "SynapseITU'nun sizin hakkınızda tuttuğu verileri tek bir zip dosyası olarak indirin: hesabınız, profiliniz, başvurularınız, ilgi istekleriniz, fırsatlarınız ve pano etkinliğiniz. Varsa yüklediğiniz CV ve hazır olan güncel CV özetiniz de arşive eklenir. README.txt dosyası her dosyayı ve henüz dışa aktarılmayan alanları açıklar.",
    keepSafe: "Dosya kişisel verilerinizi içerir. Güvenli bir yerde saklayın.",
    password: "Parolanız",
    passwordHint: "Güvenliğiniz için parolanızı yeniden girin.",
    submit: "Zip dosyasını indir",
    busy: "Hazırlanıyor…",
    done: "Dosyanız indirildi.",
    errors: {
      invalid_password: "Parola kabul edilmedi.",
      required: "Parolanızı girin.",
      not_authenticated: "Oturumunuz sona erdi. Yeniden giriş yapın.",
      unavailable: "Verileriniz şu an dışa aktarılamıyor. Lütfen daha sonra tekrar deneyin.",
      rate_limited: "Verilerinizi az önce dışa aktardınız. Bir dakika sonra tekrar deneyin.",
      too_large: "Verileriniz anında dışa aktarım için çok büyük. Lütfen destek ekibiyle iletişime geçin.",
      general: "Bir şeyler ters gitti. Lütfen tekrar deneyin.",
    },
  },
  en: {
    title: "Export my data",
    intro:
      "Download the data that SynapseITU holds about you as one zip file: your account, profile, applications, interest requests, opportunities and board activity. The archive also includes your uploaded CV and current summary when available. Its README explains each file and the areas that are not exported yet.",
    keepSafe: "The file contains your personal data. Keep it in a safe place.",
    password: "Your password",
    passwordHint: "For your security, enter your password again.",
    submit: "Download the zip file",
    busy: "Preparing…",
    done: "Your file was downloaded.",
    errors: {
      invalid_password: "The password was not accepted.",
      required: "Enter your password.",
      not_authenticated: "Your session has ended. Log in again.",
      unavailable: "Your data cannot be exported now. Please try again later.",
      rate_limited: "You exported your data a moment ago. Try again in a minute.",
      too_large: "Your data is too large for an immediate export. Please contact the support team.",
      general: "Something went wrong. Please try again.",
    },
  },
} as const;
