"use client";

// Search eligible opportunities (WBS-7.1, UC-06, UI-03; decisions D-EP-3, EP-2).
import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiRequestError } from "@/lib/api";
import { useAuth } from "@/components/auth-provider";
import {
  NO_DETAIL_FILTERS,
  hideOpportunity,
  listHiddenOpportunities,
  requirementDetail,
  searchOpportunities,
  showOpportunity,
  type DetailFilters,
  type HiddenItem,
  type RequirementOut,
  type SearchItem,
  type SearchQuery,
} from "@/lib/eligibility";
import { formatDate, formatDateTime } from "@/lib/format-date";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/search";
import { texts as opportunityTexts } from "@/i18n/resources/opportunities";
import { INSTITUTION_KINDS, LOCATION_TYPES, WORK_TIMES } from "@/lib/opportunities";
import { commonTexts } from "@/i18n/resources/common";
import { authTexts } from "@/i18n/resources/auth";

import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { Icon, type IconName } from "@/components/ui/icons";
import { InstitutionTile } from "@/components/ui/institution-tile";
import {
  StatusBadge,
  type StatusTone,
} from "@/components/ui/status-badge";
import {
  LoadingState,
  EmptyState,
  ErrorState,
} from "@/components/ui/states";

type State =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "done"; items: SearchItem[]; workTime?: string | null }
  | { kind: "error" | "login" | "profile" };

type Texts = (typeof texts)[keyof typeof texts];

const BADGE: Record<SearchItem["verdict"], StatusTone> = {
  eligible: "success",
  not_eligible: "error",
  cannot_check: "warning",
};

/** The verdict is shown by its text, an icon and a colour, never by colour alone. */
const BADGE_ICON: Record<SearchItem["verdict"], IconName> = {
  eligible: "check",
  not_eligible: "cross",
  cannot_check: "question",
};

const MAIN = "mx-auto w-full max-w-6xl px-4 py-6 sm:px-6";

const SELECT =
  "min-h-11 w-full min-w-0 rounded-lg border border-[var(--input-border)] bg-[var(--surface)] px-3 py-2 text-sm";

/** A select of the detail filters: "Any" first, then each value with its label. */
function DetailSelect({
  id, label, any, value, options, onChange,
}: {
  id: string;
  label: string;
  any: string;
  value: string;
  options: [string, string][];
  onChange: (value: string) => void;
}) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium">{label}</label>
      <select id={id} className={SELECT} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{any}</option>
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </div>
  );
}
const PANEL = "rounded-[10px] border border-[var(--border)] bg-[var(--surface)]";

// Rule types that the profile has no field for. For such a requirement the server answers
// "missing_profile_data" to every student, and the profile page cannot repair it. Remove a
// type from this list in the change that gives the profile its field.
const NO_PROFILE_FIELD: ReadonlySet<string> = new Set(["language"]);

function hasNoProfileField(r: RequirementOut): boolean {
  return r.reason === "missing_profile_data" && NO_PROFILE_FIELD.has(r.rule_type);
}

function reasonParts(
  r: RequirementOut,
  t: Texts,
): { label: string; detail: string } {
  const label = hasNoProfileField(r)
    ? t.noProfileField.reason
    : (t.reasons[r.reason as keyof typeof t.reasons] ?? r.reason ?? "");

  return { label, detail: requirementDetail(r) };
}

/** One reason of the verdict: an icon, the reason and the value of the requirement. */
function ReasonLine({
  icon,
  tone,
  label,
  detail,
}: {
  icon: IconName;
  tone: "error" | "warning";
  label: string;
  detail: string;
}) {
  return (
    <li className="flex items-start gap-2">
      <Icon
        name={icon}
        className={`mt-0.5 ${
          tone === "error"
            ? "text-[var(--error-foreground)]"
            : "text-[var(--warning-foreground)]"
        }`}
      />

      <span className="min-w-0">
        {label}
        {detail && (
          <>
            {": "}
            <span className="font-semibold">{detail}</span>
          </>
        )}
      </span>
    </li>
  );
}

