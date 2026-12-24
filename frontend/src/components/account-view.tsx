"use client";

import Link from "next/link";
import { useLanguage } from "@/i18n/language-provider";
import { authTexts, type AuthTextKey } from "@/i18n/resources/auth";
import { navigateTo } from "@/lib/auth-navigation";
import { Fragment, useEffect, useRef, useState, type FormEvent } from "react";
import { authMessage, useAuth } from "./auth-provider";
import { ApiRequestError } from "@/lib/api";
import { DataExport } from "./data-export";
import { FormField } from "./ui/form-field";

export function AccountView() {
  const t = authTexts[useLanguage().language];
  const { user, ready, unavailable, run } = useAuth();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<AuthTextKey | "">("");
  const [deletionStatus, setDeletionStatus] = useState<"deleteDone" | "deletePending" | "">("");
  async function act(logout: boolean) {
    if (pending) return;
    setPending(true); setError("");
    try { await run(client => logout ? client.logout() : client.resume(), !logout); if (logout) navigateTo("/login"); }
    catch (e) { setError(authMessage(e)); }
    finally { setPending(false); }
  }
  return <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-3xl flex-1 space-y-4 px-4 py-6 sm:px-6">
    <h1 className="text-2xl font-semibold">{t.account}</h1>
    <div className="rounded-[10px] border border-[var(--border)] bg-[var(--surface)] p-5 sm:p-6 space-y-5">
    {!ready ? <p role="status">{t.checking}</p> : unavailable ? <p role="alert">{t.unavailable}</p> : !user || user.suspended ? <>
      <p>{t.continueHint}</p>
      <Link href="/login" className="text-action">{t.signIn}</Link>
      <button disabled={pending} onClick={() => void act(false)} className="block min-h-11 rounded-full border border-[var(--input-border)] px-5 py-2 font-semibold hover:bg-[var(--surface-hover)] disabled:opacity-50">{t.continueSelected}</button>
    </> : <>
      <p>{t.signedInAs} {user.role === "owner" ? t.owner : user.role === "admin" ? t.administrator : t.student}.</p>
      {!user.verified && <section aria-labelledby="verification-title" className="space-y-2 rounded-md border-l-4 border-[var(--warning-foreground)] bg-[var(--warning-background)] p-4">
        <h2 id="verification-title" className="text-lg font-semibold">{t.verificationPending}</h2>
        <p>{t.verificationLimit}</p>
        <p>{t.verificationHint}</p>
        <ResendVerification key={`${user.id}:${user.sessionGeneration}`}/>
      </section>}
      <nav aria-label={t.destinations} className="flex flex-wrap gap-x-6">
        <Link href="/search" className="text-action">{t.browse}</Link>
        {user.role === "student" && user.verified && <Link href="/most-fitting" className="text-action">{t.mostFitting}</Link>}
      </nav>
      <DataExport key={user.id} />
      {process.env.NEXT_PUBLIC_ACCOUNT_DELETION_ENABLED === "true" &&
        (user.role === "student" || user.role === "owner") && <DeleteAccount key={user.id} onComplete={setDeletionStatus} />}
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3 border-t border-[var(--border)] pt-5">
        <button disabled={pending} onClick={() => void act(true)} className="min-h-11 rounded-full border border-[var(--input-border)] px-5 py-2 font-semibold hover:bg-[var(--surface-hover)] disabled:opacity-50">{pending ? t.wait : t.logout}</button>
        <Link href="/login" className="text-action">{t.switch}</Link>
      </div>
    </>}
    {error && <p role="alert" className="font-semibold text-[var(--error-foreground)]">{t[error]}</p>}
    {deletionStatus && <p role="status">{t[deletionStatus]}</p>}
    </div>
  </main>;
}

