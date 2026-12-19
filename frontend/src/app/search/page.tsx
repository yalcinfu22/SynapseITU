
"use client";

// Search eligible opportunities (WBS-7.1, UC-06, UI-03; decisions D-EP-3, EP-2).
import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { ApiRequestError } from "@/lib/api";
import { useAuth } from "@/components/auth-provider";
import {
  hideOpportunity,
  listHiddenOpportunities,
  requirementDetail,
  searchOpportunities,
  showOpportunity,
  type HiddenItem,
  type RequirementOut,
  type SearchItem,
  type SearchQuery,
} from "@/lib/eligibility";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/search";
import { commonTexts } from "@/i18n/resources/common";
import { authTexts } from "@/i18n/resources/auth";

import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { Card } from "@/components/ui/card";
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
  | { kind: "done"; items: SearchItem[] }
  | { kind: "error" | "login" | "profile" };

const BADGE: Record<SearchItem["verdict"], StatusTone> = {
  eligible: "success",
  not_eligible: "error",
  cannot_check: "warning",
};

function reasonText(
  r: RequirementOut,
  t: (typeof texts)[keyof typeof texts],
): string {
  const label =
    t.reasons[r.reason as keyof typeof t.reasons] ??
    r.reason ??
    "";

  const detail = requirementDetail(r);
  return detail ? `${label}: ${detail}` : label;
}

/** The mark of one result (#139). `busy` is true while a hide or show request runs. */
interface Marking {
  busy: boolean;
  onHide: (id: string) => void;
  onShow: (id: string) => void;
}