/** A switch of the search, drawn as a chip. It stays a real checkbox for the keyboard. */
function FilterChip({
  label,
  checked,
  disabled,
  onChange,
}: {
  label: string;
  checked: boolean;
  disabled: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <label className="inline-flex min-h-10 cursor-pointer items-center gap-1.5 rounded-full border border-[var(--input-border)] bg-[var(--surface)] px-4 text-sm font-semibold text-[#2b3645] transition-colors hover:bg-[var(--surface-hover)] has-[:checked]:border-[var(--success-foreground)] has-[:checked]:bg-[var(--success-foreground)] has-[:checked]:text-white has-[:disabled]:cursor-not-allowed has-[:disabled]:opacity-60 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-[var(--focus)]">
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        className="peer sr-only"
      />
      <Icon name="check" className="hidden peer-checked:block" />
      {label}
    </label>
  );
}

/** The mark of one result (#139). `busy` is true while a hide or show request runs. */
interface Marking {
  busy: boolean;
  onHide: (id: string) => void;
  onShow: (id: string) => void;
}

function Result({
  item,
  marking,
  index,
  workTime = null,
}: {
  item: SearchItem;
  marking: Marking | null;
  index: number;
  /** The student's working-time preference: a result that fits it is marked. */
  workTime?: string | null;
}) {
  const { language } = useLanguage();
  const t = texts[language];
  const od = opportunityTexts[language].details;
  const kinds = opportunityTexts[language].institution.kinds;

  const { opportunity: o } = item;
  const facts = [
    o.work_time ? od.workTimes[o.work_time as keyof typeof od.workTimes] : null,
    o.location_type ? od.locationTypes[o.location_type as keyof typeof od.locationTypes] : null,
    o.city,
    o.institution_kind ? kinds[o.institution_kind] : null,
  ].filter(Boolean).join(" · ");
  const fits = !!workTime && !!o.work_time && (o.work_time === workTime || o.work_time === "flexible");

  // Only missing profile data can be fixed on the profile page, and only when the profile
  // has a field for it. For the other case the student gets the effect and a way to ask.
  const noProfileField = item.cannot_check.some(hasNoProfileField);
  const needsProfile = item.cannot_check.some(
    (r) => r.reason === "missing_profile_data" && !hasNoProfileField(r),
  );
  const hasReasons =
    item.blockers.length > 0 ||
    item.unmet.length > 0 ||
    item.cannot_check.length > 0;

  return (
    <li
      className="rise relative flex gap-3 border-b border-hairline px-4 py-4 last:border-b-0 sm:px-5"
      style={{ animationDelay: `${Math.min(index, 6) * 40}ms` }}
    >
      <InstitutionTile name={o.institution || o.title} />

      <div className="min-w-0 flex-1 pr-10">
        <h2 className="text-base leading-snug font-semibold">
          {/* The opportunity's page is where the student applies (FR-30). */}
          <Link
            href={`/opportunities/${o.id}`}
            className="text-[var(--primary)] underline-offset-2 hover:underline"
          >
            {o.title}
          </Link>
        </h2>

        {o.institution && <p className="text-sm">{o.institution}</p>}

        {facts && <p className="text-[0.8125rem] text-[var(--muted)]">{facts}</p>}
        {o.tags && o.tags.length > 0 && (
          <ul aria-label={od.tags} className="mt-1 flex flex-wrap gap-1.5">
            {o.tags.map((tag) => (
              <li key={tag} className="rounded-full bg-[var(--selected)] px-2.5 py-0.5 text-xs font-medium">{tag}</li>
            ))}
          </ul>
        )}

        {/* The instant, in the time zone of the browser, as on the opportunity's page. The
            day alone (`deadline`) is the UTC day: only for an answer with no instant. */}
        {(o.closes_at || o.deadline) && (
          <p className="text-[0.8125rem] text-[var(--muted)]">
            {t.deadline}:{" "}
            {o.closes_at ? (
              <time dateTime={o.closes_at}>{formatDateTime(o.closes_at, language)}</time>
            ) : (
              <time dateTime={o.deadline ?? ""}>{formatDate(o.deadline ?? "", language)}</time>
            )}
          </p>
        )}

        <div className="mt-2 flex flex-wrap items-center gap-2">
          <StatusBadge tone={BADGE[item.verdict]} icon={BADGE_ICON[item.verdict]}>
            {t.verdict[item.verdict]}
          </StatusBadge>

          {item.hidden && <StatusBadge>{t.hidden}</StatusBadge>}
          {fits && <StatusBadge tone="success">{t.fitsWorkTime}</StatusBadge>}
        </div>

        {hasReasons && (
          <ul className="mt-3 flex flex-col gap-1.5 text-sm">
            {item.blockers.map((b) => (
              <ReasonLine
                key={`blocker-${b}`}
                icon="cross"
                tone="error"
                label={t.blockers[b as keyof typeof t.blockers] ?? b}
                detail=""
              />
            ))}

            {item.unmet.map((r) => (
              <ReasonLine
                key={`unmet-${r.requirement_id}`}
                icon="cross"
                tone="error"
                {...reasonParts(r, t)}
              />
            ))}

            {item.cannot_check.map((r) => (
              <ReasonLine
                key={`unchecked-${r.requirement_id}`}
                icon="question"
                tone="warning"
                {...reasonParts(r, t)}
              />
            ))}
          </ul>
        )}

        {noProfileField && (
          <p className="mt-2 text-sm text-[var(--muted)]">{t.noProfileField.note}</p>
        )}

        {(needsProfile || noProfileField || (marking && item.hidden)) && (
          <div className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-2">
            {needsProfile && (
              <Link href="/profile" className="text-action text-sm">
                {t.completeProfile}
              </Link>
            )}

            {noProfileField && (
              // The board of the opportunity (FR-27), as on the opportunity's page.
              <Link href={`/boards?opportunity=${o.id}`} className="text-action text-sm">
                {t.noProfileField.ask}
              </Link>
            )}

            {marking && item.hidden && (
              <Button
                variant="secondary"
                disabled={marking.busy}
                onClick={() => marking.onShow(o.id)}
              >
                {t.showAgain}
              </Button>
            )}
          </div>
        )}
      </div>

      {marking && !item.hidden && (
        <button
          type="button"
          aria-label={t.notInterested}
          title={t.notInterested}
          disabled={marking.busy}
          onClick={() => marking.onHide(o.id)}
          className="absolute top-2.5 right-2.5 flex size-11 items-center justify-center rounded-full text-[var(--muted)] transition-colors hover:bg-[var(--surface-hover)] hover:text-[var(--foreground)] disabled:opacity-50"
        >
          <Icon name="cross" className="size-5" />
        </button>
      )}
    </li>
  );
}

