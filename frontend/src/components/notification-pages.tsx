"use client";

import Link from "next/link";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { categories, inboxPageSize, inboxPath, type Notice, type Preference } from "@/lib/notifications";
import { useAuth } from "./auth-provider";
import { useNotificationLanguage } from "./notification-navigation";
import { formatDateTime } from "@/lib/format-date";

const primary = "min-h-11 rounded-full px-5 py-2 font-semibold disabled:opacity-50 bg-[var(--primary)] text-[var(--primary-foreground)] hover:bg-[var(--primary-hover)]";
const secondary = "min-h-11 rounded-full px-5 py-2 font-semibold disabled:opacity-50 border border-[var(--input-border)] bg-[var(--surface)] hover:bg-[var(--surface-hover)]";
const PANEL = "rounded-[10px] border border-[var(--border)] bg-[var(--surface)] p-5 sm:p-6";

export function NotificationPage({ preferences = false }: { preferences?: boolean }) {
  const { ready, user, unavailable } = useAuth();
  const { language, setLanguage, t } = useNotificationLanguage();
  return <main id="main-content" tabIndex={-1} lang={language} className="mx-auto w-full max-w-3xl flex-1 space-y-4 px-4 py-6 sm:px-6">
    <div className="flex flex-wrap items-center justify-between gap-4">
      <h1 className="text-2xl font-semibold">{preferences ? t.preferences : t.inbox}</h1>
      <label>{t.language}
        <select value={language} onChange={event => setLanguage(event.target.value === "tr" ? "tr" : "en")}
          className="ml-3 rounded-md border border-[var(--input-border)] bg-[var(--surface)] p-2">
          <option value="en">English</option><option value="tr">Türkçe</option>
        </select>
      </label>
    </div>
    {!ready ? <p role="status" className={PANEL}>{t.loading}</p> : unavailable || !user?.id || user.suspended ?
      <div className={`${PANEL} space-y-2`}><p>{t.signIn}</p><Link className="text-action" href="/login">{t.login}</Link></div> :
      <section key={`${user.id}:${user.sessionGeneration}`} className={`${PANEL} space-y-4`}>
        {preferences
          ? <Link href="/inbox" className="text-action">{t.inbox}</Link>
          : <Link href="/inbox/preferences" className="text-action">{t.preferences}</Link>}
        {preferences ? <Preferences /> : <Inbox />}
      </section>}
  </main>;
}

function useNotificationOperationFence() {
  const { user, isCurrentIdentity } = useAuth();
  const live = useRef(false);
  useLayoutEffect(() => {
    live.current = true;
    return () => { live.current = false; };
  }, []);
  return () => live.current && !!user && !user.suspended &&
    isCurrentIdentity(user.id, user.sessionGeneration, user.role);
}

function useRows<T>(path: string) {
  const { get } = useAuth();
  const [state, setState] = useState<{ items: T[]; loading: boolean; failed: boolean }>({
    items: [], loading: true, failed: false,
  });
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let live = true;
    get<{ items: T[] }>(path).then(
      result => { if (live) setState({ items: result.items, loading: false, failed: false }); },
      () => { if (live) setState({ items: [], loading: false, failed: true }); },
    );
    return () => { live = false; };
  }, [get, path, revision]);

  return {
    ...state,
    reload() {
      setState({ items: [], loading: true, failed: false });
      setRevision(value => value + 1);
    },
    replace(updated: T, matches: (item: T) => boolean) {
      setState(current => ({
        ...current, items: current.items.map(item => matches(item) ? updated : item),
      }));
    },
  };
}

function Inbox() {
  const [cursor, setCursor] = useState<Notice>();
  const path = inboxPath(cursor);
  return <InboxRows key={path} path={path} setCursor={setCursor} />;
}

