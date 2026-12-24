export const categories = [
  "application_status", "answers", "interest_requests", "deadlines",
  "moderation_outcomes", "question_boosts", "university_import_failures", "data_exports",
] as const;

export type Category = typeof categories[number];
export type NotificationKind =
  | "application_status" | "application_received" | "application_sent"
  | "answer" | "reply" | "interest_sent" | "interest_accepted"
  | "interest_declined" | "interest_withdrawn" | "deadline" | "post_hidden"
  | "user_warned" | "question_boost" | "university_import_failed"
  | "data_export_ready" | "data_export_failed";

export type Notice = {
  id: string;
  kind: NotificationKind;
  created_at: string;
  read_at: string | null;
  target: { kind: string; id: string };
};

/** `email` is the e-mail copy of the category's notices; older servers omit it. */
export type Preference = { category: Category; enabled: boolean; email?: boolean };
export type NotificationWrite =
  | { kind: "read"; id: string }
  | { kind: "preference"; category: Category; enabled: boolean }
  | { kind: "email"; category: Category; enabled: boolean };

export const inboxPageSize = 20;

export function inboxPath(after?: Notice) {
  const query = new URLSearchParams({ limit: String(inboxPageSize) });
  if (after) {
    query.set("after_time", after.created_at);
    query.set("after_id", after.id);
  }
  return "/notifications?" + query;
}
