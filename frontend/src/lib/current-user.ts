
// Shared frontend authentication port (WBS-1.1).
// The real authentication implementation belongs to WBS-1.1.

export type UserRole = "student" | "owner" | "admin";

/** The authenticated user's ID, or null when unknown. */
export function getCurrentUserId(): string | null {
  return null;
}

/** The authenticated user's role, or null when unknown. */
export function getCurrentUserRole(): UserRole | null {
  return null;
}
