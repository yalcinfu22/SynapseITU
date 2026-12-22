// Texts of the term picker (skills and interests from the catalogue).
export const catalogueTexts = {
  tr: {
    add: "Ekle",
    hint: "Yazmaya başlayın ve listeden seçin. Her seferinde bir öğe eklenir.",
    suggestions: (count: number) => `${count} öneri var.`,
    noMatch: "Listede eşleşme yok. «Ekle» ile yazdığınız gibi ekleyebilirsiniz.",
    pending: "Yazdığınızı «Ekle» ile ekleyin ya da alanı boşaltın.",
    added: (name: string) => `${name} eklendi.`,
    removed: (name: string) => `${name} kaldırıldı.`,
    duplicate: (name: string) => `${name} zaten ekli.`,
    remove: (name: string) => `Kaldır: ${name}`,
    chosen: (label: string) => `Eklenenler: ${label}`,
    empty: "Henüz bir şey eklenmedi.",
    unlisted: "listede yok",
    unlistedNote:
      "Listede olmayan öğeler eşleştirme için kaydedilir: ekip bunları listedeki bir adla eşleştirir. O zamana kadar kelime kelime karşılaştırılır.",
    unlistedField:
      "Listede yok. Eşleştirme için kaydedilir: ekip bunu listedeki bir adla eşleştirir. O zamana kadar kelime kelime karşılaştırılır.",
    unavailable: "Öneri listesi şu an alınamıyor. Yazdığınız gibi ekleyebilirsiniz.",
  },
  en: {
    add: "Add",
    hint: "Start to type and pick from the list. One item is added at a time.",
    suggestions: (count: number) =>
      count === 1 ? "1 suggestion." : `${count} suggestions.`,
    noMatch: "No match in the list. “Add” adds it as you typed it.",
    pending: "Add what you typed with “Add”, or clear the field.",
    added: (name: string) => `${name} added.`,
    removed: (name: string) => `${name} removed.`,
    duplicate: (name: string) => `${name} is already added.`,
    remove: (name: string) => `Remove: ${name}`,
    chosen: (label: string) => `Added: ${label}`,
    empty: "Nothing added yet.",
    unlisted: "not in the list",
    unlistedNote:
      "Items that are not in the list are saved for matching: the team matches each one with a name of the list. Until then they are compared word by word.",
    unlistedField:
      "Not in the list. It is saved for matching: the team matches it with a name of the list. Until then it is compared word by word.",
    unavailable: "The suggestion list is not available now. You can add items as you type them.",
  },
} as const;

export type CatalogueTexts = (typeof catalogueTexts)["tr" | "en"];
