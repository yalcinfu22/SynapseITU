"use client";

// "Most fitting for me" (WBS-8.2, UC-07, UI-04; decisions D-EP-5, S1, S2, C2, EP-3).
// Opening the page is one run (FR-38). A reload or a back/forward of this page shows the
// stored result of the run, so it spends no run (FR-59). Page body only (WBS-14.4).
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { runAiSearch, type RunItem, type RunResult } from "@/lib/ai-search";
import { ApiRequestError } from "@/lib/api";
import { getCurrentUserId } from "@/lib/current-user";
import { requirementDetail } from "@/lib/eligibility";
import { LANG, texts } from "./texts";

const t = texts[LANG];

const STORAGE_PREFIX = "synapseitu.most-fitting.";
const MAX_AGE_MS = 15 * 60_000; // S1

type ErrorKind = "error" | "loginRequired" | "notVerified" | "forbidden" | "profileMissing";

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
  const [entry] = performance.getEntriesByType("navigation") as PerformanceNavigationTiming[];
  if (!entry || (entry.type !== "reload" && entry.type !== "back_forward")) return false;
  try {
    return new URL(entry.name).pathname === window.location.pathname;
  } catch {
    return false;
  }
}

/** S2: one entry for each user; nothing is kept when the user is not known. */
function readStored(userId: string): Stored | null {
  try {
    const stored = JSON.parse(sessionStorage.getItem(STORAGE_PREFIX + userId) ?? "null");
    if (!stored || typeof stored.at !== "string" || !Array.isArray(stored.result?.items)) return null;
    const age = Date.now() - new Date(stored.at).getTime();
    return age >= 0 && age <= MAX_AGE_MS ? (stored as Stored) : null;
  } catch {
    return null; // a damaged entry starts a new run
  }
}

function writeStored(userId: string, value: Stored): void {
  try {
    sessionStorage.setItem(STORAGE_PREFIX + userId, JSON.stringify(value));
  } catch {
    // Storage is full or blocked: the page still works without it.
  }
}

function errorKind(err: unknown): ErrorKind {
  if (!(err instanceof ApiRequestError)) return "error";
  if (err.status === 401) return "loginRequired";
  if (err.code === "not_verified") return "notVerified";
  if (err.code === "forbidden") return "forbidden";
  if (err.code === "profile_not_found") return "profileMissing";
  return "error";
}

function Result({ item, mode }: { item: RunItem; mode: RunResult["mode"] }) {
  const o = item.opportunity;
  return (
    <li className="rounded border p-4">
      <h3 className="font-semibold">{o.title}</h3>
      {o.institution && <p className="text-sm text-gray-600">{o.institution}</p>}
      {item.reason && <p className="mt-1">{item.reason}</p>}
      {(mode === "similarity" || mode === "full_text") && (
        <p className="mt-1 text-sm text-gray-600">{t.modeNote[mode]}</p>
      )}
      {item.missing_plus.length > 0 && (
        <div className="mt-2 text-sm">
          <p>{t.missingPlus}</p>
          <ul className="list-disc pl-5">
            {item.missing_plus.map((r) => (
              <li key={r.requirement_id}>
                {requirementDetail(r)} ({t.status[r.status as keyof typeof t.status] ?? r.status})
              </li>
            ))}
          </ul>
        </div>
      )}
    </li>
  );
}

function OutcomeMessage({ result }: { result: RunResult }) {
  if (result.outcome === "ok") return null;
  return (
    <p>
      {t.outcomes[result.outcome]}{" "}
      {result.outcome === "no_cv_summary" && (
        <Link href="/profile" className="underline">
          {t.addCv}
        </Link>
      )}
      {result.outcome === "empty_pool" && (
        <Link href="/search" className="underline">
          {t.openSearch}
        </Link>
      )}
    </p>
  );
}

export default function MostFittingPage() {
  const [state, setState] = useState<State>({ kind: "loading" });
  const started = useRef(false); // one run also when React runs the effect twice

  async function run() {
    setState({ kind: "loading" });
    const userId = getCurrentUserId();
    try {
      const result = await runAiSearch(crypto.randomUUID());
      const at = new Date().toISOString();
      if (result.outcome === "ok" && userId) writeStored(userId, { at, result });
      setState({ kind: "result", result, at });
    } catch (err) {
      setState({ kind: "failed", error: errorKind(err) });
    }
  }

  /** On open: show the stored result of this tab (S1, S2), or start a new run (FR-38). */
  function start() {
    const userId = getCurrentUserId();
    const stored = userId && cameBackToThisPage() ? readStored(userId) : null;
    if (stored) setState({ kind: "result", result: stored.result, at: stored.at });
    else void run();
  }

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    start();
    // Only on open: a new dependency must never start a second run (FR-59).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const fallback =
    state.kind === "result" && (state.result.mode === "similarity" || state.result.mode === "full_text");

  return (
    <main className="mx-auto w-full max-w-3xl px-4 py-8" aria-live="polite">
      <h1 className="mb-4 text-2xl font-semibold">{t.title}</h1>

      {state.kind === "loading" && <p>{t.loading}</p>}

      {state.kind === "failed" && (
        <div className="flex flex-col gap-2">
          <p>{t[state.error]}</p>
          {state.error === "profileMissing" && (
            <Link href="/profile" className="underline">
              {t.completeProfile}
            </Link>
          )}
          {state.error === "error" && (
            <button type="button" onClick={() => void run()} className="self-start rounded border px-3 py-1">
              {t.runAgain}
            </button>
          )}
        </div>
      )}

      {state.kind === "result" && (
        <>
          <div className="mb-4 flex items-center gap-3 text-sm text-gray-600">
            <span>
              {t.ranAt}: <time dateTime={state.at}>{new Date(state.at).toLocaleTimeString()}</time>
            </span>
            <button type="button" onClick={() => void run()} className="rounded border px-3 py-1">
              {t.runAgain}
            </button>
          </div>
          {fallback && <p className="mb-3 rounded bg-yellow-50 p-2 text-sm">{t.fallbackNotice}</p>}
          <OutcomeMessage result={state.result} />
          {state.result.outcome === "ok" && (
            <ol className="flex flex-col gap-3">
              {state.result.items.map((item) => (
                <Result key={item.opportunity.id} item={item} mode={state.result.mode} />
              ))}
            </ol>
          )}
        </>
      )}
    </main>
  );
}
