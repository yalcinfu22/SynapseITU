// Export of the user's personal data as a zip file (#140, first phase).
// The backend answers with the zip as base64 in JSON; the page saves it as a file.

type Request = <T>(path: string, options: { method: "POST"; body: object; timeoutMs?: number }) => Promise<T>;

export interface DataExport {
  filename: string;
  content_type: string;
  content_base64: string;
}

/** Ask for the zip. The password is checked again on the server (as for account deletion). */
export function requestDataExport(request: Request, password: string): Promise<DataExport> {
  return request<DataExport>("/data-exports", {
    method: "POST",
    body: { password },
    timeoutMs: 60_000, // every module's tables are read at once
  });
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
