"use client";

// The requirements of an opportunity as students and owners read them (FR-25, UI-05).
import { StatusBadge, type StatusTone } from "@/components/ui/status-badge";
import { useLanguage, type Language } from "@/i18n/language-provider";
import { texts, type OpportunityTexts } from "@/i18n/resources/opportunities";
import { languageName } from "@/lib/languages";
import { importanceOf, type Importance, type Requirement, type Status } from "@/lib/opportunities";

export const STATUS_TONE: Record<Status, StatusTone> = {
  draft: "neutral",
  open: "success",
  closed: "warning",
  archived: "neutral",
};

const IMPORTANCE_TONE: Record<Importance, StatusTone> = {
  required: "warning",
  preferred: "success",
  optional: "neutral",
};

/** The requirement in words; a language shows its name next to its code: "English (EN) ≥ B2". */
export function requirementText(r: Requirement, t: OpportunityTexts, language: Language): string {
  const v = r.threshold;
  switch (r.rule_type) {
    case "skill":
      return String(v.skill ?? "");
    case "language": {
      const code = String(v.code ?? "");
      const name = languageName(code, language);
      const label = name && name !== code.toLowerCase()
        ? `${name} (${code.toUpperCase()})`
        : code.toUpperCase();
      return `${label} ≥ ${String(v.min ?? "")}`;
    }
    case "degree_level":
      return t.degrees[String(v.min) as keyof OpportunityTexts["degrees"]] ?? String(v.min ?? "");
    case "field_of_study":
      return Array.isArray(v.fields) ? v.fields.join(", ") : "";
    case "grade":
      return `≥ ${String(v.min ?? "")} / ${String(v.scale ?? "")}`;
  }
}

export function RequirementList({ requirements }: { requirements: Requirement[] }) {
  const { language } = useLanguage();
  const t = texts[language];
  if (requirements.length === 0) return <p className="text-sm text-[var(--muted)]">{t.noRequirements}</p>;
  return (
    <ul className="flex flex-col gap-2">
      {requirements.map((r) => {
        const importance = importanceOf(r);
        return (
          <li key={r.id} className="flex flex-wrap items-center gap-2 text-sm">
            <StatusBadge tone={IMPORTANCE_TONE[importance]}>{t.importanceBadges[importance]}</StatusBadge>
            <span className="font-medium">{t.ruleTypes[r.rule_type]}:</span>
            <span className="min-w-0 wrap-break-word">{requirementText(r, t, language)}</span>
          </li>
        );
      })}
    </ul>
  );
}
