import { ApiRequestError } from "@/lib/api";
import type { AuthenticatedRequestOptions } from "@/lib/browser-session";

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
  /** The working time the student looks for; the search marks the results that fit it. */
  work_time?: "full_time" | "part_time" | "flexible" | null;
}

/** A language the student speaks, at a CEFR level (ISO 639-1 code, as in requirements). */
export interface LanguageEntry {
  code: string;
  level: string;
}

export interface ProfileData {
  education: EducationEntry[];
  skills: string[];
  /** Eligibility data for language requirements; not one of the five completeness sections. */
  languages: LanguageEntry[];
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
  // An AI model writes these two from the CV text, and the server checks them. A summary
  // that was made before they existed has neither.
  highlights?: string | null;
  inferred_interests?: string[];
}

export type CvSummaryResult =
  | { status: "pending"; summary: null }
  | { status: "unsupported"; summary: null }
  | { status: "exhausted"; summary: null }
  | { status: "ready"; summary: CvSummary };

export interface ProfileFieldError {
  field: string;
  code: string;
}

export class ProfileRequestError extends ApiRequestError {
  constructor(
    status: number,
    code: string,
    public readonly fieldErrors: ProfileFieldError[] = [],
  ) {
    super(status, code, fieldErrors.map(({ field }) => field));
    this.name = "ProfileRequestError";
  }
}

const PROFILE_URL = "/profiles/me";
const CV_URL = `${PROFILE_URL}/cv`;

export type ProfileTransport = <T>(
  path: string,
  options?: AuthenticatedRequestOptions,
) => Promise<T>;

export function createProfileApi(transport: ProfileTransport) {
  async function request<T>(path: string, options: AuthenticatedRequestOptions = {}): Promise<T> {
    try {
      return await transport<T>(path, options);
    } catch (error) {
      if (error instanceof ApiRequestError) {
        throw new ProfileRequestError(error.status, error.code,
          error.fields.map((field) => ({ field, code: "invalid_field" })));
      }
      throw error;
    }
  }

  function getProfile(
    signal?: AbortSignal,
  ): Promise<ProfileOut> {
    return request<ProfileOut>(PROFILE_URL, { signal });
  }

  function updateProfile(
    changes: Partial<ProfileData>,
    signal?: AbortSignal,
  ): Promise<ProfileOut> {
    return request<ProfileOut>(PROFILE_URL, {
      method: "PATCH",
      body: changes,
      signal,
    });
  }

  function getCvConsent(
    signal?: AbortSignal,
  ): Promise<CvConsentDisclosure> {
    return request<CvConsentDisclosure>(
      `${CV_URL}/consent`,
      { signal },
    );
  }

  async function getCv(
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

  function uploadCv(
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
      timeoutMs: 60_000,
      signal,
    });
  }

  function deleteCv(
    signal?: AbortSignal,
  ): Promise<void> {
    return request<void>(CV_URL, {
      method: "DELETE",
      signal,
    });
  }

  async function getCvSummary(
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

  return { getProfile, updateProfile, getCv, getCvConsent, uploadCv, deleteCv, getCvSummary };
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
