"use client";

// Search eligible opportunities (WBS-7.1, UC-06, UI-03; decisions D-EP-3, EP-2).
// Page body only: the layout, navigation and language switch come with WBS-14.4.
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { ApiRequestError } from "@/lib/api";
import {
  requirementDetail,
  searchOpportunities,
  type RequirementOut,
  type SearchItem,
  type SearchQuery,
} from "@/lib/eligibility";
import { LANG, texts } from "./texts";

const t = texts[LANG];

type State =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "done"; items: SearchItem[] }
  | { kind: "error" | "login" | "profile" };

const BADGE: Record<SearchItem["verdict"], string> = {
  eligible: "bg-green-100 text-green-800",
  not_eligible: "bg-red-100 text-red-800",
  cannot_check: "bg-yellow-100 text-yellow-800",
};

function reasonText(r: RequirementOut): string {
  const label = t.reasons[r.reason as keyof typeof t.reasons] ?? r.reason ?? "";
  const detail = requirementDetail(r);
  return detail ? `${label}: ${detail}` : label;
}

function Result({ item }: { item: SearchItem }) {
  const { opportunity: o } = item;
  return (
    <li className="rounded border p-4">
      <div className="flex items-start justify-between gap-4">
        <h3 className="font-semibold">{o.title}</h3>
        <span className={`rounded px-2 py-0.5 text-sm ${BADGE[item.verdict]}`}>
          {t.verdict[item.verdict]}
        </span>
      </div>
      <p className="text-sm text-gray-600">
        {[o.institution, o.deadline && `${t.deadline}: ${o.deadline}`].filter(Boolean).join(" · ")}
      </p>
      {(item.blockers.length > 0 || item.unmet.length > 0 || item.cannot_check.length > 0) && (
        <ul className="mt-2 list-disc pl-5 text-sm">
          {item.blockers.map((b) => (
            <li key={b}>{t.blockers[b as keyof typeof t.blockers] ?? b}</li>
          ))}
          {item.unmet.map((r) => (
            <li key={r.requirement_id} className="text-red-800">
              {reasonText(r)}
            </li>
          ))}
          {item.cannot_check.map((r) => (
            <li key={r.requirement_id} className="text-yellow-800">
              {reasonText(r)}
            </li>
          ))}
        </ul>
      )}
      {/* Only a gap in the profile can be fixed on the profile page (not invalid_requirement). */}
      {item.cannot_check.some((r) => r.reason === "missing_profile_data") && (
        <Link href="/profile" className="mt-2 inline-block text-sm underline">
          {t.completeProfile}
        </Link>
      )}
    </li>
  );
}

export default function SearchPage() {
  const [q, setQ] = useState("");
  const [institution, setInstitution] = useState("");
  const [eligibleOnly, setEligibleOnly] = useState(false);
  const [state, setState] = useState<State>({ kind: "idle" });

  async function run(query: SearchQuery) {
    setState({ kind: "loading" });
    try {
      const result = await searchOpportunities(query);
      setState({ kind: "done", items: result.items });
    } catch (err) {
      if (err instanceof ApiRequestError && err.status === 401) setState({ kind: "login" });
      else if (err instanceof ApiRequestError && err.code === "profile_not_found")
        setState({ kind: "profile" });
      else setState({ kind: "error" });
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    void run({ q, institution, eligibleOnly });
  }

  function onEligibleOnly(value: boolean) {
    setEligibleOnly(value);
    // The server applies the filter; after a search, ask it again.
    if (state.kind !== "idle") void run({ q, institution, eligibleOnly: value });
  }

  return (
    <main className="mx-auto flex w-full max-w-4xl gap-6 px-4 py-8">
      <form onSubmit={onSubmit} className="flex w-56 shrink-0 flex-col gap-3">
        <label className="flex flex-col text-sm">
          {t.keywords}
          <input className="rounded border px-2 py-1" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
        <label className="flex flex-col text-sm">
          {t.institution}
          <input
            className="rounded border px-2 py-1"
            value={institution}
            onChange={(e) => setInstitution(e.target.value)}
          />
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={eligibleOnly}
            onChange={(e) => onEligibleOnly(e.target.checked)}
          />
          {t.eligibleOnly}
        </label>
        <button type="submit" className="rounded bg-gray-900 px-3 py-1 text-white">
          {t.search}
        </button>
      </form>

      <section className="flex-1" aria-live="polite">
        <h1 className="mb-4 text-2xl font-semibold">{t.title}</h1>
        {state.kind === "loading" && <p>{t.loading}</p>}
        {state.kind === "error" && <p>{t.error}</p>}
        {state.kind === "login" && <p>{t.loginRequired}</p>}
        {state.kind === "profile" && (
          <p>
            {t.profileMissing}{" "}
            <Link href="/profile" className="underline">
              {t.completeProfile}
            </Link>
          </p>
        )}
        {state.kind === "done" && state.items.length === 0 && <p>{t.empty}</p>}
        {state.kind === "done" && state.items.length > 0 && (
          <ul className="flex flex-col gap-3">
            {state.items.map((item) => (
              <Result key={item.opportunity.id} item={item} />
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
