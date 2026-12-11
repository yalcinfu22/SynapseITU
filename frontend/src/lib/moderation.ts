// Contract of GET/PATCH /admin/reports (backend admin/moderation_api.py and moderation_models.py).
export type ReportStatus = "open" | "resolved" | "dismissed";
export type ReportTarget = "post" | "user";
export type Visibility = "visible" | "hidden" | "removed";
export type ModerationAction = "hide" | "remove" | "warn" | "suspend" | "dismiss";

export type ReportItem = {
  id: string; created_at: string; post_id: string | null; target_user_id: string | null; status: ReportStatus;
};
export type PostContext = {
  id: string; board_id: string; thread_id: string; thread_title: string | null; body: string; visibility: Visibility;
};
export type HistoryEntry = { action: string; report_id: string; occurred_at: string };
export type ReportDetails = {
  report: ReportItem; status: ReportStatus; reason: string; subject_id: string | null;
  post: PostContext | null; author_history: HistoryEntry[]; resolved_at: string | null;
};

export const REPORT_PAGE_SIZE = 20;
export type ReportQuery = { status: ReportStatus; target: ReportTarget | ""; cursor?: { id: string; createdAt: string } };

/** Applied filters and both cursor fields. The cursor is the last row of the page just shown. */
export function reportsPath({ status, target, cursor }: ReportQuery): string {
  const params = new URLSearchParams({ limit: String(REPORT_PAGE_SIZE), status });
  if (target) params.set("target", target);
  if (cursor) {
    params.set("after_id", cursor.id);
    params.set("after_created_at", cursor.createdAt);
  }
  return "/admin/reports?" + params.toString();
}

/** Which actions the displayed state offers. The backend still decides and may answer 409. */
export function availableActions(detail: ReportDetails, adminId: string | undefined): ModerationAction[] {
  if (detail.status !== "open") return [];
  const actions: ModerationAction[] = [];
  const post = detail.post;
  if (post?.visibility === "visible") actions.push("hide");
  if (post && post.visibility !== "removed") actions.push("remove");
  if (detail.subject_id) {
    actions.push("warn");
    if (detail.subject_id !== adminId) actions.push("suspend");
  }
  actions.push("dismiss");
  return actions;
}
