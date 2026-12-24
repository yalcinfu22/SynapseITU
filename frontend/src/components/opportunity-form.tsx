"use client";

// The owner's opportunity form (FR-25, FR-26; UI-06). It creates a draft or publishes, or edits
// an existing opportunity. On a failed save the input stays as it is (FR-25.4) and each field
// the server names gets its own error (FR-25.2).
import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { OpportunityDetailsFields, detailsDraftOf, detailsInput } from "@/components/opportunity-details-fields";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { FormField } from "@/components/ui/form-field";
import { ErrorState } from "@/components/ui/states";
import { useLanguage } from "@/i18n/language-provider";
import { texts, type OpportunityTexts } from "@/i18n/resources/opportunities";
import { ApiRequestError } from "@/lib/api";
import { languageLabel, languageOptions } from "@/lib/languages";
import {
  CEFR_LEVELS,
  DEGREE_LEVELS,
  IMPORTANCES,
  RULE_TYPES,
  deadlineToApi,
  deadlineToInput,
  emptyRow,
  requirementOf,
  rowOf,
  type Institution,
  type Opportunity,
  type OpportunityInput,
  type RequirementRow,
  type Importance,
  type RuleType,
  withImportance,
} from "@/lib/opportunities";

const INPUT =
  "min-h-11 w-full min-w-0 rounded-lg border bg-[var(--surface)] px-3 py-2 text-sm";

function border(error?: string) {
  return error ? "border-[var(--error-foreground)]" : "border-[var(--input-border)]";
}

interface SelectProps {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  children: ReactNode;
  error?: string;
  required?: boolean;
  hint?: string;
}

function Select({ id, label, value, onChange, children, error, required, hint }: SelectProps) {
  const describedBy = [hint ? `${id}-hint` : "", error ? `${id}-error` : ""].filter(Boolean).join(" ");
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
        {required && <span aria-hidden="true"> *</span>}
      </label>
      <select
        id={id}
        value={value}
        required={required}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy || undefined}
        onChange={(e) => onChange(e.target.value)}
        className={`${INPUT} ${border(error)}`}
      >
        {children}
      </select>
      {hint && (
        <p id={`${id}-hint`} className="text-sm text-[var(--muted)]">
          {hint}
        </p>
      )}
      {error && (
        <p id={`${id}-error`} className="text-sm text-[var(--error-foreground)]">
          {error}
        </p>
      )}
    </div>
  );
}

/** The languages with their names (en — English); a stored code outside the list stays. */
function LanguageSelect({ id, label, value, onChange }: {
  id: string;
  label: string;
  value: string;
  onChange: (code: string) => void;
}) {
  const { language } = useLanguage();
  const t = texts[language];
  const { common, others } = languageOptions(language);
  const code = value.trim().toLowerCase();
  const known = [...common, ...others].some((o) => o.code === code);
  return (
    <Select id={id} label={label} value={code} required onChange={onChange}>
      <option value="">{t.chooseLanguage}</option>
      {code && !known && <option value={code}>{languageLabel(code, language)}</option>}
      <optgroup label={t.commonLanguages}>
        {common.map((o) => <option key={o.code} value={o.code}>{o.label}</option>)}
      </optgroup>
      <optgroup label={t.allLanguages}>
        {others.map((o) => <option key={o.code} value={o.code}>{o.label}</option>)}
      </optgroup>
    </Select>
  );
}

