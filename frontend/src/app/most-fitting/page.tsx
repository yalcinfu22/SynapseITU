
"use client";

// "Most fitting for me" (WBS-8.2, UC-07, UI-04; decisions D-EP-5, S1, S2, C2, EP-3).
// Opening the page is one run (FR-38). A reload or a back/forward of this page shows the
// stored result of the run, so it spends no run (FR-59).
import Link from "next/link";
import { ConnectedDiscoverySection } from "@/components/discovery/connected-discovery";
import { useEffect, useRef, useState } from "react";
import { AI_SEARCH_STORAGE_PREFIX, type RunItem, type RunResult } from "@/lib/ai-search";
import { ApiRequestError } from "@/lib/api";
import { useAuth } from "@/components/auth-provider";
import { hideOpportunity, requirementDetail } from "@/lib/eligibility";
import type { ProfileOut } from "@/lib/profile";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/most-fitting";
import { commonTexts } from "@/i18n/resources/common";
import { authTexts } from "@/i18n/resources/auth";
import { dashboardTexts } from "@/i18n/resources/dashboard";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { InstitutionTile } from "@/components/ui/institution-tile";
import {
  LoadingState,
  EmptyState,
  ErrorState,
} from "@/components/ui/states";

const MAX_AGE_MS = 15 * 60_000; // S1

type ErrorKind =
  | "error"
  | "requestAlreadyClaimed"
  | "loginRequired"
  | "notVerified"
  | "forbidden"
  | "profileMissing";

/** `GET /credits/ai-allowance` (WBS-11.1): the runs left and the credit options (FR-59). */
interface Allowance {
  remaining_runs: number;
  credit_balance: number;
  extra_cv_adaptor_run_cost: number;
}

function isAllowance(value: unknown): value is Allowance {
  const v = value as Partial<Allowance> | null;
  return (
    typeof v?.remaining_runs === "number" &&
    typeof v.credit_balance === "number" &&
    typeof v.extra_cv_adaptor_run_cost === "number"
  );
}

type State =
  | { kind: "loading" }
  | { kind: "result"; result: RunResult; at: string }
  | { kind: "failed"; error: ErrorKind };

interface Stored {
  at: string;
  result: RunResult;
}

/** S1: the stored result is only for a reload or a back/forward of this page. */
function cameBackToThisPage(): boolean {
  const [entry] = performance.getEntriesByType(
    "navigation",
  ) as PerformanceNavigationTiming[];

  if (
    !entry ||
    (entry.type !== "reload" && entry.type !== "back_forward")
  ) {
    return false;
  }

  try {
    return new URL(entry.name).pathname === window.location.pathname;
  } catch {
    return false;
  }
}

/** S2: one entry for each user; nothing is kept when the user is not known. */
function readStored(userId: string): Stored | null {
  try {
    const stored = JSON.parse(
      sessionStorage.getItem(AI_SEARCH_STORAGE_PREFIX + userId) ?? "null",
    );

    if (
      !stored ||
      typeof stored.at !== "string" ||
      !Array.isArray(stored.result?.items)
    ) {
      return null;
    }

    const age = Date.now() - new Date(stored.at).getTime();

    return age >= 0 && age <= MAX_AGE_MS
      ? (stored as Stored)
      : null;
  } catch {
    return null; // a damaged entry starts a new run
  }
}

function writeStored(userId: string, value: Stored): void {
  try {
    sessionStorage.setItem(
      AI_SEARCH_STORAGE_PREFIX + userId,
      JSON.stringify(value),
    );
  } catch {
    // Storage is full or blocked: the page still works without it.
  }
}

function errorKind(err: unknown): ErrorKind {
  if (!(err instanceof ApiRequestError)) return "error";
  if (err.status === 409 && err.code === "ai_search_request_already_claimed") {
    return "requestAlreadyClaimed";
  }
  if (err.status === 401 || err.code === "browser_session_changed") return "loginRequired";
  if (err.code === "not_verified") return "notVerified";
  if (err.code === "forbidden") return "forbidden";
  if (err.code === "profile_not_found") return "profileMissing";

  return "error";
}

const MAIN = "mx-auto w-full max-w-6xl px-4 py-6 sm:px-6";
const PANEL = "rounded-[10px] border border-[var(--border)] bg-[var(--surface)]";

