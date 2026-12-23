export const IMPORT_RUNS = "/admin/university-import/runs";
export type ImportStatus = "running" | "succeeded" | "partial" | "failed";

export type ImportRun = {
  id: string;
  started_at: string;
  finished_at: string | null;
  outcome: ImportStatus;
  succeeded_sources: number;
  failed_sources: number;
};

export type ImportSource = {
  source_key: string;
  source_url: string;
  last_success_at: string | null;
  status: ImportStatus;
  attempts: number;
  records_seen: number;
  records_changed: number;
  records_archived: number;
  error_reason: string | null;
  started_at: string;
  finished_at: string | null;
};

export type ImportRunDetail = ImportRun & { sources: ImportSource[] };

/** Only HTTP(S) source links without embedded credentials are navigable. */
export function sourceLink(value: string): string | null {
  try {
    const url = new URL(value);
    return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password
      ? url.href : null;
  } catch {
    return null;
  }
}
