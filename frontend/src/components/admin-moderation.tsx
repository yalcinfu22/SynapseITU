"use client";

import { useRef, useState } from "react";
import { ApiRequestError } from "@/lib/api";
import {
  REPORT_PAGE_SIZE, availableActions, reportsPath,
  type ModerationAction, type ReportDetails, type ReportItem, type ReportQuery, type ReportStatus, type ReportTarget,
} from "@/lib/moderation";
import { useAuth } from "./auth-provider";
import { useAdminLanguage } from "./admin-shell";
import { Confirmation, Feedback, Pagination, errorKey, type FeedbackKey, inputStyle, primary, secondary, useAdminList, useAdminOperationFence } from "./admin-common";
import { formatDateTime } from "@/lib/format-date";

type DetailState = { loading: boolean; data: ReportDetails | null; error: unknown };
const statuses: ReportStatus[] = ["open", "resolved", "dismissed"];
const targets: ReportTarget[] = ["post", "user"];

function moderationKey(error: unknown): FeedbackKey {
  if (error instanceof ApiRequestError) {
    if (error.code === "report_closed") return "reportClosed";
    if (error.code === "report_target_unavailable") return "targetUnavailable";
    if (error.status === 404) return "reportMissing";
  }
  return errorKey(error, true);
}

export function AdminModeration() {
  const { user, get, patch } = useAuth();
  const { t, language } = useAdminLanguage();
  const [query, setQuery] = useState<ReportQuery>({ status: "open", target: "" });
  const list = useAdminList<ReportItem>(reportsPath(query));
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<DetailState>({ loading: false, data: null, error: null });
  const [choice, setChoice] = useState<ModerationAction | null>(null);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState<FeedbackKey | null>(null);
  const sequence = useRef(0);
  const busy = useRef(false);
  const isCurrent = useAdminOperationFence();

  const when = (value: string) => formatDateTime(value, language);
  const statusText = { open: t.statusOpen, resolved: t.statusResolved, dismissed: t.statusDismissed };
  const visibilityText = { visible: t.visible, hidden: t.hidden, removed: t.removed };
  const actionText: Record<ModerationAction, string> = {
    hide: t.hidePost, remove: t.removePost, warn: t.warnUser, suspend: t.suspendUser, dismiss: t.dismissReport,
  };
  const outcomeText = (action: string) => actionText[action.replace("moderation.", "") as ModerationAction] ?? t.otherAction;
  const targetText = (item: ReportItem) => item.post_id ? t.targetPost : item.target_user_id ? t.targetUser : t.targetNone;

  async function loadDetail(id: string) {
    if (!isCurrent()) return;
    const current = ++sequence.current;
    setDetail({ loading: true, data: null, error: null });
    try {
      const data = await get<ReportDetails>("/admin/reports/" + encodeURIComponent(id));
      if (isCurrent() && current === sequence.current) setDetail({ loading: false, data, error: null });
    } catch (error) {
      if (isCurrent() && current === sequence.current) setDetail({ loading: false, data: null, error });
    }
  }

  function review(id: string) {
    setSelected(id); setChoice(null); setMessage(null);
    void loadDetail(id);
  }

  function close() {
    sequence.current++;
    setSelected(null); setChoice(null); setMessage(null);
    setDetail({ loading: false, data: null, error: null });
  }

  function applyFilters(form: HTMLFormElement) {
    const fields = new FormData(form);
    const status = statuses.find((value) => value === fields.get("status")) ?? "open";
    const target = targets.find((value) => value === fields.get("target")) ?? "";
    close();
    setQuery({ status, target });
    list.reload();
  }

  function paginate(next: boolean) {
    const last = list.items.at(-1);
    if (next && !last) return;
    close();
    setQuery(next && last
      ? { ...query, cursor: { id: last.id, createdAt: last.created_at } }
      : { status: query.status, target: query.target });
    list.reload();
  }

  async function confirm() {
    if (!choice || !selected || busy.current || !isCurrent()) return;
    busy.current = true; setPending(true); setMessage(null);
    const id = selected;
    try {
      // One request, never retried. Whatever happens, the next action starts from the stored state.
      await patch("/admin/reports/" + encodeURIComponent(id) + "/resolution", { action: choice, confirmed: true });
      if (isCurrent()) setMessage("saved");
    } catch (error) {
      if (isCurrent()) setMessage(moderationKey(error));
    } finally {
      busy.current = false;
      if (isCurrent()) {
        setChoice(null); setPending(false);
        void loadDetail(id); list.reload();
      }
    }
  }

  const data = detail.data;
  const actions = data ? availableActions(data, user?.id) : [];
  return <section className="space-y-6">
    <h2 className="text-2xl font-semibold">{t.moderation}</h2><p>{t.moderationNote}</p>
    <form onSubmit={(event) => { event.preventDefault(); applyFilters(event.currentTarget); }}
      className="grid items-end gap-4 sm:grid-cols-3">
      <label>{t.reportStatus}<select className={inputStyle} name="status" defaultValue={query.status}>
        {statuses.map((value) => <option key={value} value={value}>{statusText[value]}</option>)}</select></label>
      <label>{t.reportTarget}<select className={inputStyle} name="target" defaultValue={query.target}>
        <option value="">{t.all}</option>{targets.map((value) => <option key={value} value={value}>{value === "post" ? t.targetPost : t.targetUser}</option>)}</select></label>
      <button className={primary} disabled={pending}>{t.apply}</button>
    </form>
    <Feedback loading={list.loading} error={list.error} />
    {!list.loading && !list.error && list.items.length === 0 && <p>{t.empty}</p>}
    <ul className="divide-y">{list.items.map((item) => <li key={item.id} className="flex flex-wrap items-center justify-between gap-3 py-4">
      <p>{targetText(item)} · {statusText[item.status]} · <time dateTime={item.created_at}>{when(item.created_at)}</time></p>
      <button className={secondary} disabled={pending} aria-pressed={selected === item.id} onClick={() => review(item.id)}>{t.review}</button>
    </li>)}</ul>
    <Pagination first={() => paginate(false)} next={() => paginate(true)}
      disabled={list.loading || list.items.length < REPORT_PAGE_SIZE || pending} />
    {selected && <section aria-labelledby="report-details" className="space-y-4 border-t pt-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 id="report-details" className="text-xl font-semibold">{t.details}</h3>
        <button className={secondary} disabled={pending} onClick={close}>{t.closeReview}</button>
      </div>
      <Feedback loading={detail.loading} error={detail.error} message={message} />
      {!detail.loading && detail.error !== null && <button className={secondary} onClick={() => void loadDetail(selected)}>{t.reloadReport}</button>}
      {data && <div className="space-y-4">
        <p>{statusText[data.status]} · {t.reportedOn}: <time dateTime={data.report.created_at}>{when(data.report.created_at)}</time>
          {data.resolved_at && <> · {t.resolvedOn}: <time dateTime={data.resolved_at}>{when(data.resolved_at)}</time></>}</p>
        <div><h4 className="font-semibold">{t.reason}</h4><p className="whitespace-pre-wrap break-words">{data.reason}</p></div>
        {data.post ? <div className="space-y-2"><h4 className="font-semibold">{t.postContext}</h4>
          {data.post.thread_title && <p className="break-words"><span className="font-medium">{t.thread}:</span> {data.post.thread_title}</p>}
          <p className="whitespace-pre-wrap break-words">{data.post.body}</p>
          <p>{t.visibility}: {visibilityText[data.post.visibility]}</p></div>
          : data.report.post_id ? <p>{t.unavailableNote}</p>
          : !data.subject_id && <p>{t.targetlessNote}</p>}
        <div><h4 className="font-semibold">{t.authorHistory}</h4>
          {data.author_history.length === 0 ? <p>{t.noHistory}</p> :
            <ul>{data.author_history.map((entry) => <li key={entry.report_id + entry.action + entry.occurred_at}>
              {outcomeText(entry.action)} · <time dateTime={entry.occurred_at}>{when(entry.occurred_at)}</time></li>)}</ul>}</div>
        {data.status !== "open" ? <p>{t.closedNote}</p> : <div className="flex flex-wrap gap-3">
          {actions.map((action) => <button key={action} className={action === "dismiss" ? secondary : primary}
            disabled={pending || detail.loading} onClick={() => setChoice(action)}>{actionText[action]}</button>)}</div>}
      </div>}
    </section>}
    {choice && selected && <Confirmation name={selected} action={actionText[choice]} title={t.confirmModerationTitle}
      text={t.confirmModerationText} confirm={() => void confirm()} cancel={() => setChoice(null)} pending={pending} />}
  </section>;
}
