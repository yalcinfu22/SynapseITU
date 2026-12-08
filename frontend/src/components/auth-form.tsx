"use client";

import Link from "next/link";
import { navigateTo } from "@/lib/auth-navigation";
import { useEffect, useRef, useState } from "react";
import { ApiRequestError } from "@/lib/api";
import { authMessage, useAuth } from "./auth-provider";

export type FormMode = "login" | "register" | "forgot-password" | "reset-password";
const titles = { login: "Sign in", register: "Create your account", "forgot-password": "Reset your password", "reset-password": "Choose a new password" };

declare global {
  interface Window { __synapseResetCredential?: string }
}

export function AuthForm({ mode }: { mode: FormMode }) {
  const credential = useRef<string | undefined>(undefined);
  const [fromLink, setFromLink] = useState(false);
  const [fields, setFields] = useState<Record<string, string>>({});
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
  const [message, setMessage] = useState("");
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
      setFields({ name: "Enter a printable name.", role: "Choose Student or Opportunity owner." }); setMessage("Check the highlighted fields."); return;
    }
    if (["register", "reset-password"].includes(mode) && Array.from(password).length < 10) {
      setFields({ password: "Use at least 10 characters for your password." }); setMessage("Use at least 10 characters for your password."); return;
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
        const messages: Record<string, string> = { name: "Enter a printable name.", email: "Enter a valid institutional email.", password: "Use at least 10 characters and valid text.", role: "Choose Student or Opportunity owner." };
        setFields(Object.fromEntries(error.fields.map(name => [name, messages[name]])));
      }
      setMessage(authMessage(error));
    }
    finally { busy.current = false; setPending(false); }
  }

  return <main className="mx-auto w-full max-w-lg flex-1 px-6 py-12 sm:py-20">
    <h1 className="text-3xl font-semibold tracking-tight">{titles[mode]}</h1>
    <p className="mt-3">{mode === "register" ? "Use your institutional email. Verification is required before posting, applying or sending interest requests." :
      mode === "reset-password" ? "Open the link from your recovery email. It expires 30 minutes after issue and can be used once." :
      mode === "forgot-password" ? "Enter your email to request password recovery." : "Access your university opportunities and account."}</p>
    {unavailable && <p role="alert" className="mt-6">Authentication is unavailable in this environment.</p>}
    {message && <p role="alert" className="mt-6">{message}</p>}
    {complete ? <div role="status" className="mt-8 space-y-4">
      <p>{mode === "register" ? "Your account is pending verification. Check your institutional inbox when verification delivery is enabled." :
        mode === "forgot-password" ? "If the account exists, a recovery request has been scheduled. Check your inbox when delivery is available." :
        mode === "reset-password" ? "Your password has changed and previous sessions have been revoked." : "You are signed in."}</p>
      <Link className="underline" href={mode === "login" ? "/account" : "/login"}>{mode === "login" ? "Continue to your account" : "Go to sign in"}</Link>
    </div> : <form onSubmit={submit} className="mt-8 space-y-5">
      {mode === "register" && <>
        <Field error={fields.name} label="Name" name="name" autoComplete="name" />
        <label className="block">Account type<select name="role" defaultValue="student" className="mt-2 block w-full rounded border bg-transparent p-3">
          <option value="student">Student</option><option value="owner">Opportunity owner</option>
        </select></label>
      </>}
      {mode !== "reset-password" && <Field error={fields.email} label={mode === "register" ? "Institutional email" : "Email"} name="email" type="email" autoComplete="username" />}
      {mode === "reset-password" && (fromLink ? <p role="status">Recovery link ready. Choose a password to continue.</p> : <Field label="Recovery credential (manual fallback)" name="token" type="password" autoComplete="off" />)}
      {mode !== "forgot-password" && <Field error={fields.password} label={mode === "login" ? "Password" : "Password (at least 10 characters)"} name="password" type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} />}
      <button type="submit" disabled={pending || unavailable || !ready} className="w-full rounded bg-[var(--foreground)] px-4 py-3 font-medium text-[var(--background)] disabled:opacity-50">{pending ? "Please wait…" : titles[mode]}</button>
    </form>}
    <nav aria-label="Account help" className="mt-8 flex flex-wrap gap-x-6 gap-y-3 text-sm underline">
      {mode !== "login" && <Link href="/login">Sign in</Link>}{mode !== "register" && <Link href="/register">Register</Link>}{mode !== "forgot-password" && <Link href="/forgot-password">Forgot password?</Link>}
    </nav>
  </main>;
}

function Field({ label, error, ...props }: { label: string; error?: string; name: string; type?: string; autoComplete: string }) {
  const [visible, setVisible] = useState(false);
  const password = props.type === "password";
  const id = "auth-" + props.name;
  return <div>
    <label htmlFor={id} className="block">{label}</label>
    <div className="mt-2 flex rounded border">
      <input {...props} id={id} type={password && visible ? "text" : props.type}
        required aria-invalid={Boolean(error)} aria-describedby={error ? id + "-error" : undefined}
        className="min-w-0 flex-1 rounded bg-transparent p-3" />
      {password && <button type="button" aria-label={(visible ? "Hide " : "Show ") + label.toLowerCase()}
        aria-pressed={visible} onClick={() => setVisible(!visible)} className="px-3 text-sm underline">
        {visible ? "Hide" : "Show"}
      </button>}
    </div>
    {error && <p id={id + "-error"} className="mt-2 text-sm">{error}</p>}
  </div>;
}