function InboxRows({ path, setCursor }: { path: string; setCursor: (notice?: Notice) => void }) {
  const { t, language, refreshBadge } = useNotificationLanguage();
  const { updateNotification, user } = useAuth();
  const data = useRows<Notice>(path);
  const busy = useRef(false);
  const isCurrent = useNotificationOperationFence();
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState(false);
  const last = data.items.at(-1);
  const pagingBlocked = pending || failed || data.loading || data.failed;

  async function markRead(id: string) {
    if (busy.current || failed || !isCurrent()) return;
    busy.current = true;
    setPending(true);
    try {
      const updated = await updateNotification<Notice>({ kind: "read", id });
      if (!isCurrent()) return;
      data.replace(updated, item => item.id === id);
      refreshBadge();
    } catch {
      if (isCurrent()) setFailed(true);
    } finally {
      busy.current = false;
      if (isCurrent()) setPending(false);
    }
  }

  return <div className="space-y-4">
    <ListFeedback loading={data.loading} failed={data.failed} empty={data.items.length === 0}
      updateFailed={failed} reload={() => { data.reload(); refreshBadge(); setFailed(false); }} />
    <ul className="divide-y divide-[var(--border)] border-y border-[var(--border)]">
      {data.items.map(item => <li key={item.id} className="flex flex-wrap items-center justify-between gap-4 py-4">
        <div className="space-y-1">
          <h2 className={item.read_at ? "font-normal" : "font-semibold"}>{t.kinds[item.kind] ?? t.unknown}</h2>
          <p className="text-sm text-[var(--muted)]"><span className="font-medium">{item.read_at ? t.read : t.unread}</span>
            {" · "}<time dateTime={item.created_at}>{formatDateTime(item.created_at, language)}</time>
          </p>
        </div>
        {user?.role === "admin" && item.kind === "university_import_failed" && item.target.kind === "university_import_run" &&
          <Link className="underline" href={`/administration/university-import?run=${encodeURIComponent(item.target.id)}`}>{t.importDetails}</Link>}
        {item.target.kind === "data_export" &&
          <Link className="underline" href="/account">{t.exportDetails}</Link>}
        {!item.read_at && <button className={secondary} disabled={pending || failed}
          onClick={() => void markRead(item.id)}>{t.markRead}</button>}
      </li>)}
    </ul>
    <div className="flex flex-wrap gap-3">
      <button className={secondary} disabled={pagingBlocked || path === inboxPath()} onClick={() => setCursor()}>{t.first}</button>
      <button className={secondary} disabled={pagingBlocked || data.items.length < inboxPageSize} onClick={() => setCursor(last)}>{t.next}</button>
    </div>
  </div>;
}

function Preferences() {
  const { t } = useNotificationLanguage();
  const { updateNotification } = useAuth();
  const data = useRows<Preference>("/notifications/preferences");
  const busy = useRef(false);
  const isCurrent = useNotificationOperationFence();
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState(false);
  const [saved, setSaved] = useState(false);

  async function save(preference: Preference, channel: "preference" | "email") {
    if (busy.current || failed || !isCurrent()) return;
    busy.current = true;
    setPending(true);
    setSaved(false);
    try {
      const current = channel === "email" ? preference.email !== false : preference.enabled;
      const updated = await updateNotification<Preference>({
        kind: channel, category: preference.category, enabled: !current,
      });
      if (!isCurrent()) return;
      data.replace(updated, item => item.category === preference.category);
      setSaved(true);
    } catch {
      if (isCurrent()) setFailed(true);
    } finally {
      busy.current = false;
      if (isCurrent()) setPending(false);
    }
  }

  return <div className="space-y-4">
    <p className="text-[var(--muted)]">{t.preferenceIntro}</p>
    <ListFeedback loading={data.loading} failed={data.failed} empty={data.items.length === 0}
      updateFailed={failed} reload={() => { data.reload(); setFailed(false); setSaved(false); }} />
    {saved && <p role="status">{t.saved}</p>}
    <ul className="divide-y divide-[var(--border)] border-y border-[var(--border)]">
      {data.items.filter(item => categories.includes(item.category)).map(item =>
        <li key={item.category} className="flex flex-wrap items-center justify-between gap-4 py-4">
          <span>{t.categories[item.category]}</span>
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-sm text-[var(--muted)]">{t.inApp}</span>
            <button type="button" role="switch" aria-label={t.categories[item.category]} aria-checked={item.enabled}
              className={item.enabled ? primary : secondary} disabled={pending || failed}
              onClick={() => void save(item, "preference")}>{item.enabled ? t.enabled : t.disabled}</button>
            {"email" in item && <>
              <span className="text-sm text-[var(--muted)]">{t.email}</span>
              {/* A copy needs the in-app notice, so e-mail is off while the inbox switch is. */}
              <button type="button" role="switch" aria-label={t.emailLabel(t.categories[item.category])}
                aria-checked={item.enabled && item.email !== false}
                className={item.enabled && item.email !== false ? primary : secondary}
                disabled={pending || failed || !item.enabled}
                onClick={() => void save(item, "email")}>{item.enabled && item.email !== false ? t.enabled : t.disabled}</button>
            </>}
          </div>
        </li>)}
    </ul>
  </div>;
}

function ListFeedback({ loading, failed, empty, updateFailed, reload }: {
  loading: boolean; failed: boolean; empty: boolean; updateFailed: boolean; reload: () => void;
}) {
  const { t } = useNotificationLanguage();
  if (loading) return <p role="status">{t.loading}</p>;
  if (failed || updateFailed) return <div className="space-y-2">
    <p role="alert">{failed ? t.loadError : t.unavailable}</p>
    <button className={secondary} onClick={reload}>{t.retry}</button>
  </div>;
  return empty ? <p>{t.empty}</p> : null;
}