function Result({ item, marking }: { item: SearchItem; marking: Marking | null }) {
  const { language } = useLanguage();
  const t = texts[language];

  const { opportunity: o } = item;

  return (
    <Card as="li">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h2 className="min-w-0 font-semibold">
          {/* The opportunity's page is where the student applies (FR-30). */}
          <Link href={`/opportunities/${o.id}`} className="text-[var(--primary)] underline">
            {o.title}
          </Link>
        </h2>

        <span className="flex flex-wrap items-center gap-2">
          {item.hidden && <StatusBadge>{t.hidden}</StatusBadge>}

          <StatusBadge tone={BADGE[item.verdict]}>
            {t.verdict[item.verdict]}
          </StatusBadge>
        </span>
      </div>

      <p className="mt-2 text-sm text-[var(--muted)]">
        {[
          o.institution,
          o.deadline && `${t.deadline}: ${o.deadline}`,
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>

      {(item.blockers.length > 0 ||
        item.unmet.length > 0 ||
        item.cannot_check.length > 0) && (
        <ul className="mt-2 list-disc pl-5 text-sm">
          {item.blockers.map((b) => (
            <li key={b}>
              {t.blockers[b as keyof typeof t.blockers] ?? b}
            </li>
          ))}

          {item.unmet.map((r) => (
            <li
              key={r.requirement_id}
              className="text-[var(--error-foreground)]"
            >
              {reasonText(r, t)}
            </li>
          ))}

          {item.cannot_check.map((r) => (
            <li
              key={r.requirement_id}
              className="text-[var(--warning-foreground)]"
            >
              {reasonText(r, t)}
            </li>
          ))}
        </ul>
      )}

      {/* Only missing profile data can be fixed on the profile page. */}
      {item.cannot_check.some(
        (r) => r.reason === "missing_profile_data",
      ) && (
        <Link
          href="/profile"
          className="mt-3 inline-block text-sm font-medium text-[var(--primary)] underline"
        >
          {t.completeProfile}
        </Link>
      )}

      {marking && (
        <div className="mt-3">
          <Button
            variant="secondary"
            disabled={marking.busy}
            onClick={() =>
              item.hidden ? marking.onShow(o.id) : marking.onHide(o.id)
            }
          >
            {item.hidden ? t.showAgain : t.notInterested}
          </Button>
        </div>
      )}
    </Card>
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
      className="mx-auto w-full max-w-6xl px-4 py-8 sm:px-6"
    >
      <h1 className="mb-6 text-2xl font-semibold sm:text-3xl">
        {t.title}
      </h1>

      {!ready ? (
        <LoadingState message={commonTexts[language].loading} />
      ) : (
        <EmptyState message={denial!}>
          <Link
            href="/account"
            className="font-medium text-[var(--primary)] underline"
          >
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
  const [state, setState] = useState<State>({
    kind: "idle",
  });

  async function run(query: SearchQuery) {
    setState({ kind: "loading" });

    try {
      let items: SearchItem[] = [];
      await withSession(async (session) => {
        items = (await searchOpportunities(session, query)).items;
      });

      setState({ kind: "done", items });
    } catch (err) {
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

    void run({ q, institution, eligibleOnly, includeHidden });
  }

  // Hide and show (#139). Only a verified student can change marks, so only that student
  // gets the buttons. The request starts no AI run.
  const [marking, setMarking] = useState<{ busy: boolean; failed: boolean }>({
    busy: false,
    failed: false,
  });

  async function mark(id: string, hide: boolean) {
    setMarking({ busy: true, failed: false });

    try {
      await (hide ? hideOpportunity(request, id) : showOpportunity(request, id));

      // With "Show hidden" the card stays and changes its label; without it, it leaves.
      setState((s) =>
        s.kind !== "done"
          ? s
          : {
              kind: "done",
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

  /** The two switches. The server applies them; after a search, ask it again. */
  function refine(next: { eligibleOnly: boolean; includeHidden: boolean }) {
    if (state.kind === "loading") return;

    setEligibleOnly(next.eligibleOnly);
    setIncludeHidden(next.includeHidden);

    if (state.kind !== "idle") {
      void run({ q, institution, ...next });
    }
  }

  return (
    <main
      id="main-content"
      tabIndex={-1}
      className="mx-auto w-full max-w-6xl px-4 py-8 sm:px-6"
    >
      <h1 className="mb-6 text-2xl font-semibold sm:text-3xl">
        {t.title}
      </h1>

      <div className="flex flex-col items-start gap-6 md:flex-row">
        <Card className="w-full md:w-64 md:shrink-0">
          <form
            onSubmit={onSubmit}
            className="flex flex-col gap-4"
          >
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

            <label className="flex min-h-11 items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={eligibleOnly}
                disabled={state.kind === "loading"}
                onChange={(e) =>
                  refine({ eligibleOnly: e.target.checked, includeHidden })
                }
                className="size-4 shrink-0 accent-[var(--primary)]"
              />

              {t.eligibleOnly}
            </label>

            <label className="flex min-h-11 items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={includeHidden}
                disabled={state.kind === "loading"}
                onChange={(e) =>
                  refine({ eligibleOnly, includeHidden: e.target.checked })
                }
                className="size-4 shrink-0 accent-[var(--primary)]"
              />

              {t.showHidden}
            </label>

            <Button
              type="submit"
              busy={state.kind === "loading"}
            >
              {t.search}
            </Button>
          </form>
        </Card>

        <section className="w-full min-w-0 flex-1">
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
              <Link
                href="/profile"
                className="font-medium text-[var(--primary)] underline"
              >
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
              <ul className="flex flex-col gap-3">
                {state.items.map((item) => (
                  <Result
                    key={item.opportunity.id}
                    item={item}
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
            )}
        </section>
      </div>

      <HiddenSection />
    </main>
  );
}

type HiddenState =
  | { kind: "closed" | "loading" | "error" }
  | { kind: "done"; items: HiddenItem[] };

/** The student's hidden opportunities (#139). The list is read when the section opens. */
function HiddenSection() {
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
      () => setState((s) => (s.kind === "loading" ? { kind: "done", items } : s)),
      () => setState((s) => (s.kind === "loading" ? { kind: "error" } : s)),
    );
  }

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

  async function showAgain(id: string) {
    setBusy(true);
    setFailed(false);

    try {
      await showOpportunity(request, id);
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
    <section id="hidden" className="mt-8">
      <h2 className="text-lg font-semibold">
        <button
          type="button"
          aria-expanded={open}
          onClick={toggle}
          className="min-h-11 underline"
        >
          {t.hiddenTitle}
        </button>
      </h2>

      {state.kind === "loading" && <LoadingState message={t.loading} />}

      {state.kind === "error" && <ErrorState message={t.error} />}

      {failed && <ErrorState message={t.hideError} />}

      {state.kind === "done" && state.items.length === 0 && (
        <EmptyState message={t.hiddenEmpty} />
      )}

      {state.kind === "done" && state.items.length > 0 && (
        <ul className="mt-3 flex flex-col gap-3">
          {state.items.map(({ opportunity: o, hidden_at }) => (
            <Card as="li" key={o.id}>
              <h3 className="font-semibold">{o.title}</h3>

              <p className="mt-1 text-sm text-[var(--muted)]">
                {[
                  o.institution,
                  `${t.hiddenAt}: ${new Date(hidden_at).toLocaleDateString(
                    language === "tr" ? "tr-TR" : "en-GB",
                  )}`,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>

              {user?.verified && (
                <div className="mt-3">
                  <Button
                    variant="secondary"
                    disabled={busy}
                    onClick={() => void showAgain(o.id)}
                  >
                    {t.showAgain}
                  </Button>
                </div>
              )}
            </Card>
          ))}
        </ul>
      )}
    </section>
  );
}
