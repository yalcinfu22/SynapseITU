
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
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/most-fitting";
import { commonTexts } from "@/i18n/resources/common";
import { authTexts } from "@/i18n/resources/auth";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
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

function Result({
  item,
  mode,
  hideDisabled,
  onHide,
}: {
  item: RunItem;
  mode: RunResult["mode"];
  hideDisabled: boolean;
  onHide: () => void;
}) {
  const { language } = useLanguage();
  const t = texts[language];

  const o = item.opportunity;

  return (
    <Card as="li">
      <h2 className="font-semibold">
        {/* The opportunity's page is where the student applies (FR-30). */}
        <Link href={`/opportunities/${o.id}`} className="text-[var(--primary)] underline">
          {o.title}
        </Link>
      </h2>

      {o.institution && (
        <p className="mt-1 text-sm text-[var(--muted)]">
          {o.institution}
        </p>
      )}

      {item.reason && (
        <p className="mt-3">
          {item.reason}
        </p>
      )}

      {(mode === "similarity" || mode === "full_text") && (
        <p className="mt-3 text-sm text-[var(--muted)]">
          {t.modeNote[mode]}
        </p>
      )}

      {item.missing_plus.length > 0 && (
        <div className="mt-3 text-sm">
          <p className="font-medium">
            {t.missingPlus}
          </p>

          <ul className="mt-1 list-disc pl-5">
            {item.missing_plus.map((r) => (
              <li key={r.requirement_id}>
                {requirementDetail(r)} (
                {t.status[r.status as keyof typeof t.status] ??
                  r.status}
                )
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="mt-3">
        <Button variant="secondary" disabled={hideDisabled} onClick={onHide}>
          {t.notInterested}
        </Button>
      </div>
    </Card>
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
          className="font-medium text-[var(--primary)] underline"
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
          className="font-medium text-[var(--primary)] underline"
        >
          {t.addCv}
        </Link>
      )}

      {result.outcome === "empty_pool" && (
        <Link
          href="/search"
          className="font-medium text-[var(--primary)] underline"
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
  if (!ready || denial) return <main id="main-content" tabIndex={-1} className="p-6">
    {!ready ? <LoadingState message={t.loading} /> : <EmptyState message={denial!}>
      <Link href="/account" className="underline">{authTexts[language].account}</Link>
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

  async function run() {
    setState({ kind: "loading" });

    try {
      await withSession((session) => session.runAiSearch(crypto.randomUUID(), (result) => {
        if (!active.current) return;
        const at = new Date().toISOString();
        if (result.outcome === "ok") writeStored(userId, { at, result });
        setState({ kind: "result", result, at });
      }, language));
    } catch (err) {
      if (!active.current) return;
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

  async function hide(id: string) {
    setHiding({ busy: true, failed: false });

    try {
      await hideOpportunity(request, id);
      if (!active.current) return;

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

  const fallback =
    state.kind === "result" &&
    (state.result.mode === "similarity" ||
      state.result.mode === "full_text");

  return (
    <main
      id="main-content"
      tabIndex={-1}
      className="mx-auto w-full max-w-3xl px-4 py-8 sm:px-6"
    >
      <h1 className="mb-6 text-2xl font-semibold sm:text-3xl">
        {t.title}
      </h1>

      {state.kind === "result" && allowance && (
        <p data-testid="ai-allowance" className="mb-4 text-sm text-[var(--muted-foreground)]">
          {t.allowance.runsLeft} {allowance.remaining_runs} · {t.allowance.credits}{" "}
          {allowance.credit_balance}
          {state.result.outcome === "limit_reached" &&
            ` · ${t.allowance.extraRunCost} ${allowance.extra_cv_adaptor_run_cost}`}
        </p>
      )}

      <p role="status" className="sr-only">
        {state.kind === "result" &&
        state.result.outcome === "ok" &&
        state.result.items.length > 0
          ? `${common.resultsCount} ${state.result.items.length}`
          : ""}
      </p>

      {state.kind === "loading" && (
        <LoadingState message={t.loading} />
      )}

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
                <Link
                  href="/profile"
                  className="font-medium text-[var(--primary)] underline"
                >
                  {t.completeProfile}
                </Link>
              )}
            </EmptyState>
          )}
        </>
      )}

      {state.kind === "result" && (
        <>
          <Card className="mb-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="text-sm text-[var(--muted)]">
                {t.ranAt}:{" "}
                <time dateTime={state.at}>
                  {new Date(state.at).toLocaleTimeString(
                    language === "tr" ? "tr-TR" : "en-GB",
                  )}
                </time>
              </span>

              <Button
                variant="secondary"
                onClick={() => void run()}
              >
                {t.runAgain}
              </Button>
            </div>
          </Card>

          {fallback && (
            <p
              role="status"
              className="mb-4 rounded-lg bg-[var(--warning-background)] p-3 text-sm text-[var(--warning-foreground)]"
            >
              {t.fallbackNotice}
            </p>
          )}

          <OutcomeMessage result={state.result} />

          {hiding.failed && <ErrorState message={t.hideError} />}

          {state.result.outcome === "ok" && (
            <ol className="flex flex-col gap-3">
              {state.result.items.map((item) => (
                <Result
                  key={item.opportunity.id}
                  item={item}
                  mode={state.result.mode}
                  hideDisabled={hiding.busy}
                  onHide={() => void hide(item.opportunity.id)}
                />
              ))}
            </ol>
          )}
        </>
      )}
      <ConnectedDiscoverySection />
    </main>
  );
}
