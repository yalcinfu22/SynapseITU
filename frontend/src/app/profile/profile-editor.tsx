"use client";

import {
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";

import { useProfileApi } from "./use-profile-api";
import { LanguageSelect } from "@/components/language-select";
import { SuggestionList, useSuggestions } from "@/components/suggestions";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { FormField } from "@/components/ui/form-field";
import { ErrorState } from "@/components/ui/states";
import { useLanguage } from "@/i18n/language-provider";

import {
  profileErrorKey,
  profileTexts,
  type ErrorKey,
} from "@/i18n/resources/profile";

import {
  DEGREE_LEVELS,
  ProfileRequestError,
  fieldHasError,
  type DegreeLevel,
  type EducationEntry,
  type LanguageEntry,
  type ProfileData,
  type ProfilePreferences,
  type ProfileFieldError,
  type ProfileOut,
  type ProjectEntry,
} from "@/lib/profile";
import type { SuggestionKind } from "@/lib/suggestions";
import { CEFR_LEVELS } from "@/lib/opportunities";

type Section = keyof ProfileData;

type SaveSection = (
  changes: Partial<ProfileData>,
) => Promise<ProfileOut>;

type FieldError = (path: string) => string | undefined;

const INPUT_CLASS =
  "min-h-11 w-full min-w-0 rounded-lg border bg-[var(--surface)] px-3 py-2 text-sm";

interface TextAreaProps {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
  required?: boolean;
  hint?: string;
  error?: string;
}

function TextArea({
  id,
  label,
  value,
  onChange,
  disabled,
  required,
  hint,
  error,
}: TextAreaProps) {
  const describedBy = [
    hint ? `${id}-hint` : "",
    error ? `${id}-error` : "",
  ].filter(Boolean).join(" ");

  return (
    <div className="flex min-w-0 flex-col gap-2">
      <label
        htmlFor={id}
        className="text-sm font-medium"
      >
        {label}
      </label>

      <textarea
        id={id}
        value={value}
        required={required}
        disabled={disabled}
        rows={4}
        aria-invalid={Boolean(error)}
        aria-describedby={describedBy || undefined}
        onChange={(event) => onChange(event.target.value)}
        className={`${INPUT_CLASS} resize-y ${
          error
            ? "border-[var(--error-foreground)]"
            : "border-[var(--input-border)]"
        }`}
      />

      {hint && (
        <p
          id={`${id}-hint`}
          className="text-sm text-[var(--muted)]"
        >
          {hint}
        </p>
      )}

      {error && (
        <p
          id={`${id}-error`}
          className="text-sm text-[var(--error-foreground)]"
        >
          {error}
        </p>
      )}
    </div>
  );
}

interface SectionEditorProps<K extends Section, D> {
  name: K;
  title: string;
  initial: ProfileData[K];
  fromValue: (value: ProfileData[K]) => D;
  toValue: (draft: D) => ProfileData[K];
  busy: boolean;
  onSave: SaveSection;

  children: (
    draft: D,
    setDraft: (draft: D) => void,
    error: FieldError,
  ) => ReactNode;
}

function SectionEditor<K extends Section, D>({
  name,
  title,
  initial,
  fromValue,
  toValue,
  busy,
  onSave,
  children,
}: SectionEditorProps<K, D>) {
  const { language } = useLanguage();
  const t = profileTexts[language];

  const headingId = useId();

  const [draft, setDraft] = useState<D>(
    () => fromValue(initial),
  );

  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  const [error, setError] = useState<ErrorKey | null>(
    null,
  );

  const [fields, setFields] = useState<
    ProfileFieldError[]
  >([]);

  function change(value: D) {
    setDraft(value);
    setSaved(false);
  }

  function fieldError(path: string) {
    return fieldHasError(fields, path)
      ? t.invalidField
      : undefined;
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (busy || saving) return;

    setSaving(true);
    setSaved(false);
    setError(null);
    setFields([]);

    try {
      const changes = {
        [name]: toValue(draft),
      } as Partial<ProfileData>;

      const result = await onSave(changes);

      // Reset only the successfully saved section.
      // Other section drafts must remain unchanged.
      setDraft(fromValue(result[name]));
      setSaved(true);
    } catch (failure) {
      setError(profileErrorKey(failure));

      if (failure instanceof ProfileRequestError) {
        setFields(failure.fieldErrors);
      }
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card as="section" aria-labelledby={headingId}>
      <h2
        id={headingId}
        className="mb-4 text-lg font-semibold"
      >
        {title}
      </h2>

      <form
        onSubmit={submit}
        className="flex flex-col gap-4"
      >
        <fieldset
          disabled={busy || saving}
          className="flex min-w-0 flex-col gap-4"
        >
          <legend className="sr-only">
            {title}
          </legend>

          {children(draft, change, fieldError)}
        </fieldset>

        {error && (
          <ErrorState
            message={
              fields.length > 0
                ? t.invalidSection
                : t.errors[error]
            }
          />
        )}

        <div className="flex flex-wrap items-center gap-3">
          <Button
            type="submit"
            disabled={busy}
            busy={saving}
            aria-label={`${t.save}: ${title}`}
          >
            {saving ? t.saving : t.save}
          </Button>

          {saved && (
            <p
              role="status"
              className="text-sm text-[var(--success-foreground)]"
            >
              {t.saved}
            </p>
          )}
        </div>
      </form>
    </Card>
  );
}

/** The field of study, with known fields suggested under it; any other text is accepted. */
function StudyField({
  id,
  label,
  value,
  error,
  onChange,
}: {
  id: string;
  label: string;
  value: string;
  error?: string;
  onChange: (value: string) => void;
}) {
  const suggestions = useSuggestions("field_of_study", value);
  return (
    <>
      <FormField
        id={id}
        label={label}
        value={value}
        required
        autoComplete="off"
        list={`${id}-suggestions`}
        error={error}
        onChange={(event) => onChange(event.target.value)}
      />
      <SuggestionList id={`${id}-suggestions`} items={suggestions} />
    </>
  );
}

interface EducationDraft
  extends Omit<
    EducationEntry,
    "end_date" | "grade" | "grade_scale"
  > {
  key: number;
  end_date: string;
  grade: string;
  grade_scale: string;
}

function educationDraft(
  values: EducationEntry[],
): EducationDraft[] {
  return values.map((value, index) => ({
    ...value,
    key: index,
    end_date: value.end_date ?? "",
    grade: value.grade?.toString() ?? "",
    grade_scale: value.grade_scale?.toString() ?? "",
  }));
}

function educationValue(
  values: EducationDraft[],
): EducationEntry[] {
  return values.map((value) => ({
    institution: value.institution,
    degree_level: value.degree_level,
    field: value.field,
    start_date: value.start_date,
    end_date: value.end_date || null,
    grade: value.grade === "" ? null : Number(value.grade),
    grade_scale:
      value.grade_scale === ""
        ? null
        : Number(value.grade_scale),
  }));
}

function EducationFields({
  values,
  onChange,
  error,
}: {
  values: EducationDraft[];
  onChange: (values: EducationDraft[]) => void;
  error: FieldError;
}) {
  const { language } = useLanguage();
  const t = profileTexts[language];

  const prefix = useId();

  function update(
    index: number,
    changes: Partial<EducationDraft>,
  ) {
    onChange(
      values.map((item, position) =>
        position === index
          ? { ...item, ...changes }
          : item,
      ),
    );
  }

  function add() {
    const key =
      Math.max(-1, ...values.map((item) => item.key)) + 1;

    onChange([
      ...values,
      {
        key,
        institution: "",
        degree_level: "bachelor_student",
        field: "",
        start_date: "",
        end_date: "",
        grade: "",
        grade_scale: "",
      },
    ]);
  }

  return (
    <>
      {values.map((value, index) => {
        const id = `${prefix}-${value.key}`;
        const path = `education.${index}`;
        const degreeError = error(`${path}.degree_level`);

        return (
          <fieldset
            key={value.key}
            className="min-w-0 rounded-lg border border-[var(--border)] p-3"
          >
            <legend className="px-2 font-medium">
              {t.educationEntry} {index + 1}
            </legend>

            <div className="grid gap-3 sm:grid-cols-2">
              <FormField
                id={`${id}-institution`}
                label={t.institution}
                value={value.institution}
                required
                error={error(`${path}.institution`)}
                onChange={(event) =>
                  update(index, {
                    institution: event.target.value,
                  })
                }
              />

              <div className="flex flex-col gap-1.5">
                <label
                  htmlFor={`${id}-degree`}
                  className="text-sm font-medium"
                >
                  {t.degreeLevel}
                </label>

                <select
                  id={`${id}-degree`}
                  value={value.degree_level}
                  aria-invalid={Boolean(degreeError)}
                  aria-describedby={
                    degreeError
                      ? `${id}-degree-error`
                      : undefined
                  }
                  className={`${INPUT_CLASS} ${
                    degreeError
                      ? "border-[var(--error-foreground)]"
                      : "border-[var(--input-border)]"
                  }`}
                  onChange={(event) =>
                    update(index, {
                      degree_level:
                        event.target.value as DegreeLevel,
                    })
                  }
                >
                  {DEGREE_LEVELS.map((degree) => (
                    <option key={degree} value={degree}>
                      {t.degrees[degree]}
                    </option>
                  ))}
                </select>

                {degreeError && (
                  <p
                    id={`${id}-degree-error`}
                    className="text-sm text-[var(--error-foreground)]"
                  >
                    {degreeError}
                  </p>
                )}
              </div>

              <div className="sm:col-span-2">
                <StudyField
                  id={`${id}-field`}
                  label={t.field}
                  value={value.field}
                  error={error(`${path}.field`)}
                  onChange={(field) => update(index, { field })}
                />
              </div>

              <FormField
                id={`${id}-start`}
                label={t.startDate}
                type="date"
                required
                value={value.start_date}
                error={error(`${path}.start_date`)}
                onChange={(event) =>
                  update(index, {
                    start_date: event.target.value,
                  })
                }
              />

              <FormField
                id={`${id}-end`}
                label={t.endDate}
                type="date"
                value={value.end_date}
                hint={t.ongoing}
                error={error(`${path}.end_date`)}
                onChange={(event) =>
                  update(index, {
                    end_date: event.target.value,
                  })
                }
              />

              <FormField
                id={`${id}-grade`}
                label={t.grade}
                type="number"
                min="0"
                step="any"
                value={value.grade}
                error={error(`${path}.grade`)}
                onChange={(event) =>
                  update(index, {
                    grade: event.target.value,
                  })
                }
              />

              <FormField
                id={`${id}-scale`}
                label={t.gradeScale}
                type="number"
                min="0"
                step="any"
                value={value.grade_scale}
                error={error(`${path}.grade_scale`)}
                onChange={(event) =>
                  update(index, {
                    grade_scale: event.target.value,
                  })
                }
              />
            </div>

            <p className="mt-2 text-sm text-[var(--muted)]">
              {t.gradeHint}
            </p>

            {error(path) && (
              <p className="mt-2 text-sm text-[var(--error-foreground)]">
                {t.invalidField}
              </p>
            )}

            <Button
              variant="danger"
              className="mt-3"
              aria-label={`${t.remove}: ${t.educationEntry} ${index + 1}`}
              onClick={() =>
                onChange(
                  values.filter(
                    (_, position) => position !== index,
                  ),
                )
              }
            >
              {t.remove}
            </Button>
          </fieldset>
        );
      })}

      <Button
        variant="secondary"
        className="self-start"
        onClick={add}
      >
        {t.addEducation}
      </Button>
    </>
  );
}

type ProjectDraft = ProjectEntry & {
  key: number;
};

function projectDraft(
  values: ProjectEntry[],
): ProjectDraft[] {
  return values.map((value, key) => ({
    ...value,
    key,
  }));
}

function projectValue(
  values: ProjectDraft[],
): ProjectEntry[] {
  return values.map(({ title, description }) => ({
    title,
    description,
  }));
}

function ProjectFields({
  values,
  onChange,
  error,
}: {
  values: ProjectDraft[];
  onChange: (values: ProjectDraft[]) => void;
  error: FieldError;
}) {
  const { language } = useLanguage();
  const t = profileTexts[language];

  const prefix = useId();

  function update(
    index: number,
    changes: Partial<ProjectEntry>,
  ) {
    onChange(
      values.map((item, position) =>
        position === index
          ? { ...item, ...changes }
          : item,
      ),
    );
  }

  return (
    <>
      {values.map((value, index) => {
        const id = `${prefix}-${value.key}`;

        return (
          <fieldset
            key={value.key}
            className="flex min-w-0 flex-col gap-3 rounded-lg border border-[var(--border)] p-3"
          >
            <legend className="px-2 font-medium">
              {t.project} {index + 1}
            </legend>

            <FormField
              id={`${id}-title`}
              label={t.projectTitle}
              value={value.title}
              required
              error={error(`projects.${index}.title`)}
              onChange={(event) =>
                update(index, {
                  title: event.target.value,
                })
              }
            />

            <TextArea
              id={`${id}-description`}
              label={t.projectDescription}
              value={value.description}
              required
              error={error(`projects.${index}.description`)}
              onChange={(description) =>
                update(index, { description })
              }
            />

            <Button
              variant="danger"
              className="self-start"
              aria-label={`${t.remove}: ${t.project} ${index + 1}`}
              onClick={() =>
                onChange(
                  values.filter(
                    (_, position) => position !== index,
                  ),
                )
              }
            >
              {t.remove}
            </Button>
          </fieldset>
        );
      })}

      <Button
        variant="secondary"
        className="self-start"
        onClick={() =>
          onChange([
            ...values,
            {
              key:
                Math.max(
                  -1,
                  ...values.map((item) => item.key),
                ) + 1,
              title: "",
              description: "",
            },
          ])
        }
      >
        {t.addProject}
      </Button>
    </>
  );
}

type LanguageDraft = LanguageEntry & {
  key: number;
};

function languageDraft(values: LanguageEntry[]): LanguageDraft[] {
  return values.map((value, key) => ({ ...value, key }));
}

function languageValue(values: LanguageDraft[]): LanguageEntry[] {
  return values.map(({ code, level }) => ({ code, level }));
}

function LanguageFields({
  values,
  onChange,
  error,
}: {
  values: LanguageDraft[];
  onChange: (values: LanguageDraft[]) => void;
  error: FieldError;
}) {
  const { language } = useLanguage();
  const t = profileTexts[language];

  const prefix = useId();

  function update(index: number, changes: Partial<LanguageEntry>) {
    onChange(
      values.map((item, position) =>
        position === index ? { ...item, ...changes } : item,
      ),
    );
  }

  return (
    <>
      <p className="text-sm text-[var(--muted)]">{t.languagesHint}</p>

      {values.map((value, index) => {
        const id = `${prefix}-${value.key}`;
        const path = `languages.${index}`;

        return (
          <fieldset
            key={value.key}
            className="min-w-0 rounded-lg border border-[var(--border)] p-3"
          >
            <legend className="px-2 font-medium">
              {t.languageEntry} {index + 1}
            </legend>

            <div className="grid gap-3 sm:grid-cols-[1fr_10rem] sm:items-start">
              <LanguageSelect
                id={`${id}-code`}
                label={t.language}
                value={value.code}
                texts={{
                  choose: t.chooseLanguage,
                  common: t.commonLanguages,
                  all: t.allLanguages,
                }}
                error={error(`${path}.code`)}
                onChange={(code) => update(index, { code })}
              />

              <div className="flex flex-col gap-1.5">
                <label htmlFor={`${id}-level`} className="text-sm font-medium">
                  {t.languageLevel}
                </label>
                <select
                  id={`${id}-level`}
                  value={value.level}
                  className={`${INPUT_CLASS} border-[var(--input-border)]`}
                  onChange={(event) => update(index, { level: event.target.value })}
                >
                  {CEFR_LEVELS.map((level) => (
                    <option key={level} value={level}>
                      {level}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {(error(path) || error(`${path}.level`)) && (
              <p className="mt-2 text-sm text-[var(--error-foreground)]">
                {t.invalidField}
              </p>
            )}

            <Button
              variant="danger"
              className="mt-3"
              aria-label={`${t.remove}: ${t.languageEntry} ${index + 1}`}
              onClick={() =>
                onChange(values.filter((_, position) => position !== index))
              }
            >
              {t.remove}
            </Button>
          </fieldset>
        );
      })}

      {error("languages") && (
        <p className="text-sm text-[var(--error-foreground)]">{t.invalidField}</p>
      )}

      <Button
        variant="secondary"
        className="self-start"
        onClick={() =>
          onChange([
            ...values,
            {
              key: Math.max(-1, ...values.map((item) => item.key)) + 1,
              code: "",
              level: "B2",
            },
          ])
        }
      >
        {t.addLanguage}
      </Button>
    </>
  );
}

/** One box per item; the keys keep each box (and its focus) when another one is removed. */
type TermsDraft = { key: number; value: string }[];

function termsDraft(values: string[]): TermsDraft {
  // An empty list still shows one box to type into.
  const items = values.length > 0 ? values : [""];
  return items.map((value, key) => ({ key, value }));
}

function termsValue(draft: TermsDraft): string[] {
  return draft.map((item) => item.value.trim()).filter(Boolean);
}

function TermInput({
  id,
  label,
  value,
  error,
  kind,
  onChange,
}: {
  id: string;
  label: string;
  value: string;
  error?: string;
  kind?: SuggestionKind;
  onChange: (value: string) => void;
}) {
  // Without a kind (locations, opportunity types) nothing is suggested.
  const suggestions = useSuggestions(kind ?? "skill", kind ? value : "");
  return (
    <>
      <input
        id={id}
        type="text"
        value={value}
        aria-label={label}
        aria-invalid={Boolean(error)}
        aria-describedby={error ? `${id}-error` : undefined}
        autoComplete="off"
        list={kind ? `${id}-suggestions` : undefined}
        onChange={(event) => onChange(event.target.value)}
        className={`${INPUT_CLASS} ${
          error
            ? "border-[var(--error-foreground)]"
            : "border-[var(--input-border)]"
        }`}
      />
      {kind && <SuggestionList id={`${id}-suggestions`} items={suggestions} />}
    </>
  );
}

function TermListField({
  name,
  label,
  addLabel,
  values,
  onChange,
  error,
  kind,
}: {
  /** The section path of the server's field errors, for example "skills". */
  name: string;
  /** Known terms of this kind are suggested in each box. */
  kind?: SuggestionKind;
  label: string;
  addLabel: string;
  values: TermsDraft;
  onChange: (values: TermsDraft) => void;
  error: FieldError;
}) {
  const { language } = useLanguage();
  const t = profileTexts[language];
  const prefix = useId();

  // The server numbers only the saved items: empty boxes are not sent.
  const positions = values.map((item, index) =>
    item.value.trim()
      ? values.slice(0, index).filter((before) => before.value.trim()).length
      : null,
  );

  function update(index: number, value: string) {
    onChange(values.map((item, position) => (position === index ? { ...item, value } : item)));
  }

  function remove(index: number) {
    const rest = values.filter((_, position) => position !== index);
    onChange(rest.length > 0 ? rest : [{ key: values[index].key + 1, value: "" }]);
  }

  return (
    <fieldset className="flex min-w-0 flex-col gap-2">
      <legend className="mb-1 text-sm font-medium">{label}</legend>

      {values.map((item, index) => {
        const id = `${prefix}-${item.key}`;
        const position = positions[index];
        const itemError = position === null ? undefined : error(`${name}.${position}`);
        const itemLabel = `${label} ${index + 1}`;

        return (
          <div key={item.key} className="flex min-w-0 items-start gap-2">
            <div className="flex min-w-0 flex-1 flex-col gap-1">
              <TermInput
                id={id}
                label={itemLabel}
                value={item.value}
                error={itemError}
                kind={kind}
                onChange={(value) => update(index, value)}
              />
              {itemError && (
                <p id={`${id}-error`} className="text-sm text-[var(--error-foreground)]">
                  {itemError}
                </p>
              )}
            </div>

            <Button
              variant="secondary"
              aria-label={`${t.remove}: ${itemLabel}`}
              onClick={() => remove(index)}
            >
              {t.remove}
            </Button>
          </div>
        );
      })}

      {error(name) && (
        <p className="text-sm text-[var(--error-foreground)]">{t.invalidField}</p>
      )}

      <Button
        variant="secondary"
        className="self-start"
        onClick={() =>
          onChange([
            ...values,
            { key: Math.max(-1, ...values.map((item) => item.key)) + 1, value: "" },
          ])
        }
      >
        {addLabel}
      </Button>
    </fieldset>
  );
}

export function ProfileEditor({
  initial,
  onAccessError,
}: {
  initial: ProfileOut;
  onAccessError: (error: unknown) => boolean;
}) {
  const { language } = useLanguage();
  const t = profileTexts[language];

  const { updateProfile } = useProfileApi();
  const [profile, setProfile] = useState(initial);
  const [busy, setBusy] = useState(false);

  const active = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      active.current?.abort();
    };
  }, []);

  async function save(
    changes: Partial<ProfileData>,
  ): Promise<ProfileOut> {
    if (onAccessError(undefined)) {
      throw new Error("Profile session is no longer active.");
    }

    if (active.current) {
      throw new Error("A profile update is already running.");
    }

    const controller = new AbortController();
    active.current = controller;
    setBusy(true);

    try {
      const result = await updateProfile(
        changes,
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        onAccessError(undefined)
      ) {
        throw new Error("Profile session is no longer active.");
      }
      setProfile(result);

      return result;
    } catch (error) {
      if (!controller.signal.aborted) {
        onAccessError(error);
      }

      throw error;
    } finally {
      active.current = null;

      if (!controller.signal.aborted) {
        setBusy(false);
      }
    }
  }

  const completeness = profile.completeness;

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <Card as="section">
        <h2 className="text-lg font-semibold">
          {t.completeness}
        </h2>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm text-[var(--muted)]">
            {completeness.completed_sections}/
            {completeness.total_sections}{" "}
            {t.completedSections}
          </p>

          <strong className="text-lg">
            {completeness.percentage}%
          </strong>
        </div>

        <progress
          aria-label={t.completeness}
          value={completeness.percentage}
          max={100}
          className="mt-2 h-3 w-full accent-[var(--primary)]"
        />

        <p
          role="status"
          className={`mt-3 text-sm ${
            completeness.qualifies_for_reward
              ? "text-[var(--success-foreground)]"
              : "text-[var(--muted)]"
          }`}
        >
          {completeness.qualifies_for_reward
            ? t.rewardQualified
            : t.rewardHint}
        </p>
      </Card>

      <SectionEditor
        name="education"
        title={t.education}
        initial={profile.education}
        fromValue={educationDraft}
        toValue={educationValue}
        busy={busy}
        onSave={save}
      >
        {(draft, change, error) => (
          <EducationFields
            values={draft}
            onChange={change}
            error={error}
          />
        )}
      </SectionEditor>

      <SectionEditor
        name="skills"
        title={t.skills}
        initial={profile.skills}
        fromValue={termsDraft}
        toValue={termsValue}
        busy={busy}
        onSave={save}
      >
        {(draft, change, error) => (
          <TermListField
            name="skills"
            kind="skill"
            label={t.skills}
            addLabel={t.addSkill}
            values={draft}
            onChange={change}
            error={error}
          />
        )}
      </SectionEditor>

      <SectionEditor
        name="languages"
        title={t.languages}
        initial={profile.languages}
        fromValue={languageDraft}
        toValue={languageValue}
        busy={busy}
        onSave={save}
      >
        {(draft, change, error) => (
          <LanguageFields
            values={draft}
            onChange={change}
            error={error}
          />
        )}
      </SectionEditor>

      <SectionEditor
        name="projects"
        title={t.projects}
        initial={profile.projects}
        fromValue={projectDraft}
        toValue={projectValue}
        busy={busy}
        onSave={save}
      >
        {(draft, change, error) => (
          <ProjectFields
            values={draft}
            onChange={change}
            error={error}
          />
        )}
      </SectionEditor>

      <SectionEditor
        name="interests"
        title={t.interests}
        initial={profile.interests}
        fromValue={termsDraft}
        toValue={termsValue}
        busy={busy}
        onSave={save}
      >
        {(draft, change, error) => (
          <TermListField
            name="interests"
            kind="interest"
            label={t.interests}
            addLabel={t.addInterest}
            values={draft}
            onChange={change}
            error={error}
          />
        )}
      </SectionEditor>

      <SectionEditor
        name="preferences"
        title={t.preferences}
        initial={profile.preferences}
        fromValue={(value) => ({
          locations: termsDraft(value.locations),
          opportunity_types: termsDraft(
            value.opportunity_types,
          ),
          work_time: value.work_time ?? "",
        })}
        toValue={(draft) => ({
          locations: termsValue(draft.locations),
          opportunity_types: termsValue(draft.opportunity_types),
          work_time: (draft.work_time || null) as ProfilePreferences["work_time"],
        })}
        busy={busy}
        onSave={save}
      >
        {(draft, change, error) => (
          <>
            <TermListField
              name="preferences.locations"
              label={t.locations}
              addLabel={t.addLocation}
              values={draft.locations}
              error={error}
              onChange={(locations) => change({ ...draft, locations })}
            />

            <TermListField
              name="preferences.opportunity_types"
              label={t.opportunityTypes}
              addLabel={t.addOpportunityType}
              values={draft.opportunity_types}
              error={error}
              onChange={(opportunity_types) =>
                change({ ...draft, opportunity_types })
              }
            />

            <div className="flex min-w-0 flex-col gap-1.5">
              <label htmlFor="profile-work-time" className="text-sm font-medium">{t.workTime}</label>
              <select
                id="profile-work-time"
                aria-describedby="profile-work-time-hint"
                value={draft.work_time}
                onChange={(e) => change({ ...draft, work_time: e.target.value })}
                className="min-h-11 w-full min-w-0 rounded-lg border border-[var(--input-border)] bg-[var(--surface)] px-3 py-2 text-sm"
              >
                <option value="">{t.workTimeAny}</option>
                {(["full_time", "part_time", "flexible"] as const).map((w) => (
                  <option key={w} value={w}>{t.workTimes[w]}</option>
                ))}
              </select>
              <p id="profile-work-time-hint" className="text-sm text-[var(--muted)]">{t.workTimeHint}</p>
            </div>
          </>
        )}
      </SectionEditor>
    </div>
  );
}
