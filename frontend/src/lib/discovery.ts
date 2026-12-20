// WBS-8.3: independent Discovery client.
// O12 routing and authenticated transport are supplied by the owner.

import type {
  DiscoveryCapability,
  DiscoveryPath,
} from "@/lib/discovery-transport";

export type DiscoveryAction = "summary" | "interests";

export type DiscoveryOutcome =
  | "ok"
  | "empty"
  | "no_cv_summary"
  | "no_interests"
  | "switch_off";

export type DiscoveryMode = "similarity" | "full_text";

export type PublicationStatus = "open" | "closed" | "archived";

export interface DiscoveryItem {
  opportunity_id: string;
  title: string;
  institution: string;
  status: PublicationStatus;
  deadline: string | null;
  link: string;
}

export interface DiscoveryResult {
  outcome: DiscoveryOutcome;
  mode: DiscoveryMode | null;
  coverage_degraded: boolean;
  items: DiscoveryItem[];
}

const MAX_RESULTS = 20;
const DEFAULT_LIMIT = 10;

// The backend bounds raw public title/institution input to 1024
// Unicode code points. Allow up to 2048 UTF-16 code units here.
const MAX_PUBLIC_TEXT = 2048;

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

const DATETIME_PATTERN =
  /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})?$/;

function invalidResponse(): never {
  // Do not include raw response values in errors or logs.
  throw new Error("Invalid Discovery response.");
}

function record(value: unknown): Record<string, unknown> {
  if (
    typeof value !== "object" ||
    value === null ||
    Array.isArray(value)
  ) {
    return invalidResponse();
  }

  return value as Record<string, unknown>;
}

function requireKeys(
  value: Record<string, unknown>,
  keys: readonly string[],
): void {
  // Accept additive fields, but still require the current contract.
  // The explicit projections below discard unrecognized values.
  if (keys.some((key) => !Object.hasOwn(value, key))) {
    invalidResponse();
  }
}

function publicText(value: unknown): string {
  if (
    typeof value !== "string" ||
    value.trim().length === 0 ||
    value.length > MAX_PUBLIC_TEXT
  ) {
    return invalidResponse();
  }

  return value;
}

function deadline(value: unknown): string | null {
  if (value === null) return null;

  if (
    typeof value !== "string" ||
    value.length > 40 ||
    !DATETIME_PATTERN.test(value)
  ) {
    return invalidResponse();
  }

  // Date.parse alone accepts some impossible calendar dates
  // by normalizing them into a different day or month.
  const year = Number(value.slice(0, 4));
  const month = Number(value.slice(5, 7));
  const day = Number(value.slice(8, 10));
  const hour = Number(value.slice(11, 13));
  const minute = Number(value.slice(14, 16));
  const second = Number(value.slice(17, 19));

  if (
    year < 1 ||
    month < 1 ||
    month > 12 ||
    hour > 23 ||
    minute > 59 ||
    second > 59
  ) {
    return invalidResponse();
  }

  const leap =
    year % 4 === 0 &&
    (year % 100 !== 0 || year % 400 === 0);

  const daysInMonth = [
    31,
    leap ? 29 : 28,
    31,
    30,
    31,
    30,
    31,
    31,
    30,
    31,
    30,
    31,
  ];

  if (
    day < 1 ||
    day > daysInMonth[month - 1] ||
    !Number.isFinite(Date.parse(value))
  ) {
    return invalidResponse();
  }

  // Preserve the supplied precision and timezone representation.
  return value;
}

