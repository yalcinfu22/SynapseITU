"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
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
  const pathname = usePathname();
  return <main id="main-content" tabIndex={-1} lang={language} className="mx-auto w-full max-w-5xl flex-1 space-y-4 px-4 py-6 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">{t.administration}</h1>
        <label>{t.language}<select aria-label={t.language} value={language} onChange={e=>setLanguage(e.target.value === "tr" ? "tr" : "en")} className="ml-3 rounded-md border border-[var(--input-border)] bg-[var(--surface)] p-2">
          <option value="en">English</option><option value="tr">Türkçe</option>
        </select></label>
      </div>
      {!ready ? <p role="status" className="rounded-[10px] border border-[var(--border)] bg-[var(--surface)] p-5 sm:p-6">{t.loading}</p> :
        unavailable || !user?.id || user.role !== "admin" || user.suspended ? <section className="rounded-[10px] border border-[var(--border)] bg-[var(--surface)] p-5 sm:p-6 space-y-2"><p role="alert">{t.denied}</p><Link href="/login" className="text-action">{t.login}</Link></section> :
        <section key={`${user.id}:${user.sessionGeneration}`} className="overflow-hidden rounded-[10px] border border-[var(--border)] bg-[var(--surface)]">
          <nav aria-label={t.administration} className="flex gap-x-6 overflow-x-auto border-b border-[var(--border)] px-5 sm:px-6">
            {([["/administration", t.dashboard], ["/administration/users", t.users], ["/administration/moderation", t.moderation],
              ["/administration/verification", t.manualVerification],
              ["/administration/settings", t.settings], ["/administration/ai-usage", t.aiUsage], ["/administration/audit", t.audit], ["/administration/university-import", t.importStatus],
              ["/administration/institutions", t.institutions]] as const).map(([href, label]) =>
              <Link key={href} href={href} aria-current={pathname === href ? "page" : undefined}
                className={`inline-flex min-h-12 shrink-0 items-center text-sm font-semibold ${pathname === href ? "text-[var(--foreground)] shadow-[inset_0_-3px_0_var(--primary)]" : "text-[var(--muted)] hover:text-[var(--foreground)]"}`}>{label}</Link>)}
          </nav>
          <div className="space-y-6 p-5 sm:p-6">{children}</div>
        </section>}
    </main>;
}

export function Dashboard() {
  const {t} = useAdminLanguage();
  return <section className="space-y-4"><h2 className="text-xl font-semibold">{t.dashboard}</h2>
    <p className="text-[var(--muted)]">{t.intro}</p><ul className="grid gap-3 sm:grid-cols-2 [&_a]:flex [&_a]:min-h-12 [&_a]:items-center [&_a]:rounded-md [&_a]:border [&_a]:border-[var(--border)] [&_a]:px-4 [&_a]:font-semibold [&_a]:text-[var(--primary)] [&_a:hover]:bg-[var(--surface-hover)]">
      <li><Link href="/administration/users">{t.users}</Link></li>
      <li><Link href="/administration/moderation">{t.moderation}</Link></li>
      <li><Link href="/administration/verification">{t.manualVerification}</Link></li>
      <li><Link href="/administration/settings">{t.settings}</Link></li>
      <li><Link href="/administration/ai-usage">{t.aiUsage}</Link></li>
      <li><Link href="/administration/audit">{t.audit}</Link></li>
      <li><Link href="/administration/university-import">{t.importStatus}</Link></li>
      <li><Link href="/administration/institutions">{t.institutions}</Link></li>
    </ul></section>;
}
