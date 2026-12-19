"use client";

import Link from "next/link";
import { useLanguage } from "@/i18n/language-provider";
import { useAuth } from "./auth-provider";
import { en, tr } from "./admin-texts";

export function useAdminLanguage() {
  const { language } = useLanguage();
  return { language, t: language === "tr" ? tr : en };
}

export function AdminShell({ children }: { children: React.ReactNode }) {
  const { user, ready, unavailable } = useAuth();
  const { setLanguage } = useLanguage();
  const { language, t } = useAdminLanguage();
  return <main id="main-content" tabIndex={-1} lang={language} className="mx-auto w-full max-w-5xl flex-1 space-y-6 px-6 py-10">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-3xl font-semibold">{t.administration}</h1>
        <label>{t.language}<select aria-label={t.language} value={language} onChange={e=>setLanguage(e.target.value === "tr" ? "tr" : "en")} className="ml-3 rounded border bg-transparent p-2">
          <option value="en">English</option><option value="tr">Türkçe</option>
        </select></label>
      </div>
      {!ready ? <p role="status">{t.loading}</p> :
        unavailable || !user?.id || user.role !== "admin" || user.suspended ? <section><p role="alert">{t.denied}</p><Link href="/login" className="underline">{t.login}</Link></section> :
        <section key={`${user.id}:${user.sessionGeneration}`} className="space-y-6">
          <nav aria-label={t.administration} className="flex flex-wrap gap-5 border-b pb-4 underline">
            <Link href="/administration">{t.dashboard}</Link><Link href="/administration/users">{t.users}</Link>
            <Link href="/administration/moderation">{t.moderation}</Link>
            <Link href="/administration/settings">{t.settings}</Link><Link href="/administration/audit">{t.audit}</Link>
            <Link href="/administration/university-import">{t.importStatus}</Link>
          </nav>
          {children}
        </section>}
    </main>;
}

export function Dashboard() {
  const {t} = useAdminLanguage();
  return <section className="space-y-4"><h2 className="text-2xl font-semibold">{t.dashboard}</h2>
    <p>{t.intro}</p><ul className="space-y-3 underline">
      <li><Link href="/administration/users">{t.users}</Link></li>
      <li><Link href="/administration/moderation">{t.moderation}</Link></li>
      <li><Link href="/administration/settings">{t.settings}</Link></li>
      <li><Link href="/administration/audit">{t.audit}</Link></li>
      <li><Link href="/administration/university-import">{t.importStatus}</Link></li>
    </ul></section>;
}
