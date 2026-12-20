"use client";

// The page of the verification link (WBS-1.2; US-04, FR-02). It sends the token once and shows
// the result; an expired link offers a new one.
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/verification";
import { ApiRequestError } from "@/lib/api";
import { verifyEmail } from "@/lib/verification";
import { useAuth } from "@/components/auth-provider";

type Result =
  | "checking"
  | "verified"
  | "alreadyVerified"
  | "invalid"
  | "expired"
  | "domainNotAllowed"
  | "unavailable";

type ResendState = "idle" | "sending" | "resent" | "loginToResend" | "tooSoon" | "unavailable";

function refused(err: unknown): Result {
  if (!(err instanceof ApiRequestError)) return "unavailable";
  if (err.code === "invalid_token") return "invalid";
  if (err.code === "token_expired") return "expired";
  if (err.code === "domain_not_allowed") return "domainNotAllowed";
  return "unavailable";
}

function resendRefused(err: unknown): ResendState {
  if (err instanceof ApiRequestError && err.status === 401) return "loginToResend";
  if (err instanceof ApiRequestError && err.code === "resend_too_soon") return "tooSoon";
  return "unavailable";
}

export function VerifyView({ token }: { token: string | null }) {
  const { language } = useLanguage();
  const t = texts[language];
  const { request, ready } = useAuth();
  const [result, setResult] = useState<Result>(token ? "checking" : "invalid");
  const [resend, setResend] = useState<ResendState>("idle");
  const sent = useRef(false); // a link works once: send it once, also in React's strict mode

  useEffect(() => {
    if (!token || sent.current) return;
    sent.current = true;
    verifyEmail(token)
      .then(({ status }) => setResult(status === "verified" ? "verified" : "alreadyVerified"))
      .catch((err: unknown) => setResult(refused(err)));
  }, [token]);

  async function askForNewLink() {
    setResend("sending");
    try {
      await request("/auth/verification/resend", { method: "POST" });
      setResend("resent");
    } catch (err) {
      setResend(resendRefused(err));
    }
  }

  const done = result === "verified" || result === "alreadyVerified";
  return (
    <main className="mx-auto flex w-full max-w-xl flex-col gap-4 px-4 py-8">
      <h1 className="text-2xl font-semibold">{t.title}</h1>
      <p role="status" className={done ? "text-green-800" : undefined}>
        {t[result]}
      </p>
      {result === "expired" && (
        <div className="flex flex-col gap-2">
          {resend === "idle" || resend === "sending" ? (
            <button
              type="button"
              onClick={() => void askForNewLink()}
              disabled={!ready || resend === "sending"}
              className="self-start rounded bg-gray-900 px-4 py-1 text-white disabled:opacity-50"
            >
              {resend === "sending" ? t.sending : t.resend}
            </button>
          ) : (
            <p className="text-sm">{t[resend]}</p>
          )}
        </div>
      )}
      <Link href="/" className="text-sm underline">
        {t.goHome}
      </Link>
    </main>
  );
}
