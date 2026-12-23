"use client";

import Link from "next/link";
import { useLanguage } from "@/i18n/language-provider";
import { authTexts, type AuthTextKey } from "@/i18n/resources/auth";
import { navigateTo } from "@/lib/auth-navigation";
import { Fragment, useRef, useState } from "react";
import { authMessage, useAuth } from "./auth-provider";
import { ApiRequestError } from "@/lib/api";
import { DataExport } from "./data-export";

export function AccountView() {
  const t = authTexts[useLanguage().language];
  const { user, ready, unavailable, run } = useAuth();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<AuthTextKey | "">("");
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
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3 border-t border-[var(--border)] pt-5">
        <button disabled={pending} onClick={() => void act(true)} className="min-h-11 rounded-full border border-[var(--input-border)] px-5 py-2 font-semibold hover:bg-[var(--surface-hover)] disabled:opacity-50">{pending ? t.wait : t.logout}</button>
        <Link href="/login" className="text-action">{t.switch}</Link>
      </div>
    </>}
    {error && <p role="alert" className="font-semibold text-[var(--error-foreground)]">{t[error]}</p>}
    </div>
  </main>;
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
