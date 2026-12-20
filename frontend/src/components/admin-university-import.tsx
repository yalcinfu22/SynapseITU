"use client";

import { useEffect, useRef, useState } from "react";
import { IMPORT_RUNS, sourceLink, type ImportRun, type ImportRunDetail } from "@/lib/university-import";
import { Feedback, secondary } from "./admin-common";
import { useAuth } from "./auth-provider";
import { useAdminLanguage } from "./admin-shell";

const texts = {
  en: {
    intro: "Review recent import runs and source failures without modifying stored university data.",
    refresh: "Refresh runs", noRuns: "No import runs yet.", select: "View run details",
    selected: "Run details", started: "Started", finished: "Finished", succeeded: "Successful sources",
    failed: "Failed sources", lastSuccess: "Last successful update", reason: "Failure reason",
    source: "Source link", attempts: "Attempts", seen: "Records seen", changed: "Changed",
    archived: "Archived", noSources: "No source results for this run.", notAvailable: "Not available",
    statuses: { running: "Running", succeeded: "Succeeded", partial: "Partial success", failed: "Failed" },
  },
  tr: {
    intro: "Kayıtlı üniversite verilerini değiştirmeden son aktarımları ve kaynak hatalarını inceleyin.",
    refresh: "Aktarımları yenile", noRuns: "Henüz veri aktarımı yok.", select: "Aktarım ayrıntılarını göster",
    selected: "Aktarım ayrıntıları", started: "Başlangıç", finished: "Bitiş", succeeded: "Başarılı kaynaklar",
    failed: "Başarısız kaynaklar", lastSuccess: "Son başarılı güncelleme", reason: "Hata nedeni",
    source: "Kaynak bağlantısı", attempts: "Deneme sayısı", seen: "İncelenen kayıtlar", changed: "Değişen",
    archived: "Arşivlenen", noSources: "Bu aktarım için kaynak sonucu yok.", notAvailable: "Mevcut değil",
    statuses: { running: "Devam ediyor", succeeded: "Başarılı", partial: "Kısmen başarılı", failed: "Başarısız" },
  },
};

export function AdminUniversityImport({ initialRunId }: { initialRunId?: string }) {
  const { get } = useAuth();
  const { t: admin, language } = useAdminLanguage();
  const t = texts[language];
  const [runs, setRuns] = useState<ImportRun[]>([]);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState<unknown>(null);
  const [detail, setDetail] = useState<ImportRunDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(!!initialRunId);
  const [detailError, setDetailError] = useState<unknown>(null);
  const sequence = useRef(0);

  useEffect(() => {
    let live = true;
    void get<ImportRun[]>(IMPORT_RUNS + "?limit=20").then(
      items => { if (live) { setRuns(items); setLoading(false); } },
      error => { if (live) { setListError(error); setLoading(false); } },
    );
    return () => { live = false; sequence.current++; };
  }, [get, revision]);

  function refresh() {
    sequence.current++;
    setDetail(null);
    setDetailError(null);
    setDetailLoading(false);
    setRuns([]);
    setListError(null);
    setLoading(true);
    setRevision(value => value + 1);
  }

  async function select(id: string) {
    const token = ++sequence.current;
    setDetail(null);
    setDetailError(null);
    setDetailLoading(true);
    try {
      const result = await get<ImportRunDetail>(IMPORT_RUNS + "/" + encodeURIComponent(id));
      if (token === sequence.current) setDetail(result);
    } catch (error) {
      if (token === sequence.current) setDetailError(error);
    } finally {
      if (token === sequence.current) setDetailLoading(false);
    }
  }

  useEffect(() => {
    if (!initialRunId) return;
    let live = true;
    const token = ++sequence.current;
    void get<ImportRunDetail>(IMPORT_RUNS + "/" + encodeURIComponent(initialRunId)).then(
      result => {
        if (live && token === sequence.current) {
          setDetail(result);
          setDetailLoading(false);
        }
      },
      error => {
        if (live && token === sequence.current) {
          setDetailError(error);
          setDetailLoading(false);
        }
      },
    );
    return () => { live = false; };
  }, [get, initialRunId]);

  const time = (value: string | null) => value
    ? new Date(value).toLocaleString(language === "tr" ? "tr-TR" : "en-GB")
    : t.notAvailable;

  return (
    <section className="space-y-5">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-2">
          <h2 className="text-2xl font-semibold">{admin.importStatus}</h2>
          <p>{t.intro}</p>
        </div>
        <button type="button" className={secondary} disabled={loading} onClick={refresh}>{t.refresh}</button>
      </header>

      <Feedback loading={loading} error={listError} />
      {!loading && !listError && runs.length === 0 && <p>{t.noRuns}</p>}
      <ul className="divide-y rounded border">
        {runs.map(run => (
          <li key={run.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
            <div className="min-w-0 space-y-1">
              <h3 className="font-semibold">{t.statuses[run.outcome]}</h3>
              <p>{t.started}: <time dateTime={run.started_at}>{time(run.started_at)}</time></p>
              <p>{t.finished}: {time(run.finished_at)}</p>
              <p>{t.succeeded}: {run.succeeded_sources} · {t.failed}: {run.failed_sources}</p>
            </div>
            <button type="button" className={secondary} onClick={() => void select(run.id)}>
              {t.select}
            </button>
          </li>
        ))}
      </ul>

      <Feedback loading={detailLoading} error={detailError} />
      {detail && (
        <section aria-label={t.selected} className="space-y-4 rounded border p-4">
          <h3 className="text-lg font-semibold">{t.selected} — {t.statuses[detail.outcome]}</h3>
          <p>{t.started}: {time(detail.started_at)}</p>
          {detail.sources.length === 0 && <p>{t.noSources}</p>}
          <div className="grid gap-3 md:grid-cols-2">
            {detail.sources.map(source => {
              const href = sourceLink(source.source_url);
              return (
                <article key={source.source_key} className="min-w-0 space-y-2 rounded border p-3">
                  <h4 className="break-all font-semibold">{source.source_key} — {t.statuses[source.status]}</h4>
                  <p>{t.lastSuccess}: {time(source.last_success_at)}</p>
                  {source.error_reason && <p className="break-words">{t.reason}: {source.error_reason}</p>}
                  <p>{t.attempts}: {source.attempts}</p>
                  <p>{t.seen}: {source.records_seen} · {t.changed}: {source.records_changed} · {t.archived}: {source.records_archived}</p>
                  <p className="break-all">{t.source}: {href
                    ? <a href={href} target="_blank" rel="noopener noreferrer" className="underline">{href}</a>
                    : t.notAvailable}</p>
                </article>
              );
            })}
          </div>
        </section>
      )}
    </section>
  );
}
