"use client";

import { useEffect, useRef, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { requirementText } from "@/components/opportunity-requirements";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { StatusBadge } from "@/components/ui/status-badge";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/cv-adaptor";
import { texts as opportunityTexts } from "@/i18n/resources/opportunities";
import type {
  Adaptation,
  AdaptationRequest,
  Decision,
  Preflight,
} from "@/lib/cv-adaptor";
import type { Opportunity } from "@/lib/opportunities";
import { ApiRequestError } from "@/lib/api";

type State =
  | { kind: "idle" }
  | { kind: "failed" }
  | { kind: "offer"; intent: AdaptationRequest; offer: Preflight }
  | { kind: "uncertain"; intent: AdaptationRequest }
  | { kind: "result"; record: Adaptation; needsReload: boolean };

function isNonNegativeInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

function readBalance(value: unknown): number | null {
  if (typeof value !== "object" || value === null || !("credit_balance" in value)) {
    return null;
  }

  return isNonNegativeInteger(value.credit_balance) ? value.credit_balance : null;
}

export function CvAdaptorPanel({ opportunity }: { opportunity: Opportunity }) {
  const { user, ready } = useAuth();

  if (
    !ready || !user || user.role !== "student" ||
    !user.verified || user.suspended || opportunity.status === "draft"
  ) return null;

  return (
    <Panel
      key={`${user.id}:${user.sessionGeneration}:${opportunity.id}`}
      opportunity={opportunity}
      studentId={user.id}
      generation={user.sessionGeneration}
    />
  );
}

function Panel({
  opportunity,
  studentId,
  generation,
}: {
  opportunity: Opportunity;
  studentId: string;
  generation: number;
}) {
  const { request, isCurrentIdentity, run } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];

  const [state, setState] = useState<State>({ kind: "idle" });
  const [busy, setBusy] = useState(false);
  const [downloadFailed, setDownloadFailed] = useState(false);
  const [paidBalance, setPaidBalance] = useState<number | "unavailable" | null>(null);

  const active = useRef(false);
  const running = useRef(false);

  useEffect(() => {
    active.current = true;
    return () => { active.current = false; };
  }, []);

  function current() {
    return active.current &&
      isCurrentIdentity(studentId, generation, "student");
  }

  async function perform(
    operation: () => Promise<void>,
    failure: (error: unknown) => void,
  ) {
    if (running.current || !current()) return;

    running.current = true;
    setBusy(true);

    try {
      await operation();
    } catch (error) {
      if (current()) failure(error);
    } finally {
      running.current = false;
      if (current()) setBusy(false);
    }
  }

  function check() {
    const intent = {
      opportunity_id: opportunity.id,
      key: crypto.randomUUID(),
    };

    void perform(async () => {
      const offer = await request<Preflight>(
        "/cv-adaptations/preflight",
        { method: "POST", body: intent },
      );

      if (current()) setState({ kind: "offer", intent, offer });
    }, () => setState({ kind: "failed" }));
  }

  function generate(intent: AdaptationRequest) {
    void perform(async () => {
      const record = await request<Adaptation>("/cv-adaptations", {
        method: "POST",
        body: intent,
        timeoutMs: 150_000,
      });

      if (record.opportunity_id !== opportunity.id) {
        throw new Error("Unexpected adaptation.");
      }

      if (!current()) return;

      setState({ kind: "result", record, needsReload: false });
      setPaidBalance(null);

      // A completed paid run stays successful even if refreshing the balance fails.
      // Read the authoritative balance; never subtract the price from the old quote.
      if (intent.confirmed_cost !== undefined) {
        try {
          const allowance = await request<unknown>("/credits/ai-allowance");
          if (current()) setPaidBalance(readBalance(allowance) ?? "unavailable");
        } catch {
          if (current()) setPaidBalance("unavailable");
        }
      }
    }, (error) => {
      if (error instanceof ApiRequestError && [
        "confirmation_required",
        "insufficient_credits",
        "switch_off",
        "no_cv",
        "consent_required",
        "opportunity_unavailable",
        "no_requirements",
        "invalid_requirements",
        "adaptation_context_changed",
        "adaptation_not_found",
      ].includes(error.code)) {
        setState({ kind: "failed" });
        return;
      }

      setState({ kind: "uncertain", intent });
    });
  }

  async function read(id: string) {
    const record = await request<Adaptation>(
      `/cv-adaptations/${encodeURIComponent(id)}`,
    );

    if (record.id !== id || record.opportunity_id !== opportunity.id) {
      throw new Error("Unexpected adaptation.");
    }

    if (current()) {
      setState({ kind: "result", record, needsReload: false });
    }
  }

  function decide(
    record: Adaptation,
    ordinal: number,
    decision: Exclude<Decision, "pending">,
  ) {
    void perform(async () => {
      await request(
        `/cv-adaptations/${encodeURIComponent(record.id)}/suggestions/${ordinal}`,
        { method: "PATCH", body: { decision } },
      );

      if (current()) await read(record.id);
    }, () => setState({ kind: "result", record, needsReload: true }));
  }

  function reload(record: Adaptation) {
    void perform(
      () => read(record.id),
      () => setState({ kind: "result", record, needsReload: true }),
    );
  }

  function download(record: Adaptation) {
    void perform(async () => {
      setDownloadFailed(false);

      await run(async (session) => {
        const file = await session.downloadCvAdaptation(record.id);

        if (!current()) return;

        const url = URL.createObjectURL(file.blob);
        const anchor = document.createElement("a");

        anchor.href = url;
        anchor.download = file.filename;
        anchor.rel = "noopener noreferrer";

        document.body.appendChild(anchor);

        try {
          anchor.click();
        } finally {
          anchor.remove();
          window.setTimeout(() => URL.revokeObjectURL(url), 0);
        }
      });
    }, () => setDownloadFailed(true));
  }

  function evidence(record: Adaptation, ids: string[]) {
    return (
      <ul className="mt-2 space-y-1 text-sm text-[var(--muted)]">
        {ids.map((id) => (
          <li key={id} className="whitespace-pre-wrap wrap-break-word">
            {record.evidence[id]}
          </li>
        ))}
      </ul>
    );
  }

  return (
    <Card as="section" aria-labelledby="cv-adaptor-heading">
      <h2 id="cv-adaptor-heading" className="text-lg font-semibold">
        {t.title}
      </h2>
      <p className="mt-2 text-sm text-[var(--muted)]">{t.intro}</p>

      {state.kind === "idle" || state.kind === "failed" ? (
        <div className="mt-4 space-y-3">
          {state.kind === "failed" && <p role="alert">{t.failed}</p>}
          <Button busy={busy} onClick={check}>{t.check}</Button>
        </div>
      ) : state.kind === "offer" ? (
        <div className="mt-4 space-y-3">
          <p role="status">{t.outcomes[state.offer.outcome]}</p>
          {(state.offer.outcome === "confirmation_required" ||
            state.offer.outcome === "ready_paid" ||
            state.offer.outcome === "insufficient_credits") && (
            <div className="space-y-1 text-sm">
              {isNonNegativeInteger(state.offer.extra_run_cost) && (
                <p>{t.cost(state.offer.extra_run_cost)}</p>
              )}
              {isNonNegativeInteger(state.offer.credit_balance) && (
                <p>{t.balance(state.offer.credit_balance)}</p>
              )}
            </div>
          )}

          {state.offer.outcome === "ready_ordinary" ? (
            <Button busy={busy} onClick={() => generate(state.intent)}>
              {t.generate}
            </Button>
          ) : (
            state.offer.outcome === "confirmation_required" ||
            state.offer.outcome === "ready_paid"
          ) && isNonNegativeInteger(state.offer.extra_run_cost) &&
            isNonNegativeInteger(state.offer.credit_balance) &&
            state.offer.credit_balance >= state.offer.extra_run_cost ? (
            <Button busy={busy} onClick={() => generate({
              ...state.intent,
              confirmed_cost: state.offer.extra_run_cost!,
            })}>
              {t.pay(state.offer.extra_run_cost)}
            </Button>
          ) : (
            <Button variant="secondary" busy={busy} onClick={check}>
              {t.check}
            </Button>
          )}
        </div>
      ) : state.kind === "uncertain" ? (
        <div className="mt-4 space-y-3">
          <p role="alert">{t.uncertain}</p>
          <Button busy={busy} onClick={() => generate(state.intent)}>
            {t.retry}
          </Button>
        </div>
      ) : state.needsReload ? (
        <div className="mt-4 space-y-3">
          <p role="alert">{t.decisionFailed}</p>
          <Button busy={busy} onClick={() => reload(state.record)}>
            {t.reload}
          </Button>
        </div>
      ) : (
        <div className="mt-6 flex flex-col gap-5">
          {paidBalance !== null && (
            <p role="status" className="text-sm">
              {paidBalance === "unavailable" ? t.balanceUnavailable : t.balanceAfterRun(paidBalance)}
            </p>
          )}
          <section aria-label={t.assessments}>
            <h3 className="font-semibold">{t.assessments}</h3>
            <ul className="mt-3 divide-y divide-[var(--border)]">
              {state.record.assessments.map((assessment) => {
                const requirement = opportunity.requirements.find(
                  (item) => item.id === assessment.requirement_id,
                );

                return (
                  <li key={assessment.requirement_id} className="py-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-medium">
                        {requirement
                          ? requirementText(requirement, opportunityTexts[language], language)
                          : assessment.requirement_id}
                      </span>
                      <StatusBadge tone={
                        assessment.status === "met" ? "success" : "warning"
                      }>
                        {t.status[assessment.status]}
                      </StatusBadge>
                    </div>
                    {evidence(state.record, assessment.evidence_ids)}
                  </li>
                );
              })}
            </ul>
          </section>

          <section aria-label={t.suggestions}>
            <h3 className="font-semibold">{t.suggestions}</h3>
            {state.record.suggestions.length === 0 && <p>{t.noSuggestions}</p>}

            <ul className="mt-3 space-y-3">
              {state.record.suggestions.map((suggestion) => (
                <li key={suggestion.id}
                  className="rounded-lg border border-[var(--border)] p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium">{t.kinds[suggestion.kind]}</span>
                    <StatusBadge tone={
                      suggestion.decision === "accepted" ? "success" : "neutral"
                    }>
                      {t.decisions[suggestion.decision]}
                    </StatusBadge>
                  </div>

                  {evidence(state.record, suggestion.evidence_ids)}
                  {suggestion.replacement && (
                    <p className="mt-2 font-medium">{suggestion.replacement}</p>
                  )}

                  <div className="mt-4 flex flex-wrap gap-2">
                    <Button
                      disabled={busy || suggestion.decision === "accepted"}
                      onClick={() => decide(state.record, suggestion.id, "accepted")}
                    >
                      {t.accept}
                    </Button>
                    <Button
                      variant="secondary"
                      disabled={busy || suggestion.decision === "rejected"}
                      onClick={() => decide(state.record, suggestion.id, "rejected")}
                    >
                      {t.reject}
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          </section>

          {downloadFailed && <p role="alert">{t.downloadFailed}</p>}
          <div className="flex flex-wrap gap-3">
            <Button busy={busy} onClick={() => download(state.record)}>
              {t.download}
            </Button>
            <Button variant="secondary" disabled={busy} onClick={check}>
              {t.newRun}
            </Button>
          </div>
        </div>
      )}
    </Card>
  );
}