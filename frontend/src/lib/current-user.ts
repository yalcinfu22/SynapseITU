// The logged-in user of the browser (port for WBS-1.1).
// WBS-1.1 replaces the body. Until then nobody is known, so pages that keep data per user
// keep nothing (fails safe), as the backend answers 401 (ADR-0004, current_user.py).

/** The id of the logged-in user, or null when it is not known. */
export function getCurrentUserId(): string | null {
  return null;
}