const DELETE_TOKEN_FRAGMENT = /(?:^|[#&])delete-token=([A-Za-z0-9_-]{43})(?:&|$)/;

function peekDeleteTokenFromHash(): string {
  if (typeof window === "undefined") return "";
  const match = DELETE_TOKEN_FRAGMENT.exec(window.location.hash);
  return match ? match[1] : "";
}

function DeleteAccount({ onComplete }: { onComplete: (status: "deleteDone" | "deletePending") => void }) {
  const t = authTexts[useLanguage().language];
  const { run } = useAuth();
  const [initialToken] = useState(peekDeleteTokenFromHash);
  const [open, setOpen] = useState(Boolean(initialToken));
  const [stage, setStage] = useState<"request" | "confirm">(initialToken ? "confirm" : "request");
  const [token, setToken] = useState(initialToken);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [info, setInfo] = useState<"" | "deleteEmailSent">("");
  const [message, setMessage] = useState<
    | ""
    | "deleteWrongPassword"
    | "deleteInvalidToken"
    | "deleteEmailNotVerified"
    | "deleteOwnerBlocked"
    | "deleteBlocked"
    | "deleteUncertain"
    | "deleteFailed"
  >("");
  const inFlight = useRef(false);

  useEffect(() => {
    if (!initialToken) return;
    if (DELETE_TOKEN_FRAGMENT.test(window.location.hash)) {
      window.history.replaceState(null, "", window.location.pathname + window.location.search);
    }
  }, [initialToken]);

  function mapError(error: unknown) {
    if (!(error instanceof ApiRequestError)) return "deleteUncertain" as const;
    if (error.code === "invalid_deletion_password") return "deleteWrongPassword" as const;
    if (error.code === "invalid_deletion_token") return "deleteInvalidToken" as const;
    if (error.code === "email_not_verified") return "deleteEmailNotVerified" as const;
    if (error.code === "owner_has_opportunities") return "deleteOwnerBlocked" as const;
    if (error.code === "deletion_blocked") return "deleteBlocked" as const;
    return "deleteFailed" as const;
  }

  async function requestEmail(event: FormEvent) {
    event.preventDefault();
    if (inFlight.current || !password) return;
    inFlight.current = true;
    setBusy(true); setMessage(""); setInfo("");
    try {
      await run(async client => { await client.requestAccountDeletion(password); });
      setInfo("deleteEmailSent");
      setStage("confirm");
    } catch (error) {
      setMessage(mapError(error));
    } finally {
      setPassword(""); setBusy(false); inFlight.current = false;
    }
  }

  async function confirmDeletion(event: FormEvent) {
    event.preventDefault();
    if (inFlight.current || !password || !token) return;
    inFlight.current = true;
    setBusy(true); setMessage(""); setInfo("");
    try {
      let status: "deleted" | "deletion_in_progress" | undefined;
      await run(async client => { status = await client.confirmAccountDeletion(password, token); });
      setToken("");
      onComplete(status === "deleted" ? "deleteDone" : "deletePending");
      window.setTimeout(() => navigateTo("/"), 1200);
    } catch (error) {
      setMessage(mapError(error));
    } finally {
      setPassword(""); setBusy(false); inFlight.current = false;
    }
  }

  function cancel() {
    setOpen(false);
    setStage("request");
    setToken("");
    setPassword("");
    setInfo("");
    setMessage("");
  }

  return <section aria-labelledby="delete-account-title" className="space-y-3 border-t border-[var(--border)] pt-6">
    <h2 id="delete-account-title" className="text-xl font-semibold">{t.deleteTitle}</h2>
    <p>{t.deleteIntro}</p>
    {!open ? <button type="button" onClick={() => setOpen(true)} className="min-h-11 rounded-full border border-[var(--input-border)] px-5 py-2 font-semibold">{t.deleteStart}</button> :
      stage === "request" ? <form onSubmit={requestEmail} className="max-w-sm space-y-3">
        <p>{t.deleteRequestIntro}</p>
        <p>{t.deletePostsDisclosure}</p>
        <FormField id="delete-account-password" type="password" autoComplete="current-password" required
          label={t.deletePassword} value={password} onChange={event => setPassword(event.target.value)} />
        <div className="flex flex-wrap gap-3">
          <button type="button" disabled={busy} onClick={cancel} className="min-h-11 rounded-full border border-[var(--input-border)] px-5 py-2 font-semibold disabled:opacity-50">{t.deleteCancel}</button>
          <button type="submit" disabled={busy || !password} className="min-h-11 rounded-full border border-[var(--error-foreground)] px-5 py-2 font-semibold disabled:opacity-50">{busy ? t.wait : t.deleteRequestSubmit}</button>
        </div>
      </form> :
      <form onSubmit={confirmDeletion} className="max-w-sm space-y-3">
        <p>{t.deleteWarning}</p>
        <p>{t.deletePostsDisclosure}</p>
        <FormField id="delete-account-token" type="text" autoComplete="off" required
          label={t.deleteTokenLabel} value={token} onChange={event => setToken(event.target.value)} />
        <FormField id="delete-account-password" type="password" autoComplete="current-password" required
          label={t.deletePassword} value={password} onChange={event => setPassword(event.target.value)} />
        <div className="flex flex-wrap gap-3">
          <button type="button" disabled={busy} onClick={cancel} className="min-h-11 rounded-full border border-[var(--input-border)] px-5 py-2 font-semibold disabled:opacity-50">{t.deleteCancel}</button>
          <button type="submit" disabled={busy || !password || !token} className="min-h-11 rounded-full border border-[var(--error-foreground)] px-5 py-2 font-semibold disabled:opacity-50">{busy ? t.wait : t.deleteConfirm}</button>
        </div>
      </form>}
    {info && <p role="status">{t[info]}</p>}
    {message && <p role="alert">{t[message]}</p>}
  </section>;
}

function ResendVerification() {
  const t = authTexts[useLanguage().language];
  const { request, run } = useAuth();
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState<AuthTextKey | "">("");
  const busy = useRef(false);
  async function resend() {
    if (busy.current) return;
    busy.current = true;
    setPending(true); setMessage("");
    try {
      const result = await request<{ status: "queued" | "already_verified" }>("/auth/verification/resend", { method: "POST" });
      if (result.status === "already_verified") {
        await run(async () => {}, true);
        setMessage("verificationAlreadyDone");
      } else {
        setMessage("verificationResendQueued");
      }
    } catch (error) {
      setMessage(error instanceof ApiRequestError && error.code === "resend_too_soon" ? "verificationTooSoon" : authMessage(error));
    } finally {
      busy.current = false;
      setPending(false);
    }
  }
  return <div className="space-y-2">
    <button type="button" disabled={pending} onClick={() => void resend()} className="min-h-11 rounded-full border border-[var(--input-border)] px-5 py-2 font-semibold disabled:opacity-50">{pending ? t.wait : t.verificationResend}</button>
    {message && <p role={message === "verificationResendQueued" || message === "verificationAlreadyDone" ? "status" : "alert"}>{t[message]}</p>}
  </div>;
}

export function VerifiedStudent({ children }: { children: React.ReactNode }) {
  const t = authTexts[useLanguage().language];
  const { user, ready } = useAuth();
  if (!ready) return <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-3xl px-4 py-6 sm:px-6"><p role="status" className="rounded-[10px] border border-[var(--border)] bg-[var(--surface)] p-5 sm:p-6">{t.checking}</p></main>;
  if (!user || user.suspended || !user.verified || user.role !== "student") return <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-3xl px-4 py-6 sm:px-6"><div className="rounded-[10px] border border-[var(--border)] bg-[var(--surface)] p-5 sm:p-6 space-y-2"><p>{t.verifiedStudent}</p><Link href="/account" className="text-action">{t.verificationGuidance}</Link></div></main>;
  return <Fragment key={user.id}>{children}</Fragment>;
}