function RowInputs({
  row,
  index,
  t,
  update,
}: {
  row: RequirementRow;
  index: number;
  t: OpportunityTexts;
  update: (change: Partial<RequirementRow>) => void;
}) {
  const id = (name: string) => `requirement-${index}-${name}`;
  switch (row.rule_type) {
    case "skill":
      return (
        <FormField id={id("skill")} label={t.skill} value={row.skill} required
          onChange={(e) => update({ skill: e.target.value })} />
      );
    case "language":
      return (
        <div className="grid gap-3 sm:grid-cols-2">
          <LanguageSelect id={id("language")} label={t.language} value={row.language}
            onChange={(language) => update({ language })} />
          <Select id={id("level")} label={t.level} value={row.level}
            onChange={(level) => update({ level })}>
            {CEFR_LEVELS.map((level) => <option key={level} value={level}>{level}</option>)}
          </Select>
        </div>
      );
    case "degree_level":
      return (
        <Select id={id("degree")} label={t.degree} value={row.degree}
          onChange={(degree) => update({ degree })}>
          {DEGREE_LEVELS.map((d) => <option key={d} value={d}>{t.degrees[d]}</option>)}
        </Select>
      );
    case "field_of_study":
      return (
        <FormField id={id("fields")} label={t.studyFields} value={row.fields} required
          onChange={(e) => update({ fields: e.target.value })} />
      );
    case "grade":
      return (
        <div className="grid gap-3 sm:grid-cols-2">
          <FormField id={id("grade-min")} label={t.gradeMin} type="number" step="0.01" min="0"
            value={row.gradeMin} required onChange={(e) => update({ gradeMin: e.target.value })} />
          <FormField id={id("grade-scale")} label={t.gradeScale} type="number" step="0.01" min="0.01"
            max="100" value={row.gradeScale} required
            onChange={(e) => update({ gradeScale: e.target.value })} />
        </div>
      );
  }
}

export interface OpportunityFormProps {
  institutions: Institution[];
  initial?: Opportunity;
  /** Throws ApiRequestError when the save fails; the form keeps its input and shows errors. */
  onSubmit: (data: OpportunityInput, publish: boolean) => Promise<void>;
  disabled?: boolean;
}

