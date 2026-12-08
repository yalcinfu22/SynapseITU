import { ApiRequestError, buildApiUrl } from "@/lib/api";

export const MAX_CV_BYTES = 10_000_000;

export const DEGREE_LEVELS = [
  "bachelor_student",
  "bachelor",
  "master_student",
  "master",
  "phd_student",
  "phd",
] as const;

export type DegreeLevel = (typeof DEGREE_LEVELS)[number];

export interface EducationEntry {
  institution: string;
  degree_level: DegreeLevel;
  field: string;
  start_date: string;
  end_date: string | null;
  grade: number | null;
  grade_scale: number | null;
}

export interface ProjectEntry {
  title: string;
  description: string;
}

export interface ProfilePreferences {
  locations: string[];
  opportunity_types: string[];
}

export interface ProfileData {
  education: EducationEntry[];
  skills: string[];
  projects: ProjectEntry[];
  interests: string[];
  preferences: ProfilePreferences;
}

export interface ProfileCompleteness {
  completed_sections: number;
  total_sections: number;
  percentage: number;
  qualifies_for_reward: boolean;
}

export interface ProfileOut extends ProfileData {
  completeness: ProfileCompleteness;
}

export interface CvConsentDisclosure {
  consent_version: string;
  external_services: string[];
}

export interface CvDocument {
  id: string;
  size_bytes: number;
  consent_version: string;
  consented_at: string;
  uploaded_at: string;
}

export interface CvSummary {
  skills: string[];
  interests: string[];
}

export type CvSummaryResult =
  | { status: "pending"; summary: null }
  | { status: "ready"; summary: CvSummary };

export interface ProfileFieldError {
  field: string;
  code: string;
}

export class ProfileRequestError extends ApiRequestError {
  constructor(
    status: number,
    code: string,
    public readonly fields: ProfileFieldError[] = [],
  ) {
    super(status, code);
    this.name = "ProfileRequestError";
  }
}

const PROFILE_URL = "/profiles/me";
const CV_URL = `${PROFILE_URL}/cv`;

async function request<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");

  const response = await fetch(buildApiUrl(path), {
    ...init,
    headers,
    credentials: "include",
    cache: "no-store",
  });

  if (!response.ok) {
    let code = "http_error";
    let fields: ProfileFieldError[] = [];

    try {
      const body = await response.json();
      const error = body?.error;

      if (typeof error?.code === "string") {
        code = error.code;
      }

      if (Array.isArray(error?.fields)) {
        fields = (error.fields as unknown[])
          .filter(
            (item: unknown): item is ProfileFieldError =>
              typeof item === "object" &&
              item !== null &&
              "field" in item &&
              "code" in item &&
              typeof item.field === "string" &&
              typeof item.code === "string",
          )
          .map(({ field, code }) => ({ field, code }));
      }
    } catch {
      // Never expose an unparsed server response to the user.
    }

    throw new ProfileRequestError(
      response.status,
      code,
      fields,
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export function getProfile(
  signal?: AbortSignal,
): Promise<ProfileOut> {
  return request<ProfileOut>(PROFILE_URL, { signal });
}

export function updateProfile(
  changes: Partial<ProfileData>,
  signal?: AbortSignal,
): Promise<ProfileOut> {
  return request<ProfileOut>(PROFILE_URL, {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(changes),
    signal,
  });
}

export function getCvConsent(
  signal?: AbortSignal,
): Promise<CvConsentDisclosure> {
  return request<CvConsentDisclosure>(
    `${CV_URL}/consent`,
    { signal },
  );
}

export async function getCv(
  signal?: AbortSignal,
): Promise<CvDocument | null> {
  try {
    return await request<CvDocument>(
      CV_URL,
      { signal },
    );
  } catch (error) {
    if (
      error instanceof ApiRequestError &&
      error.status === 404 &&
      error.code === "cv_not_found"
    ) {
      return null;
    }

    throw error;
  }
}

export function uploadCv(
  file: File,
  consentVersion: string,
  accepted: boolean,
  signal?: AbortSignal,
): Promise<CvDocument> {
  const body = new FormData();

  body.append("file", file);
  body.append("accepted", accepted ? "true" : "false");
  body.append("consent_version", consentVersion);

  // The browser supplies Content-Type and the multipart boundary.
  // Do not manually set the Content-Type header.
  return request<CvDocument>(CV_URL, {
    method: "POST",
    body,
    signal,
  });
}

export function deleteCv(
  signal?: AbortSignal,
): Promise<void> {
  return request<void>(CV_URL, {
    method: "DELETE",
    signal,
  });
}

export async function getCvSummary(
  signal?: AbortSignal,
): Promise<CvSummaryResult | null> {
  try {
    return await request<CvSummaryResult>(
      `${CV_URL}/summary`,
      { signal },
    );
  } catch (error) {
    if (
      error instanceof ApiRequestError &&
      error.status === 404 &&
      error.code === "cv_not_found"
    ) {
      return null;
    }

    throw error;
  }
}

export function isAccessError(
  error: unknown,
): error is ApiRequestError {
  return (
    error instanceof ApiRequestError &&
    (error.status === 401 || error.status === 403)
  );
}

export function fieldHasError(
  fields: ProfileFieldError[],
  path: string,
): boolean {
  return fields.some(
    ({ field }) =>
      field === path ||
      field.startsWith(`${path}.`),
  );
}

export function parseTerms(value: string): string[] {
  return value
    .split("\n")
    .map((item) => item.trim())
    .filter(Boolean);
}