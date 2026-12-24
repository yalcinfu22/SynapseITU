"use client";

import { useEffect, useState } from "react";
import { ApiRequestError } from "@/lib/api";
import { formatDateTime } from "@/lib/format-date";
import { Feedback, secondary } from "./admin-common";
import { useAdminLanguage } from "./admin-shell";
import { useAuth } from "./auth-provider";

type Counts = {
  calls: number;
  failed_calls: number;
  prompt_tokens: number;
  completion_tokens: number;
};
type UsageReport = {
  starts_at: string;
  ends_at: string;
  totals: Counts;
  items: (Counts & { feature: string; kind: "llm" | "embedding" })[];
};
type LoadState =
  | { status: "loading" | "pending" }
  | { status: "loaded"; report: UsageReport }
  | { status: "error"; error: unknown };

export function AdminAiUsage() {
  const { get } = useAuth();
  const { t, language } = useAdminLanguage();
  const [state, setState] = useState<LoadState>({ status: "loading" });
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let live = true;
    async function load() {
      setState({ status: "loading" });
      try {
        const report = await get<UsageReport>("/admin/ai-usage");
        if (live) setState({ status: "loaded", report });
      } catch (error) {
        if (!live) return;
        const pending = error instanceof ApiRequestError && error.code === "ai_usage_not_configured";
        setState(pending ? { status: "pending" } : { status: "error", error });
      }
    }
    void load();
    return () => { live = false; };
  }, [get, revision]);

  const number = new Intl.NumberFormat(language === "tr" ? "tr-TR" : "en-GB");
  const features: Record<string, string> = {
    ai_search: t.ai_search,
    cv_summary: t.cv_summary,
    cv_adaptor: t.cv_adaptor,
    discovery: t.discovery,
    candidate_ranking: t.candidate_ranking,
    chatbot: t.chatbot,
  };
  const columns = [
    ["calls", t.usageCalls],
    ["failed_calls", t.usageFailures],
    ["prompt_tokens", t.usageInput],
    ["completion_tokens", t.usageOutput],
  ] as const;
  const countCells = (row: Counts) => columns.map(([key]) =>
    <td key={key} className="px-3 py-2 text-right tabular-nums">{number.format(row[key])}</td>,
  );

  return <section className="space-y-4" aria-labelledby="ai-usage-title">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 id="ai-usage-title" className="text-2xl font-semibold">{t.aiUsage}</h2>
      <button type="button" className={secondary} disabled={state.status === "loading"}
        onClick={() => setRevision(value => value + 1)}>{t.refreshUsage}</button>
    </div>
    <Feedback loading={state.status === "loading"} error={state.status === "error" ? state.error : null} />
    {state.status === "pending" && <p role="status">{t.usagePending}</p>}
    {state.status === "loaded" && <>
      <p className="text-[var(--muted)]">{t.usageScope}</p>
      <p className="text-[var(--muted)]">
        <time dateTime={state.report.starts_at}>{formatDateTime(state.report.starts_at, language)}</time>
        {" \u2013 "}
        <time dateTime={state.report.ends_at}>{formatDateTime(state.report.ends_at, language)}</time>
      </p>
      {state.report.items.length === 0 ? <p role="status">{t.usageEmpty}</p> :
        <div className="overflow-x-auto">
          <table aria-labelledby="ai-usage-title" className="w-full whitespace-nowrap text-sm">
            <thead className="border-b border-[var(--border)]">
              <tr>
                <th scope="col" className="px-3 py-2 text-left">{t.usageFeature}</th>
                <th scope="col" className="px-3 py-2 text-left">{t.usageKind}</th>
                {columns.map(([key, label]) =>
                  <th key={key} scope="col" className="px-3 py-2 text-right">{label}</th>,
                )}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {state.report.items.map(row =>
                <tr key={JSON.stringify([row.feature, row.kind])}>
                  <th scope="row" className="px-3 py-2 text-left font-medium">
                    {Object.hasOwn(features, row.feature) ? features[row.feature] : row.feature}
                  </th>
                  <td className="px-3 py-2">{row.kind === "llm" ? t.usageLlm : t.usageEmbedding}</td>
                  {countCells(row)}
                </tr>,
              )}
            </tbody>
            <tfoot className="border-t border-[var(--border)] font-semibold">
              <tr><th scope="row" colSpan={2} className="px-3 py-2 text-left">{t.usageTotal}</th>
                {countCells(state.report.totals)}</tr>
            </tfoot>
          </table>
        </div>}
    </>}
  </section>;
}
