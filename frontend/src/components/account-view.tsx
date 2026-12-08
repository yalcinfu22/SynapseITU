"use client";

import Link from "next/link";
import { navigateTo } from "@/lib/auth-navigation";
import { Fragment, useState } from "react";
import { authMessage, useAuth } from "./auth-provider";

export function AccountView() {
  const { user, ready, unavailable, run } = useAuth();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  async function act(logout: boolean) {
    if (pending) return;
    setPending(true); setError("");
    try { await run(client => logout ? client.logout() : client.resume(), !logout); if (logout) navigateTo("/login"); }
    catch (e) { setError(authMessage(e)); }
    finally { setPending(false); }
  }
  return <main className="mx-auto w-full max-w-3xl flex-1 space-y-6 px-6 py-16">
    <h1 className="text-3xl font-semibold">Your account</h1>
    {!ready ? <p role="status">Checking your session…</p> : unavailable ? <p role="alert">Authentication is unavailable in this environment.</p> : !user ? <>
      <p>Sign in to view your account. If another tab selected an account, you can explicitly continue with that browser account.</p>
      <Link href="/login" className="underline">Sign in</Link>
      <button disabled={pending} onClick={() => void act(false)} className="block rounded border p-3">Continue with selected browser account</button>
    </> : <>
      <p>Signed in as {user.role === "owner" ? "Opportunity owner" : user.role === "admin" ? "Administrator" : "Student"}.</p>
      {!user.verified && <section aria-labelledby="verification-title" className="space-y-3 border-l-2 pl-4">
        <h2 id="verification-title" className="text-xl font-semibold">Institutional verification pending</h2>
        <p>You can browse opportunities. Posting, applying and sending interest requests require a verified institutional account.</p>
        <p>Check your institutional inbox and follow the verification instructions. If you cannot verify your address, contact an administrator. Verification processing and resend actions await WBS-1.2 integration.</p>
      </section>}
      <nav aria-label="Account destinations" className="flex flex-wrap gap-6 underline">
        <Link href="/search">Browse opportunities</Link>
        {user.role === "student" && user.verified && <Link href="/most-fitting">Most fitting for me</Link>}
      </nav>
      <button disabled={pending} onClick={() => void act(true)} className="rounded border px-4 py-3">{pending ? "Please wait…" : "Log out"}</button>
      <Link href="/login" className="ml-6 underline">Switch account</Link>
    </>}
    {error && <p role="alert">{error}</p>}
  </main>;
}

export function VerifiedStudent({ children }: { children: React.ReactNode }) {
  const { user, ready } = useAuth();
  if (!ready) return <p role="status" className="p-6">Checking your session…</p>;
  if (!user || user.suspended || !user.verified || user.role !== "student") return <main className="p-6"><p>A verified student account is required.</p><Link href="/account" className="underline">View account and verification guidance</Link></main>;
  return <Fragment key={user.id}>{children}</Fragment>;
}
