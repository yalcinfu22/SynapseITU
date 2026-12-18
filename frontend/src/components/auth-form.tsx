"use client";

import Link from "next/link";
import { navigateTo } from "@/lib/auth-navigation";
import { useEffect, useRef, useState } from "react";
import { useLanguage } from "@/i18n/language-provider";
import { authTexts, type AuthTextKey } from "@/i18n/resources/auth";
import { ApiRequestError } from "@/lib/api";
import { authMessage, useAuth } from "./auth-provider";

export type FormMode = "login" | "register" | "forgot-password" | "reset-password";
const titles = { login: "signIn", register: "create", "forgot-password": "requestReset", "reset-password": "choosePassword" } as const;

declare global {
  interface Window { __synapseResetCredential?: string }
}

export function AuthForm({ mode }: { mode: FormMode }) {
  const { language } = useLanguage();
  const t = authTexts[language];
  const credential = useRef<string | undefined>(undefined);
  const [fromLink, setFromLink] = useState(false);
  const [fields, setFields] = useState<Partial<Record<string, AuthTextKey>>>({});
  useEffect(() => {
    if (mode === "reset-password" && window.__synapseResetCredential) {
      credential.current = window.__synapseResetCredential;
      delete window.__synapseResetCredential;
      queueMicrotask(() => setFromLink(true));
    }
  }, [mode]);
  const { run, unavailable, ready } = useAuth();
  const busy = useRef(false);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState<AuthTextKey | "">("");
  const [complete, setComplete] = useState(false);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy.current) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    const value = (name: string) => String(data.get(name) ?? "");
    const password = value("password");
    const email = value("email");
    setFields({});
    if (mode === "register" && (!value("name").trim() || !["student", "owner"].includes(value("role")))) {
      setFields({ name: "badName", role: "badRole" }); setMessage("highlighted"); return;
    }
    if (["register", "reset-password"].includes(mode) && Array.from(password).length < 10) {
      setFields({ password: "shortPassword" }); setMessage("shortPassword"); return;
    }
    busy.current = true; setPending(true); setMessage("");
    try {
      const identity = await run(async client => {
        if (mode === "login") await client.login(email, password);
        if (mode === "register") await client.register({ name: value("name").trim(), email, password, role: value("role") as "student" | "owner" });
        if (mode === "forgot-password") await client.requestReset(email);
        if (mode === "reset-password") await client.completeReset(credential.current ?? value("token"), password);
      }, mode === "login");
      credential.current = undefined;
      form.reset();
      if (mode === "login" && identity) { navigateTo(identity.role === "admin" ? "/administration" : identity.role === "student" ? "/search" : "/account"); return; }
      setComplete(true);
    } catch (error) {
      if (error instanceof ApiRequestError) {
        const messages: Record<string, AuthTextKey> = { name: "badName", email: "badEmail", password: "badPassword", role: "badRole" };
        setFields(Object.fromEntries(error.fields.map(name => [name, messages[name]])));
      }
      setMessage(authMessage(error));
    }
    finally { busy.current = false; setPending(false); }
  }

  return <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-lg flex-1 px-6 py-12 sm:py-20">
    <h1 className="text-3xl font-semibold tracking-tight">{t[titles[mode]]}</h1>
    <p className="mt-3">{mode === "register" ? t.registerIntro :
      mode === "reset-password" ? t.resetIntro :
      mode === "forgot-password" ? t.forgotIntro : t.loginIntro}</p>
    {unavailable && <p role="alert" className="mt-6">{t.unavailable}</p>}
    {message && <p role="alert" className="mt-6">{t[message]}</p>}
    {complete ? <div role="status" className="mt-8 space-y-4">
      <p>{mode === "register" ? t.registrationComplete :
        mode === "forgot-password" ? t.forgotComplete :
        mode === "reset-password" ? t.resetComplete : t.loginComplete}</p>
      <Link className="underline" href={mode === "login" ? "/account" : "/login"}>{mode === "login" ? t.continueAccount : t.goToSignIn}</Link>
    </div> : <form onSubmit={submit} className="mt-8 space-y-5">
      {mode === "register" && <>
        <Field error={fields.name && t[fields.name]} label={t.name} name="name" autoComplete="name" />
        <label className="block">{t.accountType}<select name="role" defaultValue="student" className="mt-2 block w-full rounded border bg-transparent p-3">
          <option value="student">{t.student}</option><option value="owner">{t.owner}</option>
        </select></label>
      </>}
      {mode !== "reset-password" && <Field error={fields.email && t[fields.email]} label={mode === "register" ? t.institutionalEmail : t.email} name="email" type="email" autoComplete="username" />}
      {mode === "reset-password" && (fromLink ? <p role="status">{t.linkReady}</p> : <Field label={t.manualToken} name="token" type="password" autoComplete="off" />)}
      {mode !== "forgot-password" && <Field error={fields.password && t[fields.password]} label={mode === "login" ? t.password : t.passwordMinimum} name="password" type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} />}
      <button type="submit" disabled={pending || unavailable || !ready} className="w-full rounded bg-[var(--foreground)] px-4 py-3 font-medium text-[var(--background)] disabled:opacity-50">{pending ? t.wait : t[titles[mode]]}</button>
    </form>}
    <nav aria-label={t.authHelp} className="mt-8 flex flex-wrap gap-x-6 gap-y-3 text-sm underline">
      {mode !== "login" && <Link href="/login">{t.signIn}</Link>}{mode !== "register" && <Link href="/register">{t.register}</Link>}{mode !== "forgot-password" && <Link href="/forgot-password">{t.forgot}</Link>}
    </nav>
  </main>;
}

function Field({ label, error, ...props }: { label: string; error?: string; name: string; type?: string; autoComplete: string }) {
  const { language } = useLanguage();
  const t = authTexts[language];
  const [visible, setVisible] = useState(false);
  const password = props.type === "password";
  const id = "auth-" + props.name;
  return <div>
    <label htmlFor={id} className="block">{label}</label>
    <div className="mt-2 flex rounded border">
      <input {...props} id={id} type={password && visible ? "text" : props.type}
        required aria-invalid={Boolean(error)} aria-describedby={error ? id + "-error" : undefined}
        className="min-w-0 flex-1 rounded bg-transparent p-3" />
      {password && <button type="button" aria-label={(visible ? t.hide : t.show) + " " + label.toLocaleLowerCase(language)}
        aria-pressed={visible} onClick={() => setVisible(!visible)} className="px-3 text-sm underline">
        {visible ? t.hide : t.show}
      </button>}
    </div>
    {error && <p id={id + "-error"} className="mt-2 text-sm">{error}</p>}
  </div>;
}