export function OpportunityForm({ institutions, initial, onSubmit, disabled = false }: OpportunityFormProps) {
  const { language } = useLanguage();
  const t = texts[language];
  const editing = initial !== undefined;

  const [title, setTitle] = useState(initial?.title ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [institutionId, setInstitutionId] = useState(initial?.institution_id ?? "");
  const [deadline, setDeadline] = useState(initial ? deadlineToInput(initial.deadline) : "");
  const [rows, setRows] = useState<RequirementRow[]>(() => initial?.requirements.map(rowOf) ?? []);
  const [details, setDetails] = useState(() => detailsDraftOf(initial));
  const [busy, setBusy] = useState<"draft" | "publish" | null>(null);
  const [fieldErrors, setFieldErrors] = useState<readonly string[]>([]);
  const [failure, setFailure] = useState<"invalid" | "general" | null>(null);
  // Which submit button was used: set on click, read on submit (the browser still checks
  // the required fields first).
  const intent = useRef<"draft" | "publish">("draft");

  function fieldError(name: string): string | undefined {
    if (!fieldErrors.includes(name)) return undefined;
    return t.fieldErrors[name] ?? t.invalidField;
  }

  function rowHasError(index: number): boolean {
    return fieldErrors.some((f) => f === `requirements.${index}` || f.startsWith(`requirements.${index}.`));
  }

  function updateRow(key: string, change: Partial<RequirementRow>) {
    setRows((current) => current.map((r) => (r.key === key ? { ...r, ...change } : r)));
  }

  async function submit(publish: boolean) {
    if (busy || disabled) return;
    setBusy(publish ? "publish" : "draft");
    setFailure(null);
    setFieldErrors([]);
    try {
      await onSubmit(
        {
          title,
          description,
          institution_id: institutionId,
          deadline: deadlineToApi(deadline),
          requirements: rows.map(requirementOf),
          ...detailsInput(details),
        },
        publish,
      );
    } catch (err) {
      // The input stays: only the error state changes (FR-25.4).
      if (err instanceof ApiRequestError && err.status === 422) {
        setFieldErrors(err.fields);
        setFailure("invalid");
      } else {
        setFailure("general");
      }
    } finally {
      setBusy(null);
    }
  }

  function onFormSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void submit(intent.current === "publish");
  }

  return (
    <form onSubmit={onFormSubmit} className="flex flex-col gap-5">
      {failure && (
        <ErrorState message={failure === "invalid" ? t.invalid : t.saveError} />
      )}

      <FormField id="opportunity-title" label={t.fields.title} value={title} required maxLength={200}
        disabled={disabled} error={fieldError("title")} onChange={(e) => setTitle(e.target.value)} />

      <div className="flex min-w-0 flex-col gap-1.5">
        <label htmlFor="opportunity-description" className="text-sm font-medium">
          {t.fields.description}
          <span aria-hidden="true"> *</span>
        </label>
        <textarea
          id="opportunity-description"
          value={description}
          required
          rows={6}
          maxLength={10_000}
          disabled={disabled}
          aria-invalid={fieldError("description") ? true : undefined}
          aria-describedby={fieldError("description") ? "opportunity-description-error" : undefined}
          onChange={(e) => setDescription(e.target.value)}
          className={`${INPUT} ${border(fieldError("description"))}`}
        />
        {fieldError("description") && (
          <p id="opportunity-description-error" className="text-sm text-[var(--error-foreground)]">
            {fieldError("description")}
          </p>
        )}
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <Select id="opportunity-institution" label={t.fields.institution} value={institutionId} required
          error={fieldError("institution_id")} onChange={setInstitutionId}>
          <option value="">{institutions.length ? t.fields.chooseInstitution : t.noInstitutions}</option>
          {institutions.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
        </Select>
        <FormField id="opportunity-deadline" label={t.fields.deadline} type="datetime-local" required
          value={deadline} disabled={disabled} error={fieldError("deadline")}
          onChange={(e) => setDeadline(e.target.value)} />
      </div>

      <OpportunityDetailsFields draft={details} onChange={setDetails} t={t} disabled={disabled}
        error={(name) => fieldErrors.some((f) => f === name || f.startsWith(`${name}.`))
          ? t.invalidField : undefined} />

      <fieldset className="flex flex-col gap-3" disabled={disabled}>
        <legend className="mb-2 text-sm font-medium">{t.fields.requirements}</legend>
        {rows.map((row, index) => (
          <Card key={row.key} as="section" aria-label={t.requirement(index + 1)}
            className={rowHasError(index) ? "border-[var(--error-foreground)]" : ""}>
            <div className="flex flex-col gap-3">
              <div className="grid gap-3 sm:grid-cols-2 sm:items-start">
                <Select id={`requirement-${index}-type`} label={t.ruleType} value={row.rule_type}
                  onChange={(value) => updateRow(row.key, { rule_type: value as RuleType })}>
                  {RULE_TYPES.map((r) => <option key={r} value={r}>{t.ruleTypes[r]}</option>)}
                </Select>
                <Select id={`requirement-${index}-importance`} label={t.importance}
                  value={row.importance} hint={t.importanceHints[row.importance]}
                  onChange={(value) =>
                    setRows((current) => current.map((r) =>
                      r.key === row.key ? withImportance(r, value as Importance) : r))}>
                  {IMPORTANCES.map((i) => <option key={i} value={i}>{t.importances[i]}</option>)}
                </Select>
              </div>
              <RowInputs row={row} index={index} t={t} update={(change) => updateRow(row.key, change)} />
              {rowHasError(index) && (
                <p role="alert" className="text-sm text-[var(--error-foreground)]">{t.requirementError}</p>
              )}
              <div>
                <Button variant="secondary" onClick={() => setRows((r) => r.filter((x) => x.key !== row.key))}>
                  {t.removeRequirement}
                </Button>
              </div>
            </div>
          </Card>
        ))}
        <div>
          <Button variant="secondary" onClick={() => setRows((r) => [...r, emptyRow()])}>
            {t.addRequirement}
          </Button>
        </div>
      </fieldset>

      <div className="flex flex-wrap gap-3">
        {editing ? (
          <Button type="submit" busy={busy !== null} disabled={disabled}
            onClick={() => { intent.current = "draft"; }}>
            {busy ? t.saving : t.saveChanges}
          </Button>
        ) : (
          <>
            <Button type="submit" busy={busy === "publish"} disabled={busy !== null}
              onClick={() => { intent.current = "publish"; }}>
              {t.publish}
            </Button>
            <Button type="submit" variant="secondary" busy={busy === "draft"}
              disabled={busy !== null} onClick={() => { intent.current = "draft"; }}>
              {t.saveDraft}
            </Button>
          </>
        )}
      </div>
    </form>
  );
}