// The page sends a search only for a student. A student who is not verified can search
// (read-only access, FR-03). A 403 answer of a session read clears the identity, so a user
// of another role gets the text here and no request.
export default function SearchPage() {
  const { user, ready } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];

  const denial = !user
    ? t.loginRequired
    : user.suspended || user.role !== "student"
      ? t.forbidden
      : null;

  if (ready && !denial) return <SearchForm />;

  return (
    <main
      id="main-content"
      tabIndex={-1}
      className={MAIN}
    >
      <h1 className="mb-4 text-xl font-semibold sm:text-2xl">
        {t.title}
      </h1>

      {!ready ? (
        <LoadingState message={commonTexts[language].loading} />
      ) : (
        <EmptyState message={denial!}>
          <Link href="/account" className="text-action">
            {authTexts[language].account}
          </Link>
        </EmptyState>
      )}
    </main>
  );
}

function SearchForm() {
  const { user, run: withSession, request } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];
  const common = commonTexts[language];

  const [q, setQ] = useState("");
  const [institution, setInstitution] = useState("");
  const [eligibleOnly, setEligibleOnly] = useState(false);
  const [includeHidden, setIncludeHidden] = useState(false);
  const [details, setDetails] = useState<DetailFilters>(NO_DETAIL_FILTERS);
  const [state, setState] = useState<State>({
    kind: "idle",
  });
  const od = opportunityTexts[language].details;
  const kinds = opportunityTexts[language].institution.kinds;
  const detail = (key: keyof DetailFilters) => (value: string) =>
    setDetails((d) => ({ ...d, [key]: value }));

  // The last search, so that a "Show again" in the panel can read the results again.
  const lastQuery = useRef<SearchQuery | null>(null);

  // Each search takes a number. Only the answer of the latest search is shown: an older
  // answer that comes late is dropped.
  const latestRun = useRef(0);

  /** Searches. `quiet` keeps the current results on screen until the answer replaces them. */
  async function run(query: SearchQuery, quiet = false) {
    const number = ++latestRun.current;
    lastQuery.current = query;
    if (!quiet) setState({ kind: "loading" });

    try {
      let items: SearchItem[] = [];
      let workTime: string | null = null;
      await withSession(async (session) => {
        const result = await searchOpportunities(session, query);
        items = result.items;
        // The preference marks the results that fit it; it filters nothing.
        workTime = result.work_time_preference ?? null;
      });

      if (number !== latestRun.current) return;
      setState({ kind: "done", items, workTime });
    } catch (err) {
      if (number !== latestRun.current) return;
      if (
        err instanceof ApiRequestError &&
        err.status === 401
      ) {
        setState({ kind: "login" });
      } else if (
        err instanceof ApiRequestError &&
        err.code === "profile_not_found"
      ) {
        setState({ kind: "profile" });
      } else {
        setState({ kind: "error" });
      }
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();

    if (state.kind === "loading") return;

    void run({ q, institution, eligibleOnly, includeHidden, ...details });
  }

  // Hide and show (#139). Only a verified student can change marks, so only that student
  // gets the buttons. The request starts no AI run.
  const [marking, setMarking] = useState<{ busy: boolean; failed: boolean }>({
    busy: false,
    failed: false,
  });
  // Counts the hides and shows in the results, so that the open hidden panel reads its list again.
  const [marks, setMarks] = useState(0);

  // After a hide or show the pressed button is gone, so the focus moves to the title of the
  // same place in the list, or to the page heading when the list is empty.
  const listRef = useRef<HTMLUListElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const pendingFocus = useRef<number | null>(null);

  useEffect(() => {
    if (pendingFocus.current === null) return;
    const links = listRef.current?.querySelectorAll<HTMLAnchorElement>("h2 a");
    const target = links && links.length > 0
      ? links[Math.min(pendingFocus.current, links.length - 1)]
      : headingRef.current;
    pendingFocus.current = null;
    target?.focus();
  });

  async function mark(id: string, hide: boolean) {
    setMarking({ busy: true, failed: false });
    const index = state.kind === "done"
      ? state.items.findIndex((i) => i.opportunity.id === id)
      : -1;

    try {
      await (hide ? hideOpportunity(request, id) : showOpportunity(request, id));
      pendingFocus.current = Math.max(index, 0);
      setMarks((n) => n + 1);

      // With "Show hidden" the card stays and changes its label; without it, it leaves.
      setState((s) =>
        s.kind !== "done"
          ? s
          : {
              ...s,
              items: s.items
                .filter((i) => i.opportunity.id !== id || includeHidden || !hide)
                .map((i) => (i.opportunity.id === id ? { ...i, hidden: hide } : i)),
            },
      );
      setMarking({ busy: false, failed: false });
    } catch {
      setMarking({ busy: false, failed: true });
    }
  }

  /**
   * A "Show again" in the hidden panel. An entry already in the results loses its label;
   * without "Show hidden" the entry was not in the results, so the last search runs again.
   */
  function shownInPanel(id: string) {
    if (state.kind !== "done") return;
    if (state.items.some((i) => i.opportunity.id === id)) {
      setState({
        ...state,
        items: state.items.map((i) => (i.opportunity.id === id ? { ...i, hidden: false } : i)),
      });
    } else if (lastQuery.current) {
      void run(lastQuery.current, true);
    }
  }

  /** The two switches. The server applies them; after a search, ask it again. */
  function refine(next: { eligibleOnly: boolean; includeHidden: boolean }) {
    if (state.kind === "loading") return;

    setEligibleOnly(next.eligibleOnly);
    setIncludeHidden(next.includeHidden);

    if (state.kind !== "idle") {
      void run({ q, institution, ...details, ...next });
    }
  }

  const count = state.kind === "done" ? state.items.length : 0;

  return (
    <main
      id="main-content"
      tabIndex={-1}
      className={MAIN}
    >
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_18.75rem]">
        <div className="flex min-w-0 flex-col gap-4">
          <form
            role="search"
            onSubmit={onSubmit}
            className={`${PANEL} p-4 sm:p-5`}
          >
            <h1 ref={headingRef} tabIndex={-1} className="text-xl font-semibold sm:text-2xl">
              {t.title}
            </h1>

            <div className="mt-4 grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] sm:items-end">
              <FormField
                id="search-keywords"
                label={t.keywords}
                value={q}
                onChange={(e) => setQ(e.target.value)}
              />

              <FormField
                id="search-institution"
                label={t.institution}
                value={institution}
                onChange={(e) =>
                  setInstitution(e.target.value)
                }
              />

              <Button
                type="submit"
                busy={state.kind === "loading"}
              >
                <Icon name="search" />
                {t.search}
              </Button>
            </div>

            <details className="mt-3" open={Object.values(details).some(Boolean) || undefined}>
              <summary className="cursor-pointer text-sm font-semibold text-[var(--primary)]">
                {t.moreFilters}
              </summary>
              <div className="mt-3 grid gap-3 sm:grid-cols-3">
                <DetailSelect
                  id="search-work-time"
                  label={od.workTime}
                  any={t.anyValue}
                  value={details.workTime}
                  options={WORK_TIMES.map((w) => [w, od.workTimes[w]])}
                  onChange={detail("workTime")}
                />
                <DetailSelect
                  id="search-location-type"
                  label={od.locationType}
                  any={t.anyValue}
                  value={details.locationType}
                  options={LOCATION_TYPES.map((l) => [l, od.locationTypes[l]])}
                  onChange={detail("locationType")}
                />
                <DetailSelect
                  id="search-institution-kind"
                  label={t.institutionKind}
                  any={t.anyValue}
                  value={details.institutionKind}
                  options={INSTITUTION_KINDS.map((k) => [k, kinds[k]])}
                  onChange={detail("institutionKind")}
                />
                <FormField
                  id="search-city"
                  label={t.city}
                  value={details.city}
                  maxLength={80}
                  onChange={(e) => detail("city")(e.target.value)}
                />
                <FormField
                  id="search-tag"
                  label={t.tag}
                  value={details.tag}
                  maxLength={40}
                  onChange={(e) => detail("tag")(e.target.value)}
                />
              </div>
            </details>

            <div className="mt-4 flex flex-wrap gap-2 border-t border-hairline pt-4">
              <FilterChip
                label={t.eligibleOnly}
                checked={eligibleOnly}
                disabled={state.kind === "loading"}
                onChange={(checked) => refine({ eligibleOnly: checked, includeHidden })}
              />

              <FilterChip
                label={t.showHidden}
                checked={includeHidden}
                disabled={state.kind === "loading"}
                onChange={(checked) => refine({ eligibleOnly, includeHidden: checked })}
              />
            </div>
          </form>

          <section className="flex min-w-0 flex-col gap-4">
            <p role="status" className="sr-only">
              {state.kind === "done" &&
              state.items.length > 0
                ? `${common.resultsCount} ${state.items.length}`
                : ""}
            </p>

            {state.kind === "loading" && (
              <LoadingState message={t.loading} />
            )}

            {state.kind === "error" && (
              <ErrorState message={t.error} />
            )}

            {state.kind === "login" && (
              <EmptyState message={t.loginRequired} />
            )}

            {state.kind === "profile" && (
              <EmptyState message={t.profileMissing}>
                <Link href="/profile" className="text-action">
                  {t.completeProfile}
                </Link>
              </EmptyState>
            )}

            {state.kind === "done" &&
              state.items.length === 0 && (
                <EmptyState message={t.empty} />
              )}

            {marking.failed && <ErrorState message={t.hideError} />}

            {state.kind === "done" &&
              state.items.length > 0 && (
                <div className={`${PANEL} overflow-hidden`}>
                  <p className="border-b border-hairline px-4 py-3 text-sm text-[var(--muted)] sm:px-5">
                    {count} {count === 1 ? t.resultOne : t.resultMany}
                  </p>

                  <ul ref={listRef}>
                    {state.items.map((item, index) => (
                      <Result
                        key={item.opportunity.id}
                        item={item}
                        index={index}
                        workTime={state.workTime}
                        marking={
                          user?.verified
                            ? {
                                busy: marking.busy,
                                onHide: (id) => void mark(id, true),
                                onShow: (id) => void mark(id, false),
                              }
                            : null
                        }
                      />
                    ))}
                  </ul>
                </div>
              )}
          </section>
        </div>

        <HiddenSection marks={marks} onShown={shownInPanel} />
      </div>
    </main>
  );
}