function decodeItem(input: unknown): DiscoveryItem {
  const value = record(input);

  requireKeys(value, [
    "opportunity_id",
    "title",
    "institution",
    "status",
    "deadline",
    "link",
  ]);

  const id = value.opportunity_id;

  if (
    typeof id !== "string" ||
    !UUID_PATTERN.test(id)
  ) {
    return invalidResponse();
  }

  const status = value.status;

  if (
    status !== "open" &&
    status !== "closed" &&
    status !== "archived"
  ) {
    return invalidResponse();
  }

  // Only the exact canonical internal link is accepted.
  // Never navigate to an arbitrary URL supplied by a response.
  const link = `/opportunities/${id}`;

  if (value.link !== link) {
    return invalidResponse();
  }

  return {
    opportunity_id: id,
    title: publicText(value.title),
    institution: publicText(value.institution),
    status,
    deadline: deadline(value.deadline),
    link,
  };
}

export function decodeDiscoveryResult(
  input: unknown,
  maxResults = MAX_RESULTS,
): DiscoveryResult {
  const value = record(input);

  requireKeys(value, [
    "outcome",
    "mode",
    "coverage_degraded",
    "items",
  ]);

  const outcome = value.outcome;

  if (
    outcome !== "ok" &&
    outcome !== "empty" &&
    outcome !== "no_cv_summary" &&
    outcome !== "no_interests" &&
    outcome !== "switch_off"
  ) {
    return invalidResponse();
  }

  const mode = value.mode;

  if (
    mode !== null &&
    mode !== "similarity" &&
    mode !== "full_text"
  ) {
    return invalidResponse();
  }

  const degraded = value.coverage_degraded;

  if (typeof degraded !== "boolean") {
    return invalidResponse();
  }

  if (
    !Array.isArray(value.items) ||
    value.items.length > Math.min(MAX_RESULTS, maxResults)
  ) {
    return invalidResponse();
  }

  const completed = outcome === "ok" || outcome === "empty";

  if (completed) {
    if (mode === null) {
      return invalidResponse();
    }

    if (
      (outcome === "ok" && value.items.length === 0) ||
      (outcome === "empty" && value.items.length !== 0)
    ) {
      return invalidResponse();
    }
  } else if (
    mode !== null ||
    degraded ||
    value.items.length !== 0
  ) {
    return invalidResponse();
  }

  const items: DiscoveryItem[] = [];
  const ids = new Set<string>();

  for (const raw of value.items) {
    const item = decodeItem(raw);

    if (ids.has(item.opportunity_id)) {
      return invalidResponse();
    }

    ids.add(item.opportunity_id);
    items.push(item);
  }

  return {
    outcome,
    mode,
    coverage_degraded: degraded,
    items,
  };
}

export async function runDiscovery(
  capability: DiscoveryCapability,
  action: DiscoveryAction,
  signal: AbortSignal,
): Promise<DiscoveryResult> {
  const path: DiscoveryPath =
    action === "summary"
      ? "/discovery/search"
      : "/discovery/interests";

  const init: RequestInit = {
    method: "POST",
    cache: "no-store",
    redirect: "error",
    signal,
    headers: {
      Accept: "application/json",
      ...(action === "summary"
        ? { "Content-Type": "application/json" }
        : {}),
    },
    ...(action === "summary"
      ? { body: JSON.stringify({ limit: DEFAULT_LIMIT }) }
      : {}),
  };

  // The section sends neither student IDs nor personal source
  // text. Authentication and destination binding belong to O12.
  signal.throwIfAborted();

  // Settle the UI-facing promise on cancellation even when the
  // supplied transport ignores AbortSignal. Its late completion
  // cannot be decoded, rendered or treated as an active request.
  let onAbort: () => void = () => {};

  const cancelled = new Promise<never>((_, reject) => {
    onAbort = () => {
      reject(new Error("Discovery request cancelled."));
    };
  });

  signal.addEventListener("abort", onAbort, { once: true });

  try {
    signal.throwIfAborted();

    const response = await Promise.race([
      capability.request(path, init),
      cancelled,
    ]);

    signal.throwIfAborted();

    // Both current UI operations have a result limit of ten.
    return decodeDiscoveryResult(response, DEFAULT_LIMIT);
  } finally {
    signal.removeEventListener("abort", onAbort);
  }
}
