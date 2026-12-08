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
    let code = "http_error";
    try {
      const body = await res.json();
      code = body?.error?.code ?? code;
    } catch {
      // The body is not JSON; keep the general code.
    }
    throw new ApiRequestError(res.status, code);
  }
  return (await res.json()) as T;
}
