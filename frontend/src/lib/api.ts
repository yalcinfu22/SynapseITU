const DEFAULT_API_BASE_URL = "http://localhost:8000";

/** Backend base URL, without a trailing slash. */
export function getApiBaseUrl(): string {
  const base = process.env.NEXT_PUBLIC_API_BASE_URL || DEFAULT_API_BASE_URL;
  return base.replace(/\/+$/, "");
}

/** Build an absolute backend URL from a path such as `/health`. */
export function buildApiUrl(path: string): string {
  return `${getApiBaseUrl()}${path.startsWith("/") ? path : `/${path}`}`;
}

/** A non-2xx answer. `code` comes from the unified error body (ADR-0004, NFR-19). */
export class ApiRequestError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    public readonly fields: readonly string[] = [],
  ) {
    super(`API request failed: ${status} ${code}`);
  }
}

/** Code and invalid field names of the unified error body, shared by every request path. */
export function parseErrorBody(body: unknown): { code: string; fields: string[] } {
  const error = (body as { error?: { code?: unknown; fields?: unknown } } | null)?.error;
  const fields = Array.isArray(error?.fields)
    ? error.fields
        .map((item: { field?: unknown } | null) => item?.field)
        .filter((name: unknown): name is string => typeof name === "string")
    : [];
  return { code: typeof error?.code === "string" ? error.code : "http_error", fields };
}

/** Typed JSON GET/POST helper; throws ApiRequestError on non-2xx responses. */
export async function apiFetch<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const res = await fetch(buildApiUrl(path), {
    ...init,
    headers: { Accept: "application/json", ...init?.headers },
  });
  if (!res.ok) {
    const { code, fields } = parseErrorBody(await res.json().catch(() => null));
    throw new ApiRequestError(res.status, code, fields);
  }
  return (await res.json()) as T;
}

/** Temporary transport failure is not evidence that an account was revoked. */
export function isTransientSessionError(error: unknown): boolean {
  return error instanceof ApiRequestError ? error.status === 429 || error.status >= 500
    : error instanceof TypeError || (error instanceof DOMException && ["TimeoutError", "AbortError", "NetworkError"].includes(error.name));
}
