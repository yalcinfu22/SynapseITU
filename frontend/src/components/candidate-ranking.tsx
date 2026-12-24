"use client";

// AI ranking of the candidates of one opportunity, for its owner (WBS-8.4; UC-11, UI-06, FR-43).
// A part of the owner's applications page: the page gives the requirement labels and the
// applicant names that the owner already sees. The panel only shows the ranking: the owner
// decides on every application (NFR-25). The texts come from the checked evidence of the server,
// never from free text of the model (#117).
import { useId, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorState, EmptyState, LoadingState } from "@/components/ui/states";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/candidate-ranking";
import { ApiRequestError } from "@/lib/api";
import {
  GENERAL,
  rankCandidates,
  type RankedCandidate,
  type RankingResult,
} from "@/lib/candidate-ranking";

type Texts = (typeof texts)["tr"];
type ErrorKey = keyof Texts["errors"];

type State =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "failed"; error: ErrorKey }
  | { kind: "done"; result: RankingResult };

export interface CandidateRankingProps {
  opportunityId: string;
  requirements: { id: string; label: string }[];
  applicantNames?: Record<string, string>; // application id -> the name the owner sees
}

function errorKey(err: unknown): ErrorKey {
  if (!(err instanceof ApiRequestError)) return "general";
  if (err.status === 401) return "loginRequired";
  if (err.code === "not_owner") return "notOwner";
  if (err.code === "opportunity_not_found") return "notFound";
  if (err.code === "not_verified") return "notVerified";
  if (err.code === "not_configured") return "notConfigured";
  return "general";
}

function Ranked({
  candidate,
  name,
  label,
  t,
}: {
  candidate: RankedCandidate;
  name: string;
  label: (id: string) => string;
  t: Texts;
}) {
  return (
    <Card as="li" aria-label={name} className="flex flex-col gap-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="font-medium">{name}</p>
        <p className="text-sm">
          <span>{t.score}</span>: <strong>{candidate.score}</strong> {t.outOf}
        </p>
      </div>
      {candidate.evidence.length > 0 && (
        <div className="text-sm">
          <p className="font-medium">{t.evidence}</p>
          <ul className="list-disc pl-5">
            {candidate.evidence.map((e, n) => (
              <li key={n}>
                <span>{e.requirement_id === GENERAL ? t.other : label(e.requirement_id)}:</span>{" "}
                <q>{e.phrase}</q>
              </li>
            ))}
          </ul>
        </div>
      )}
      {candidate.without_evidence.length > 0 && (
        <div className="text-sm text-[var(--muted)]">
          <p>{t.noEvidence}</p>
          <ul className="list-disc pl-5">
            {candidate.without_evidence.map((id) => (
              <li key={id}>{label(id)}</li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}

function NotRankedItem({ candidate, name, t }: { candidate: RankedCandidate; name: string; t: Texts }) {
  return (
    <Card as="li" aria-label={name} className="flex flex-wrap justify-between gap-2">
      <p className="font-medium">{name}</p>
      {candidate.not_ranked && (
        <p className="text-sm text-[var(--muted)]">{t.notRanked[candidate.not_ranked]}</p>
      )}
    </Card>
  );
}

export function CandidateRanking({
  opportunityId,
  requirements,
  applicantNames = {},
}: CandidateRankingProps) {
  const { request } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];
  const titleId = useId();
  const restId = useId();
  const [state, setState] = useState<State>({ kind: "idle" });

  const labels = new Map(requirements.map((r) => [r.id, r.label]));
  const label = (id: string) => labels.get(id) ?? id;
  const nameOf = (c: RankedCandidate) => applicantNames[c.application_id] ?? c.application_id;

  async function rank() {
    setState({ kind: "loading" });
    try {
      setState({ kind: "done", result: await rankCandidates(request, opportunityId) });
    } catch (err) {
      setState({ kind: "failed", error: errorKey(err) });
    }
  }

  function body() {
    if (state.kind === "loading") return <LoadingState message={t.loading} />;
    if (state.kind === "failed") return <ErrorState message={t.errors[state.error]} />;
    if (state.kind !== "done") return null;

    const { result } = state;
    if (result.outcome === "switch_off") return <EmptyState message={t.switchOff} />;
    if (result.candidates.length === 0) return <EmptyState message={t.noApplications} />;

    if (result.mode !== "llm") {
      // UC-11 E1 and A1: every application, in the order it came in, with its reason.
      return (
        <div className="flex flex-col gap-3">
          <p role="status" className="rounded-lg bg-[var(--surface)] p-3 text-sm">
            {result.mode === "unranked" ? t.unrankedNote : t.nothingToRank}
          </p>
          <ol className="flex flex-col gap-2">
            {result.candidates.map((c) => (
              <NotRankedItem key={c.application_id} candidate={c} name={nameOf(c)} t={t} />
            ))}
          </ol>
        </div>
      );
    }

    const ranked = result.candidates.filter((c) => c.not_ranked === null);
    const rest = result.candidates.filter((c) => c.not_ranked !== null);
    return (
      <div className="flex flex-col gap-4">
        <ol className="flex flex-col gap-3">
          {ranked.map((c) => (
            <Ranked key={c.application_id} candidate={c} name={nameOf(c)} label={label} t={t} />
          ))}
        </ol>
        {rest.length > 0 && (
          <section aria-labelledby={restId} className="flex flex-col gap-2">
            <h3 id={restId} className="font-medium">
              {t.notRankedTitle}
            </h3>
            <ul className="flex flex-col gap-2">
              {rest.map((c) => (
                <NotRankedItem key={c.application_id} candidate={c} name={nameOf(c)} t={t} />
              ))}
            </ul>
          </section>
        )}
      </div>
    );
  }

  return (
    <section aria-labelledby={titleId} className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id={titleId} className="text-lg font-semibold">
          {t.title}
        </h2>
        <Button onClick={() => void rank()} busy={state.kind === "loading"}>
          {state.kind === "done" || state.kind === "failed" ? t.rankAgain : t.rank}
        </Button>
      </div>
      <p className="text-sm text-[var(--muted)]">{t.advisory}</p>
      {body()}
    </section>
  );
}