function Result({
  item,
  rank,
  mode,
  hideDisabled,
  onHide,
}: {
  item: RunItem;
  rank: number;
  mode: RunResult["mode"];
  hideDisabled: boolean;
  onHide: () => void;
}) {
  const { language } = useLanguage();
  const t = texts[language];

  const o = item.opportunity;

  return (
    <li
      className="rise relative flex gap-3 border-b border-hairline px-4 py-4 last:border-b-0 sm:px-5"
      style={{ animationDelay: `${Math.min(rank, 6) * 40}ms` }}
    >
      {/* The order of the list gives the rank to assistive technology. */}
      <span aria-hidden="true" className="w-5 shrink-0 pt-3 text-center font-bold text-[var(--primary)] tabular-nums">
        {rank}
      </span>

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

        {o.institution && (
          <p className="text-sm">
            {o.institution}
          </p>
        )}

        {item.reason && (
          <div className="mt-2.5 flex gap-2.5 rounded-lg bg-[#f3f6fa] px-3 py-2.5">
            <Icon name="bulb" className="mt-0.5 size-[1.1rem] text-[#7d5f2a]" />
            <div className="min-w-0">
              <p className="text-xs font-semibold text-[#4a5a6e]">{t.why}</p>
              <p className="mt-0.5 text-sm leading-relaxed">
                {item.reason}
              </p>
            </div>
          </div>
        )}

        {(mode === "similarity" || mode === "full_text") && (
          <p className="mt-2 text-sm text-[var(--muted)]">
            {t.modeNote[mode]}
          </p>
        )}

        {item.missing_plus.length > 0 && (
          <div className="mt-3 text-sm">
            <p className="font-semibold">
              {t.missingPlus}
            </p>

            <ul className="mt-1.5 flex flex-wrap gap-1.5">
              {item.missing_plus.map((r) => (
                <li
                  key={r.requirement_id}
                  className="rounded-full border border-[#c3cbd5] px-2.5 py-0.5 text-[0.8125rem]"
                >
                  {requirementDetail(r)}{" "}
                  <span className="text-[var(--muted)]">
                    ({t.status[r.status as keyof typeof t.status] ??
                      r.status})
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      <button
        type="button"
        aria-label={t.notInterested}
        title={t.notInterested}
        disabled={hideDisabled}
        onClick={onHide}
        className="absolute top-2.5 right-2.5 flex size-11 items-center justify-center rounded-full text-[var(--muted)] transition-colors hover:bg-[var(--surface-hover)] hover:text-[var(--foreground)] disabled:opacity-50"
      >
        <Icon name="cross" className="size-5" />
      </button>
    </li>
  );
}

/** While the ranking runs: the two stars of the AI symbol turn slowly around themselves. */
function RankingLoader({ message }: { message: string }) {
  return (
    <div role="status" className={`${PANEL} flex items-center gap-3 px-5 py-4`}>
      <svg
        aria-hidden="true"
        focusable="false"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.9"
        strokeLinejoin="round"
        className="turning-stars size-7 shrink-0 text-[var(--primary)]"
      >
        <path d="M10 3.5c.6 3.6 2.4 5.4 6 6-3.6.6-5.4 2.4-6 6-.6-3.6-2.4-5.4-6-6 3.6-.6 5.4-2.4 6-6z" />
        <path d="M18 14.5c.3 1.6 1 2.3 2.5 2.5-1.5.3-2.2 1-2.5 2.5-.3-1.5-1-2.2-2.5-2.5 1.5-.2 2.2-.9 2.5-2.5z" />
      </svg>
      <p>{message}</p>
    </div>
  );
}

/** Profile progress beside the ranking: it decides what the ranking can use. */
function ProfileCard({ profile }: { profile: ProfileOut | null }) {
  const { language } = useLanguage();
  const t = dashboardTexts[language];
  const completeness = profile?.completeness;

  return (
    <aside aria-labelledby="profile-card-title" className={`${PANEL} overflow-hidden`}>
      <div aria-hidden="true" className="h-12 bg-navy" />

      <div className="flex flex-col gap-3 px-4 pb-4">
        <span
          aria-hidden="true"
          className="relative -mt-8 flex size-16 items-center justify-center rounded-full border-4 border-[var(--surface)] bg-gold text-navy"
        >
          <Icon name="user" className="size-8" />
        </span>
        <h2 id="profile-card-title" className="font-semibold">{t.profile}</h2>

        {completeness && (
          <>
            <p className="flex items-baseline justify-between gap-2 text-sm">
              <span className="text-2xl font-semibold tabular-nums">{completeness.percentage}%</span>
              <span className="text-[var(--muted)] tabular-nums">
                {completeness.completed_sections}/{completeness.total_sections}
              </span>
            </p>
            <progress
              className="h-2 w-full accent-[var(--primary)]"
              aria-label={t.profile}
              value={completeness.percentage}
              max={100}
            />
            <p className="text-sm text-[var(--muted)]">
              {completeness.percentage === 100 ? t.profileComplete : t.profileIncomplete}
            </p>
          </>
        )}

        <Link href="/profile" className="text-action text-sm">{t.editProfile}</Link>
      </div>
    </aside>
  );
}

function isProfile(value: unknown): value is ProfileOut {
  const c = (value as Partial<ProfileOut> | null)?.completeness;
  return (
    typeof c?.percentage === "number" &&
    typeof c.completed_sections === "number" &&
    typeof c.total_sections === "number"
  );
}

function OutcomeMessage({ result }: { result: RunResult }) {
  const { language } = useLanguage();
  const t = texts[language];

  if (result.outcome === "ok") return null;

  // An empty pool has two causes: nothing is eligible, or the student hid all of it (#139).
  const hiddenEligible =
    result.outcome === "empty_pool" ? (result.hidden_eligible ?? 0) : 0;

  if (hiddenEligible > 0) {
    return (
      <EmptyState message={`${t.allHidden} ${hiddenEligible}`}>
        <Link
          href="/search#hidden"
          className="text-action"
        >
          {t.openHidden}
        </Link>
      </EmptyState>
    );
  }

  return (
    <EmptyState message={t.outcomes[result.outcome]}>
      {result.outcome === "no_cv_summary" && (
        <Link
          href="/profile"
          className="text-action"
        >
          {t.addCv}
        </Link>
      )}

      {result.outcome === "empty_pool" && (
        <Link
          href="/search"
          className="text-action"
        >
          {t.openSearch}
        </Link>
      )}
    </EmptyState>
  );
}

export default function MostFittingPage() {
  const { user, ready } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];
  const denial = !user ? t.loginRequired : user.suspended || user.role !== "student" ? t.forbidden : !user.verified ? t.notVerified : null;
  if (!ready || denial) return <main id="main-content" tabIndex={-1} className={MAIN}>
    {!ready ? <LoadingState message={t.loading} /> : <EmptyState message={denial!}>
      <Link href="/account" className="text-action">{authTexts[language].account}</Link>
    </EmptyState>}
  </main>;
  if (!user) return null;
  return <MostFittingSearch key={`${user.sessionGeneration}:${user.id}`} userId={user.id} />;
}

function MostFittingSearch({ userId }: { userId: string }) {
  const { run: withSession, request } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];
  const common = commonTexts[language];

  const [state, setState] = useState<State>({
    kind: "loading",
  });

  const started = useRef(false); // one run also when React runs the effect twice

  const active = useRef(false);
  useEffect(() => {
    active.current = true;
    return () => { active.current = false; };
  }, []);

  // "Run again" keeps the current result on screen while the new run works, so the page
  // does not empty and fill again.
  const [rerunning, setRerunning] = useState(false);

  // A run and a hide never work at the same time: the answer of a run that started before
  // a hide would bring the hidden card back. The buttons are disabled, and this mark also
  // stops a second start before the page is drawn again.
  const working = useRef(false);

  async function run() {
    if (working.current) return;
    working.current = true;
    try {
      await runNow();
    } finally {
      working.current = false;
    }
  }

  async function runNow() {
    if (state.kind === "result") setRerunning(true);
    else setState({ kind: "loading" });

    try {
      await withSession((session) => session.runAiSearch(crypto.randomUUID(), (result) => {
        if (!active.current) return;
        const at = new Date().toISOString();
        if (result.outcome === "ok") writeStored(userId, { at, result });
        setRerunning(false);
        setState({ kind: "result", result, at });
      }, language));
    } catch (err) {
      if (!active.current) return;
      setRerunning(false);
      setState({
        kind: "failed",
        error: errorKind(err),
      });
    }
  }

  // "Not interested" (#139): the card leaves the shown and the stored result. The request
  // starts no run, so the monthly allowance does not change (FR-59).
  const [hiding, setHiding] = useState<{ busy: boolean; failed: boolean }>({
    busy: false,
    failed: false,
  });

  // After a hide the pressed button is gone, so the focus moves to the title at the same
  // place in the list, or to the page heading when the list is empty.
  const listRef = useRef<HTMLOListElement>(null);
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

  async function hide(id: string) {
    if (working.current) return;
    working.current = true;
    try {
      await hideNow(id);
    } finally {
      working.current = false;
    }
  }

  async function hideNow(id: string) {
    setHiding({ busy: true, failed: false });
    const index = state.kind === "result"
      ? state.result.items.findIndex((i) => i.opportunity.id === id)
      : -1;

    try {
      await hideOpportunity(request, id);
      if (!active.current) return;
      pendingFocus.current = Math.max(index, 0);

      setState((s) => {
        if (s.kind !== "result") return s;
        const items = s.result.items.filter((i) => i.opportunity.id !== id);
        return { ...s, result: { ...s.result, items } };
      });

      const stored = readStored(userId);
      if (stored) {
        const items = stored.result.items.filter((i) => i.opportunity.id !== id);
        writeStored(userId, { ...stored, result: { ...stored.result, items } });
      }

      setHiding({ busy: false, failed: false });
    } catch {
      if (active.current) setHiding({ busy: false, failed: true });
    }
  }

  /** On open: show the stored result of this tab (S1, S2), or start a new run (FR-38). */
  function start() {
    const stored = cameBackToThisPage() ? readStored(userId) : null;

    if (stored) {
      setState({
        kind: "result",
        result: stored.result,
        at: stored.at,
      });
    } else {
      void run();
    }
  }

  useEffect(() => {
    if (started.current) return;

    started.current = true;
    start();

    // Only on open: a new dependency must never start a second run (FR-59).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // After each answer: the runs left and the credits (FR-59). The line is extra information,
  // so a failed read shows nothing and is not an error of the page.
  const [allowance, setAllowance] = useState<Allowance | null>(null);
  const answeredAt = state.kind === "result" ? state.at : null;
  useEffect(() => {
    if (answeredAt === null) return;
    let current = true;
    request<unknown>("/credits/ai-allowance")
      .then((body) => {
        if (current) setAllowance(isAllowance(body) ? body : null);
      })
      .catch(() => {
        if (current) setAllowance(null);
      });
    return () => {
      current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [answeredAt]);

  // After the first answer: the profile progress beside the ranking. Like the allowance
  // line it is extra information, so a failed read only leaves out the numbers.
  const [profile, setProfile] = useState<ProfileOut | null>(null);
  const [glint, setGlint] = useState(0);
  const profileRead = useRef(false);
  useEffect(() => {
    if (answeredAt === null || profileRead.current) return;
    profileRead.current = true;
    request<unknown>("/profiles/me")
      .then((body) => {
        if (active.current) setProfile(isProfile(body) ? body : null);
      })
      .catch(() => {
        if (active.current) setProfile(null);
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [answeredAt]);

  const fallback =
    state.kind === "result" &&
    (state.result.mode === "similarity" ||
      state.result.mode === "full_text");

  return (
    <main
      id="main-content"
      tabIndex={-1}
      className={MAIN}
    >
      {/* The ranking comes first for reading order; wide screens show the profile at the left. */}
      <div className="grid items-start gap-6 lg:grid-cols-[15rem_minmax(0,1fr)_17.5rem]">
        <div className="flex min-w-0 flex-col gap-4 lg:col-start-2 lg:row-start-1">
          <section className={`${PANEL} p-4 sm:p-5`}>
            <h1 ref={headingRef} tabIndex={-1} className="text-xl font-semibold sm:text-2xl">
              {t.title}
            </h1>

            <p className="mt-1 text-sm text-[var(--muted)]">{t.intro}</p>

            {state.kind === "result" && (
              <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-hairline pt-4">
                <div className="flex flex-col gap-0.5 text-sm text-[var(--muted)]">
                  <span>
                    {t.ranAt}:{" "}
                    <time dateTime={state.at}>
                      {new Date(state.at).toLocaleTimeString(
                        language === "tr" ? "tr-TR" : "en-GB",
                      )}
                    </time>
                  </span>

                  {allowance && (
                    <p data-testid="ai-allowance">
                      {t.allowance.runsLeft} {allowance.remaining_runs} · {t.allowance.credits}{" "}
                      {allowance.credit_balance}
                      {state.result.outcome === "limit_reached" &&
                        ` · ${t.allowance.extraRunCost} ${allowance.extra_cv_adaptor_run_cost}`}
                    </p>
                  )}
                </div>

                <Button
                  variant="secondary"
                  disabled={rerunning || hiding.busy}
                  onClick={() => {
                    setGlint((value) => value + 1);
                    void run();
                  }}
                >
                  {rerunning
                    ? <Icon name="spark" className="turning-stars" />
                    : <Icon key={glint} name="spark" className={glint ? "spark-pop" : ""} />}
                  {t.runAgain}
                </Button>
              </div>
            )}
          </section>

          <p role="status" className="sr-only">
            {state.kind === "result" &&
            state.result.outcome === "ok" &&
            state.result.items.length > 0
              ? `${common.resultsCount} ${state.result.items.length}`
              : ""}
          </p>

          {state.kind === "loading" && <RankingLoader message={t.loading} />}

          {state.kind === "failed" && (
            <>
              {state.error === "error" ? (
                <ErrorState message={t.error}>
                  <Button
                    variant="secondary"
                    className="self-start"
                    onClick={() => void run()}
                  >
                    {t.runAgain}
                  </Button>
                </ErrorState>
              ) : (
                <EmptyState message={t[state.error]}>
                  {state.error === "profileMissing" && (
                    <Link href="/profile" className="text-action">
                      {t.completeProfile}
                    </Link>
                  )}
                </EmptyState>
              )}
            </>
          )}

          {rerunning && <RankingLoader message={t.loading} />}

          {state.kind === "result" && (
            <div
              aria-busy={rerunning}
              // While a new run works, the old result takes no click and no focus.
              inert={rerunning}
              className={`flex flex-col gap-4 transition-opacity motion-reduce:transition-none ${rerunning ? "opacity-50" : ""}`}
            >
              {fallback && (
                <p
                  role="status"
                  className="flex items-start gap-2.5 rounded-[10px] border border-[#e9d9b0] bg-[var(--warning-background)] px-4 py-3 text-sm text-[var(--warning-foreground)]"
                >
                  <Icon name="info" className="mt-0.5 size-5" />
                  <span>{t.fallbackNotice}</span>
                </p>
              )}

              <OutcomeMessage result={state.result} />

              {hiding.failed && <ErrorState message={t.hideError} />}

              {/* The student hid every card of this run. */}
              {state.result.outcome === "ok" && state.result.items.length === 0 && (
                <EmptyState message={t.allHiddenHere}>
                  <Link href="/search#hidden" className="text-action">
                    {t.openHidden}
                  </Link>
                </EmptyState>
              )}

              {state.result.outcome === "ok" && state.result.items.length > 0 && (
                <div className={`${PANEL} overflow-hidden`}>
                  <ol ref={listRef}>
                    {state.result.items.map((item, index) => (
                      <Result
                        key={item.opportunity.id}
                        item={item}
                        rank={index + 1}
                        mode={state.result.mode}
                        hideDisabled={hiding.busy || rerunning}
                        onHide={() => void hide(item.opportunity.id)}
                      />
                    ))}
                  </ol>
                </div>
              )}
            </div>
          )}
          <ConnectedDiscoverySection />
        </div>

        <div className="min-w-0 lg:col-start-1 lg:row-start-1">
          <ProfileCard profile={profile} />
        </div>

        <aside aria-labelledby="how-title" className={`${PANEL} p-4 lg:col-start-3 lg:row-start-1`}>
          <h2 id="how-title" className="font-semibold">{t.howTitle}</h2>
          <p className="mt-1.5 text-sm leading-relaxed text-[#4a5a6e]">{t.howText}</p>
        </aside>
      </div>
    </main>
  );
}
