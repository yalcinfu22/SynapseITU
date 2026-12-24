"use client";

// Applying and the student's interest request, on the public opportunity page (WBS-6.1,
// FR-30, FR-33; UI-05). The server decides eligibility (WBS-7.1 rules); this panel shows its
// answer: the application (new, or the existing one when applying again, FR-30.3), or the
// must-have requirements that block it.
import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useAuth } from "@/components/auth-provider";
import { requirementText } from "@/components/opportunity-requirements";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { StatusBadge, type StatusTone } from "@/components/ui/status-badge";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/applications";
import { commonTexts } from "@/i18n/resources/common";
import { texts as opportunityTexts } from "@/i18n/resources/opportunities";
import { ApiRequestError } from "@/lib/api";
import {
  apply,
  eligibilityProblems,
  sendInterestRequest,
  type Application,
  type Status,
} from "@/lib/applications";
import type { Opportunity } from "@/lib/opportunities";

export const APPLICATION_TONE: Record<Status, StatusTone> = {
  submitted: "neutral",
  under_review: "warning",
  accepted: "success",
  rejected: "error",
  withdrawn: "neutral",
};

type Result =
  | { kind: "idle" }
  | { kind: "done"; application: Application }
  | { kind: "not_eligible"; requirements: string[]; profile: boolean }
  | { kind: "error"; message: string };

const LINK = "font-medium text-[var(--primary)] underline";

const APPLY_ERRORS: Record<string, "notOpen" | "profilesNotReady" | "verifyToApply" | "studentsOnly"> = {
  opportunity_not_open: "notOpen",
  not_configured: "profilesNotReady",
  not_verified: "verifyToApply",
  forbidden: "studentsOnly",
};

function InterestForm({ opportunityId }: { opportunityId: string }) {
  const { request } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);

  // The submit button is disabled while the request runs, so it loses the focus: the focus
  // moves to the answer instead of falling to the page.
  const resultRef = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (result) resultRef.current?.focus();
  }, [result]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setResult(null);
    try {
      // A new request, or the pending one when there is already one (FR-33.2).
      await sendInterestRequest(request, opportunityId, { message });
      setResult({ ok: true, text: t.sent });
      setMessage("");
    } catch (err) {
      const code = err instanceof ApiRequestError ? err.code : "";
      setResult({ ok: false, text: t.interestError[code] ?? t.interestError.general });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-2 border-t border-[var(--border)] pt-4">
      <label htmlFor="interest-message" className="text-sm font-medium">{t.message}</label>
      <textarea id="interest-message" rows={3} maxLength={1000} value={message}
        onChange={(e) => setMessage(e.target.value)}
        className="min-h-11 w-full min-w-0 rounded-lg border border-[var(--input-border)] bg-[var(--surface)] px-3 py-2 text-sm" />
      <div>
        <Button type="submit" variant="secondary" busy={busy}>{t.sendInterest}</Button>
      </div>
      {result && (
        <p ref={resultRef} tabIndex={-1} role={result.ok ? "status" : "alert"}
          className={`text-sm ${result.ok ? "text-[var(--success-foreground)]" : "text-[var(--error-foreground)]"}`}>
          {result.text}{" "}
          {result.ok && <Link href="/interest-requests" className={LINK}>{t.interestTitle}</Link>}
        </p>
      )}
    </form>
  );
}

export function ApplyPanel({ opportunity }: { opportunity: Opportunity }) {
  const { user, ready, request } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];
  const ot = opportunityTexts[language];
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result>({ kind: "idle" });

  // After "Apply" the button is gone or was disabled, so the focus moves to the answer.
  const resultRef = useRef<HTMLDivElement & HTMLParagraphElement>(null);
  useEffect(() => {
    if (result.kind !== "idle") resultRef.current?.focus();
  }, [result]);

  // Drafts are not public, and the owner manages their opportunity on the owner pages.
  if (!ready || opportunity.status === "draft" || (user && user.id === opportunity.owner_id)) {
    return null;
  }

  let blocked: string | null = null;
  if (!user) blocked = t.loginToApply;
  else if (user.role !== "student") blocked = t.studentsOnly;
  else if (!user.verified) blocked = t.verifyToApply;
  else if (opportunity.status !== "open") blocked = t.notOpen;

  async function onApply() {
    if (busy) return;
    setBusy(true);
    try {
      setResult({ kind: "done", application: await apply(request, opportunity.id) });
    } catch (err) {
      if (err instanceof ApiRequestError && err.code === "not_eligible") {
        setResult({ kind: "not_eligible", ...eligibilityProblems(err.fields) });
      } else {
        const key = err instanceof ApiRequestError ? APPLY_ERRORS[err.code] : undefined;
        setResult({ kind: "error", message: key ? t[key] : t.applyError });
      }
    } finally {
      setBusy(false);
    }
  }

  const unmet = result.kind === "not_eligible"
    ? opportunity.requirements.filter((r) => result.requirements.includes(r.id))
    : [];

  return (
    <Card as="section" aria-labelledby="apply-heading">
      <h2 id="apply-heading" className="mb-3 font-semibold">{t.applyTitle}</h2>
      {blocked ? (
        <p className="text-sm text-[var(--muted)]">
          {blocked}{" "}
          {!user && <Link href="/login" className={LINK}>{commonTexts[language].login}</Link>}
        </p>
      ) : (
        <div className="flex flex-col gap-4">
          {result.kind === "done" ? (
            <div ref={resultRef} tabIndex={-1} role="status" className="flex flex-col gap-2 text-sm">
              <p>{t.applied}</p>
              <div className="flex flex-wrap items-center gap-3">
                <StatusBadge tone={APPLICATION_TONE[result.application.status]}>
                  {t.status[result.application.status]}
                </StatusBadge>
                <Link href="/applications" className={LINK}>{t.myApplicationsLink}</Link>
              </div>
            </div>
          ) : (
            <div>
              <Button onClick={() => void onApply()} busy={busy}>{busy ? t.applying : t.apply}</Button>
            </div>
          )}
          {result.kind === "not_eligible" && (
            <div ref={resultRef} tabIndex={-1} role="alert" className="flex flex-col gap-2 text-sm">
              {result.profile ? (
                <p>{t.completeProfile}</p>
              ) : (
                <>
                  <p>{t.notEligible}</p>
                  <ul className="list-disc pl-5">
                    {unmet.map((r) => (
                      <li key={r.id} className="text-[var(--error-foreground)]">
                        {ot.ruleTypes[r.rule_type]}: {requirementText(r, ot, language)}
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </div>
          )}
          {result.kind === "error" && (
            <p ref={resultRef} tabIndex={-1} role="alert" className="text-sm text-[var(--error-foreground)]">{result.message}</p>
          )}
          <InterestForm opportunityId={opportunity.id} />
        </div>
      )}
    </Card>
  );
}
