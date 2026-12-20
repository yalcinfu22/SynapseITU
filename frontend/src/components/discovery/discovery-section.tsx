"use client";

import Link from "next/link";
import {
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { StatusBadge } from "@/components/ui/status-badge";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/ui/states";

import { useLanguage } from "@/i18n/language-provider";
import { discoveryTexts } from "@/i18n/resources/discovery";
import { ApiRequestError } from "@/lib/api";
import {
  runDiscovery,
  type DiscoveryAction,
  type DiscoveryItem,
  type DiscoveryResult,
} from "@/lib/discovery";
import {
  useDiscoveryTransport,
  type DiscoveryCapability,
} from "@/lib/discovery-transport";

// Provisional browser waiting budget, not the backend embedding
// deadline or an approved end-to-end performance threshold.
const DISCOVERY_UI_TIMEOUT_MS = 30_000;

function restoreMainFocus(section: HTMLElement | null) {
  if (!section?.contains(document.activeElement)) return;

  const main = section.closest("main#main-content");

  if (main instanceof HTMLElement && main.isConnected) {
    main.focus();
  }
}

type State =
  | { kind: "idle" }
  | { kind: "loading"; action: DiscoveryAction }
  | { kind: "result"; result: DiscoveryResult }
  | { kind: "failed"; action: DiscoveryAction }
  | { kind: "hidden" };

function formatDeadline(value: string, language: "tr" | "en") {
  // A timezone-free datetime is not interpreted as a different
  // instant. Preserve its original wall-clock representation.
  if (!/(?:Z|[+-]\d{2}:\d{2})$/.test(value)) {
    return value.replace("T", " ");
  }

  return new Intl.DateTimeFormat(
    language === "tr" ? "tr-TR" : "en-GB",
    {
      dateStyle: "medium",
      timeStyle: "short",
    },
  ).format(new Date(value));
}

function DiscoveryCard({
  item,
}: {
  item: DiscoveryItem;
}) {
  const { language } = useLanguage();
  const t = discoveryTexts[language];

  return (
    <Card as="li">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3 className="min-w-0 flex-1 font-semibold wrap-break-word">
          <Link
            href={item.link}
            prefetch={false}
            className="text-[var(--primary)] underline"
          >
            {item.title}
          </Link>
        </h3>

        <StatusBadge
          tone={item.status === "open" ? "success" : "neutral"}
        >
          {t.status[item.status]}
        </StatusBadge>
      </div>

      <p className="mt-2 text-sm text-[var(--muted)]">
        {item.institution}
      </p>

      {item.deadline !== null && (
        <p className="mt-2 text-sm text-[var(--muted)]">
          {t.deadline}:{" "}
          <time dateTime={item.deadline}>
            {formatDeadline(item.deadline, language)}
          </time>
        </p>
      )}
    </Card>
  );
}

function DiscoveryResults({
  result,
}: {
  result: DiscoveryResult;
}) {
  const { language } = useLanguage();
  const t = discoveryTexts[language];

  return (
    <div className="flex min-w-0 flex-col gap-3">
      {result.mode !== null && (
        <p role="status" className="text-sm text-[var(--muted)]">
          {t.mode[result.mode]}
        </p>
      )}

      {result.coverage_degraded && (
        <p
          role="status"
          className="rounded-lg bg-[var(--warning-background)] p-3 text-sm text-[var(--warning-foreground)]"
        >
          {t.degraded}
        </p>
      )}

      {result.outcome === "ok" && (
        <>
          <p role="status" className="sr-only">
            {t.results} {result.items.length}
          </p>

          <ol className="flex min-w-0 flex-col gap-3">
            {result.items.map((item) => (
              <DiscoveryCard
                key={item.opportunity_id}
                item={item}
              />
            ))}
          </ol>
        </>
      )}

      {result.outcome === "empty" && (
        <EmptyState
          message={
            result.coverage_degraded
              ? t.degradedEmpty
              : t.empty
          }
        />
      )}

      {(result.outcome === "no_cv_summary" ||
        result.outcome === "no_interests") && (
        <EmptyState
          message={
            result.outcome === "no_cv_summary"
              ? t.noSummary
              : t.noInterests
          }
        >
          <Link
            href="/profile"
            prefetch={false}
            className="font-medium text-[var(--primary)] underline"
          >
            {t.openProfile}
          </Link>
        </EmptyState>
      )}
    </div>
  );
}

function ActiveDiscoverySection({
  capability,
}: {
  capability: DiscoveryCapability;
}) {
  const { language } = useLanguage();
  const t = discoveryTexts[language];
  const headingId = useId();

  const [state, setState] = useState<State>({
    kind: "idle",
  });

  const active = useRef(false);
  const pending = useRef<AbortController | null>(null);
  const hidden = useRef(false);

  const sectionRef = useRef<HTMLElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);

  useLayoutEffect(() => {
    active.current = true;

    // Capture the mounted element so cleanup does not depend on
    // a ref that React may subsequently detach.
    const section = sectionRef.current;

    return () => {
      // Invalidate the old continuation before aborting it.
      active.current = false;

      const controller = pending.current;
      pending.current = null;

      controller?.abort();

      restoreMainFocus(section);
    };
  }, []);

  function hideSection() {
    hidden.current = true;

    // Move focus before React removes the section from the DOM.
    // Never move focus belonging to another part of the page.
    restoreMainFocus(sectionRef.current);

    setState({ kind: "hidden" });
  }

  async function run(action: DiscoveryAction) {
    // A synchronous guard also covers clicks before a render.
    if (
      !active.current ||
      hidden.current ||
      pending.current !== null
    ) {
      return;
    }

    const controller = new AbortController();
    pending.current = controller;

    const current = () =>
      active.current &&
      pending.current === controller &&
      !controller.signal.aborted;

    // Keep keyboard focus on a stable element before disabling
    // buttons or removing previous result links / retry controls.
    if (sectionRef.current?.contains(document.activeElement)) {
      headingRef.current?.focus();
    }

    // Never keep a prior result while a fresh search is pending.
    setState({ kind: "loading", action });

    const timeout = setTimeout(() => {
      if (!current()) return;

      // Retire this request before cancellation can trigger any
      // continuation. An explicit retry receives a new controller.
      pending.current = null;

      setState({ kind: "failed", action });

      controller.abort();
    }, DISCOVERY_UI_TIMEOUT_MS);

    const clearDeadline = () => clearTimeout(timeout);

    controller.signal.addEventListener(
      "abort",
      clearDeadline,
      { once: true },
    );

    try {
      const result = await runDiscovery(
        capability,
        action,
        controller.signal,
      );

      if (!current()) return;

      if (result.outcome === "switch_off") {
        hideSection();
        return;
      }

      setState({ kind: "result", result });
    } catch (error) {
      if (!current()) return;

      if (
        error instanceof ApiRequestError &&
        (error.status === 401 ||
          error.status === 403 ||
          (error.status === 409 &&
            error.code === "browser_session_changed"))
      ) {
        hideSection();
        return;
      }

      // No backend error messages, response values or stack traces.
      setState({ kind: "failed", action });
    } finally {
      clearDeadline();

      controller.signal.removeEventListener(
        "abort",
        clearDeadline,
      );

      if (pending.current === controller) {
        pending.current = null;
      }
    }
  }

  if (state.kind === "hidden") return null;

  const loading = state.kind === "loading";

  return (
    <section
      ref={sectionRef}
      aria-labelledby={headingId}
      className="mt-8 flex min-w-0 flex-col gap-4 border-t border-[var(--border)] pt-6"
    >
      <h2
        ref={headingRef}
        id={headingId}
        tabIndex={-1}
        className="text-xl font-semibold"
      >
        {t.title}
      </h2>

      <p className="text-sm text-[var(--muted)]">
        {t.introduction}
      </p>

      <div className="flex min-w-0 flex-col gap-2 sm:flex-row sm:flex-wrap">
        <Button
          variant="secondary"
          disabled={loading}
          busy={loading && state.action === "summary"}
          onClick={() => void run("summary")}
        >
          {t.searchSummary}
        </Button>

        <Button
          variant="secondary"
          disabled={loading}
          busy={loading && state.action === "interests"}
          onClick={() => void run("interests")}
        >
          {t.searchInterests}
        </Button>
      </div>

      {state.kind === "loading" && (
        <LoadingState message={t.loading} />
      )}

      {state.kind === "failed" && (
        <ErrorState message={t.unavailable}>
          <Button
            variant="secondary"
            className="self-start"
            onClick={() => void run(state.action)}
          >
            {t.retry}
          </Button>
        </ErrorState>
      )}

      {state.kind === "result" && (
        <DiscoveryResults result={state.result} />
      )}
    </section>
  );
}

export function DiscoverySection() {
  const capability = useDiscoveryTransport();

  // The default application has no authorized transport.
  // No UI, requests or fallback to the main API are installed.
  if (capability === null || !capability.sessionKey.trim()) {
    return null;
  }

  // A different authorization generation retires the entire
  // previous section, including state and pending requests.
  return (
    <ActiveDiscoverySection
      key={capability.sessionKey}
      capability={capability}
    />
  );
}
