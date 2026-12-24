"use client";

import { useRef, useState } from "react";
import { PAGE_SIZE } from "@/lib/admin";
import { useAuth } from "./auth-provider";
import { useAdminLanguage } from "./admin-shell";
import { Confirmation, Feedback, Pagination, errorKey, secondary, useAdminList, useAdminOperationFence, type FeedbackKey } from "./admin-common";

type Request = { request_id: string; user_id: string; name: string; email: string; failed_at: string };
const path = "/admin/verification-requests?limit=" + PAGE_SIZE;

export function AdminVerification() {
  const { patch } = useAuth();
  const { t, language } = useAdminLanguage();
  const isCurrent = useAdminOperationFence();
  const [after, setAfter] = useState<string>();
  const data = useAdminList<Request>(path + (after ? "&after=" + encodeURIComponent(after) : ""));
  const [choice, setChoice] = useState<{ request: Request; approved: boolean } | null>(null);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState<FeedbackKey | null>(null);
  const busy = useRef(false);

  async function confirm() {
    if (!choice || busy.current || !isCurrent()) return;
    busy.current = true;
    setPending(true);
    setMessage(null);
    try {
      await patch("/admin/verification-requests/" + encodeURIComponent(choice.request.request_id), {
        approved: choice.approved,
        confirmed: true,
        identity_checked: choice.approved,
      });
      if (isCurrent()) setMessage("saved");
    } catch (error) {
      if (isCurrent()) setMessage(errorKey(error, true));
    } finally {
      busy.current = false;
      if (isCurrent()) {
        setPending(false);
        setChoice(null);
        setAfter(undefined);
        data.reload();
      }
    }
  }

  return <section className="space-y-5">
    <h2 className="text-xl font-semibold">{t.manualVerification}</h2>
    <p className="text-[var(--muted)]">{t.verificationNote}</p>
    <Feedback loading={data.loading} error={data.error} message={message}/>
    <button className={secondary} disabled={pending || data.loading} onClick={() => data.reload()}>{t.verificationReload}</button>
    {!data.loading && !data.error && data.items.length === 0 && <p>{t.empty}</p>}
    <ul className="divide-y">
      {data.items.map(request => <li key={request.request_id} className="space-y-3 py-4">
        <h3 className="font-semibold">{request.name}</h3>
        <p className="break-all">{request.email}</p>
        <p className="text-sm text-[var(--muted)]">{t.verificationFailedAt}: <time dateTime={request.failed_at}>{new Date(request.failed_at).toLocaleString(language)}</time></p>
        <div className="flex flex-wrap gap-3">
          <button className={secondary} disabled={pending} onClick={() => setChoice({ request, approved: true })}>{t.verificationApprove}</button>
          <button className={secondary} disabled={pending} onClick={() => setChoice({ request, approved: false })}>{t.verificationDeny}</button>
        </div>
      </li>)}
    </ul>
    <Pagination first={() => setAfter(undefined)} next={() => setAfter(data.items.at(-1)?.request_id)} disabled={pending || data.loading || data.items.length < PAGE_SIZE}/>
    {choice && <Confirmation
      name={choice.request.email}
      action={choice.approved ? t.verificationApprove : t.verificationDeny}
      text={choice.approved ? t.verificationApproveText : t.verificationDenyText}
      confirm={() => void confirm()}
      cancel={() => setChoice(null)}
      pending={pending}
    />}
  </section>;
}
