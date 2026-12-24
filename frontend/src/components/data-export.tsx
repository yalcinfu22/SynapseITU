"use client";

// "Export my data" on the account page, for every logged-in role (#140; background job of
// #253). The password is asked again and the export starts as a job. While it is prepared the
// page checks its state again; when it is ready, the zip can be downloaded for 24 hours.
// The password is never kept.
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useAuth } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { useLanguage } from "@/i18n/language-provider";
import { texts } from "@/i18n/resources/data-export";
import { ApiRequestError } from "@/lib/api";
import {
  canStart,
  downloadDataExport,
  latestDataExport,
  saveExport,
  startDataExport,
  type ExportJob,
} from "@/lib/data-export";
import { formatDateTime } from "@/lib/format-date";

type ErrorKey = keyof (typeof texts)["en"]["errors"];

function errorKey(err: unknown): ErrorKey {
  if (!(err instanceof ApiRequestError)) return "general";
  if (err.code === "invalid_password") return "invalid_password";
  if (err.status === 401) return "not_authenticated";
  if (err.code === "export_rate_limited") return "rate_limited";
  if (err.code === "export_expired") return "expired";
  if (err.status === 503) return "unavailable";
  return "general";
}

/** How often the page checks an export in preparation. */
export const POLL_MS = 5_000;

export function DataExport({ pollMs = POLL_MS }: { pollMs?: number }) {
  const { request } = useAuth();
  const { language } = useLanguage();
  const t = texts[language];
  const [job, setJob] = useState<ExportJob | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState<ErrorKey | null>(null);
  const [downloaded, setDownloaded] = useState(false);

  // Each change of ``version`` reads the state of the last export again.
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    let live = true;
    Promise.resolve()
      .then(() => latestDataExport(request))
      .then((latest) => {
        if (!live) return;
        setJob(latest ?? null);
        setLoadFailed(false);
      })
      .catch(() => { if (live) setLoadFailed(true); })
      .finally(() => { if (live) setLoaded(true); });
    return () => { live = false; };
  }, [request, version]);

  // While the file is prepared, ask again now and then; the notification also tells the user.
  const preparing = job?.state === "preparing";
  useEffect(() => {
    if (!preparing) return;
    const timer = setInterval(refresh, pollMs);
    return () => clearInterval(timer);
  }, [preparing, pollMs, refresh]);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (!password) {
      setError("required");
      return;
    }
    setBusy(true);
    setError(null);
    setDownloaded(false);
    try {
      setJob(await startDataExport(request, password));
    } catch (err) {
      setError(errorKey(err));
    } finally {
      setPassword("");
      setBusy(false);
    }
  }

  async function onDownload() {
    if (downloading || job === null) return;
    setDownloading(true);
    setError(null);
    try {
      saveExport(await downloadDataExport(request, job.id));
      setDownloaded(true);
    } catch (err) {
      setError(errorKey(err));
      if (err instanceof ApiRequestError && err.code === "export_expired") refresh();
    } finally {
      setDownloading(false);
    }
  }

  const fieldError = error === "invalid_password" || error === "required" ? t.errors[error] : undefined;
  const startable = loaded && canStart(job, new Date());
  const when = (value: string) => formatDateTime(value, language);

  return (
    <section aria-labelledby="data-export-title" className="space-y-3 border-t pt-6">
      <h2 id="data-export-title" className="text-xl font-semibold">{t.title}</h2>
      <p>{t.intro}</p>
      <p>{t.howItWorks}</p>
      <p className="text-sm text-[var(--muted)]">{t.keepSafe}</p>

      {!loaded && <p>{t.loading}</p>}
      {loadFailed && <p>{t.loadError}</p>}
      {job?.state === "preparing" && <p>{t.preparing}</p>}
      {job?.state === "failed" && <p>{t.failed}</p>}
      {job?.state === "expired" && <p>{t.expired}</p>}
      {job?.state === "ready" && job.expires_at && (
        <div className="space-y-2">
          <p>{t.ready(when(job.expires_at))}</p>
          <Button type="button" busy={downloading} onClick={() => void onDownload()}>
            {downloading ? t.downloading : t.download}
          </Button>
        </div>
      )}
      {downloaded && <p role="status">{t.downloaded}</p>}

      {startable ? (
        <form onSubmit={onSubmit} className="flex max-w-sm flex-col gap-3" noValidate>
          <FormField
            id="data-export-password"
            type="password"
            autoComplete="current-password"
            label={t.password}
            hint={t.passwordHint}
            error={fieldError}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <Button type="submit" busy={busy} className="self-start">
            {busy ? t.busy : t.submit}
          </Button>
        </form>
      ) : (
        loaded && job?.next_export_at && (
          <p className="text-sm text-[var(--muted)]">{t.nextAt(when(job.next_export_at))}</p>
        )
      )}
      {error && !fieldError && <p role="alert">{t.errors[error]}</p>}
    </section>
  );
}
