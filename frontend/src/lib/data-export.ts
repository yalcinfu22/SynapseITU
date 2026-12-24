// Export of the user's personal data as a zip file (#140; background job of #253).
// The export starts as a job; the user is notified when the zip is ready and downloads it
// here for 24 hours. The backend gives the zip as base64 in JSON; the page saves it as a file.

type Request = <T>(path: string, options?: { method: "POST"; body: object }) => Promise<T>;

export type ExportState = "preparing" | "ready" | "failed" | "expired";

export interface ExportJob {
  id: string;
  state: ExportState;
  created_at: string;
  finished_at: string | null;
  /** Until when a ready file can be downloaded. */
  expires_at: string | null;
  /** When the next export can start; null when it can start now (after a failure). */
  next_export_at: string; // 24 hours after this export, also a failed one
}

export interface DataExport {
  filename: string;
  content_type: string;
  content_base64: string;
}

/** Start an export. The password is checked again on the server (as for account deletion). */
export function startDataExport(request: Request, password: string): Promise<ExportJob> {
  return request<ExportJob>("/data-exports", { method: "POST", body: { password } });
}

/** The user's last export, or null when there is none. */
export function latestDataExport(request: Request): Promise<ExportJob | null> {
  return request<ExportJob | null>("/data-exports/latest");
}

export function downloadDataExport(request: Request, id: string): Promise<DataExport> {
  return request<DataExport>(`/data-exports/${encodeURIComponent(id)}/file`);
}

/** Whether a new export can start at ``now``. */
export function canStart(job: ExportJob | null, now: Date): boolean {
  return job === null || new Date(job.next_export_at) <= now;
}

export function exportBlob(data: DataExport): Blob {
  const binary = atob(data.content_base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return new Blob([bytes], { type: data.content_type });
}

/** Save the zip with the browser's download. The temporary link is removed at once. */
export function saveExport(data: DataExport): void {
  const url = URL.createObjectURL(exportBlob(data));
  const link = document.createElement("a");
  link.href = url;
  link.download = data.filename;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
