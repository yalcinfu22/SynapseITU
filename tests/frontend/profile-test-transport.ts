import { ApiRequestError, parseErrorBody } from "@/lib/api";
import type { AuthenticatedRequestOptions } from "@/lib/browser-session";

// Test-only feature transport. The separate browser-session tests exercise actual bearer
// dispatch and rotation; this adapter lets UI tests control only the feature response.
export async function profileTestTransport<T>(
  path: string, options: AuthenticatedRequestOptions = {},
): Promise<T> {
  const method = options.method ?? "GET";
  const payload = "body" in options ? options.body : undefined;
  const multipart = payload instanceof FormData;
  const headers = new Headers({ Accept: "application/json", Authorization: "Bearer synthetic" });
  if (payload && !multipart) headers.set("Content-Type", "application/json");
  const response = await fetch("http://api.test" + path, {
    method, headers, credentials: "omit", cache: "no-store",
    body: multipart ? payload as FormData : payload ? JSON.stringify(payload) : undefined,
    signal: options.signal,
  });
  if (!response.ok) {
    const { code, fields } = parseErrorBody(await response.json().catch(() => null));
    throw new ApiRequestError(response.status, code, fields);
  }
  return response.status === 204 ? undefined as T : await response.json() as T;
}