type HiddenState =
  | { kind: "closed" | "loading" | "error" }
  | { kind: "done"; items: HiddenItem[] };

/**
 * The student's hidden opportunities (#139). The list is read when the section opens, and
 * again after each hide or show in the results while it is open (`marks` counts them).
 */
function HiddenSection({ marks, onShown }: { marks: number; onShown: (id: string) => void }) {
  const { user, run: withSession, request } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];

  // This component is rendered in the browser only, after the session check.
  // A link to /search#hidden (from "Most fitting for me") opens the section.
  const [state, setState] = useState<HiddenState>(() =>
    window.location.hash === "#hidden" ? { kind: "loading" } : { kind: "closed" },
  );
  const open = state.kind !== "closed";

  /** Reads the list and shows it. It sets no state before the answer is there. */
  function read() {
    let items: HiddenItem[] = [];
    withSession(async (session) => {
      items = await listHiddenOpportunities(session);
    }).then(
      // An answer that comes after the student closed the section changes nothing.
      () => setState((s) => (s.kind === "closed" ? s : { kind: "done", items })),
      () => setState((s) => (s.kind === "closed" ? s : { kind: "error" })),
    );
  }

  // A hide or show in the results: the open list is read again. The current list stays on
  // screen until the answer replaces it.
  const seenMarks = useRef(marks);
  useEffect(() => {
    if (marks === seenMarks.current) return;
    seenMarks.current = marks;
    if (open) read();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [marks]);

  useEffect(() => {
    if (open) read();
    // Only on open of the page, for the link to #hidden.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function toggle() {
    if (open) {
      setState({ kind: "closed" });
    } else {
      setState({ kind: "loading" });
      read();
    }
  }

  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  // After "Show again" the entry leaves: the focus moves to the next entry's button, or to
  // the section's own button when the list is empty.
  const listRef = useRef<HTMLUListElement>(null);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const pendingFocus = useRef<number | null>(null);

  useEffect(() => {
    if (pendingFocus.current === null) return;
    const buttons = listRef.current?.querySelectorAll<HTMLButtonElement>("button");
    const target = buttons && buttons.length > 0
      ? buttons[Math.min(pendingFocus.current, buttons.length - 1)]
      : toggleRef.current;
    pendingFocus.current = null;
    target?.focus();
  });

  async function showAgain(id: string) {
    setBusy(true);
    setFailed(false);
    const index = state.kind === "done"
      ? state.items.findIndex((i) => i.opportunity.id === id)
      : -1;

    try {
      await showOpportunity(request, id);
      pendingFocus.current = Math.max(index, 0);
      onShown(id);
      setState((s) =>
        s.kind === "done"
          ? { kind: "done", items: s.items.filter((i) => i.opportunity.id !== id) }
          : s,
      );
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      id="hidden"
      aria-labelledby="hidden-title"
      className={`${PANEL} flex min-w-0 scroll-mt-6 flex-col gap-3 p-4 lg:sticky lg:top-6`}
    >
      <h2 id="hidden-title" className="text-base font-semibold">
        <button
          ref={toggleRef}
          type="button"
          aria-expanded={open}
          onClick={toggle}
          className="flex min-h-11 w-full items-center justify-between gap-3 text-left hover:text-[var(--primary)]"
        >
          {t.hiddenTitle}

          <Icon
            name="chevron"
            className={`size-5 text-[var(--muted)] transition-transform motion-reduce:transition-none ${
              open ? "rotate-180" : ""
            }`}
          />
        </button>
      </h2>

      {state.kind === "loading" && <LoadingState message={t.loading} />}

      {state.kind === "error" && <ErrorState message={t.error} />}

      {failed && <ErrorState message={t.hideError} />}

      {state.kind === "done" && state.items.length === 0 && (
        <EmptyState message={t.hiddenEmpty} />
      )}

      {state.kind === "done" && state.items.length > 0 && (
        <ul ref={listRef} className="flex flex-col">
          {state.items.map(({ opportunity: o, hidden_at }) => (
            <li
              key={o.id}
              className="flex flex-col gap-2 border-t border-hairline py-3"
            >
              <div className="flex gap-3">
                <InstitutionTile name={o.institution || o.title} size="sm" />

                <div className="min-w-0">
                  <h3 className="text-sm leading-snug font-semibold">{o.title}</h3>

                  <p className="mt-0.5 text-xs text-[var(--muted)]">
                    {[
                      o.institution,
                      `${t.hiddenAt}: ${formatDate(hidden_at, language)}`,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                </div>
              </div>

              {user?.verified && (
                <Button
                  variant="secondary"
                  disabled={busy}
                  onClick={() => void showAgain(o.id)}
                  className="self-start"
                >
                  {t.showAgain}
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
