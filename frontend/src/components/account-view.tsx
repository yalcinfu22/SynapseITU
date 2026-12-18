"use client";

import Link from "next/link";
import { useLanguage } from "@/i18n/language-provider";
import { authTexts, type AuthTextKey } from "@/i18n/resources/auth";
import { navigateTo } from "@/lib/auth-navigation";
import { Fragment, useState } from "react";
import { authMessage, useAuth } from "./auth-provider";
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
  return <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-3xl flex-1 space-y-6 px-6 py-16">
    <h1 className="text-3xl font-semibold">{t.account}</h1>
    {!ready ? <p role="status">{t.checking}</p> : unavailable ? <p role="alert">{t.unavailable}</p> : !user || user.suspended ? <>
      <p>{t.continueHint}</p>
      <Link href="/login" className="underline">{t.signIn}</Link>
      <button disabled={pending} onClick={() => void act(false)} className="block rounded border p-3">{t.continueSelected}</button>
    </> : <>
      <p>{t.signedInAs} {user.role === "owner" ? t.owner : user.role === "admin" ? t.administrator : t.student}.</p>
      {!user.verified && <section aria-labelledby="verification-title" className="space-y-3 border-l-2 pl-4">
        <h2 id="verification-title" className="text-xl font-semibold">{t.verificationPending}</h2>
        <p>{t.verificationLimit}</p>
        <p>{t.verificationHint}</p>
      </section>}
      <nav aria-label={t.destinations} className="flex flex-wrap gap-6 underline">
        <Link href="/search">{t.browse}</Link>
        {user.role === "student" && user.verified && <Link href="/most-fitting">{t.mostFitting}</Link>}
      </nav>
      <DataExport key={user.id} />
      <button disabled={pending} onClick={() => void act(true)} className="rounded border px-4 py-3">{pending ? t.wait : t.logout}</button>
      <Link href="/login" className="ml-6 underline">{t.switch}</Link>
    </>}
    {error && <p role="alert">{t[error]}</p>}
  </main>;
}

export function VerifiedStudent({ children }: { children: React.ReactNode }) {
  const t = authTexts[useLanguage().language];
  const { user, ready } = useAuth();
  if (!ready) return <main id="main-content" tabIndex={-1} className="p-6"><p role="status">{t.checking}</p></main>;
  if (!user || user.suspended || !user.verified || user.role !== "student") return <main id="main-content" tabIndex={-1} className="p-6"><p>{t.verifiedStudent}</p><Link href="/account" className="underline">{t.verificationGuidance}</Link></main>;
  return <Fragment key={user.id}>{children}</Fragment>;
}
