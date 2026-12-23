"use client";

import { useEffect, useRef, useState } from "react";
import { useAuth, type User } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { useLanguage } from "@/i18n/language-provider";
import { boostTexts } from "@/i18n/resources/question-boosts";
import { ApiRequestError } from "@/lib/api";

type Identity = User & { sessionGeneration: number };
type BoostStatus = {
  question_id: string; closed: boolean; held_credits: number; balance: number; minimum_boost: number;
};
type Action = { type: "boost"; amount: number; request_id: string } | { type: "close" };

function validStatus(value: BoostStatus, id: string) {
  return value?.question_id === id && typeof value.closed === "boolean"
    && [value.held_credits, value.balance, value.minimum_boost].every(n => Number.isSafeInteger(n) && n >= 0);
}

export function QuestionBoostControls({ questionId, identity, onClosed }: {
  questionId: string; identity: Identity; onClosed: () => void;
}) {
  const { request, isCurrentIdentity } = useAuth();
  const { language } = useLanguage();
  const t = boostTexts[language];
  const { id, sessionGeneration, role } = identity;
  const path = `/credits/questions/${encodeURIComponent(questionId)}`;
  const [status, setStatus] = useState<BoostStatus | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [revision, setRevision] = useState(0);
  const [amount, setAmount] = useState("");
  const [confirm, setConfirm] = useState<Action | null>(null);
  const [pending, setPending] = useState<Action | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const live = useRef(false);
  const inFlight = useRef(false);

  useEffect(() => {
    live.current = true;
    const controller = new AbortController();
    const current = () => !controller.signal.aborted && isCurrentIdentity(id, sessionGeneration, role);
    void request<BoostStatus>(path, { signal: controller.signal }).then(value => {
      if (!current()) return;
      if (!validStatus(value, questionId)) { setLoadFailed(true); return; }
      setStatus(value);
    }, () => { if (current()) setLoadFailed(true); });
    return () => { live.current = false; controller.abort(); };
  }, [id, sessionGeneration, role, path, questionId, request, isCurrentIdentity, revision]);

  const current = () => live.current && isCurrentIdentity(id, sessionGeneration, role);
  const numeric = Number(amount);
  const validAmount = !!status && Number.isSafeInteger(numeric) && numeric >= status.minimum_boost
    && numeric > 0 && numeric <= Math.min(status.balance, 2147483647);

  function askBoost() {
    if (!validAmount || busy || pending) return;
    setConfirm({ type: "boost", amount: numeric, request_id: crypto.randomUUID() });
  }

  async function submit(action: Action) {
    if (inFlight.current || !current()) return;
    inFlight.current = true;
    setConfirm(null);
    setPending(action);
    setBusy(true);
    setMessage(null);
    try {
      const result = await request<BoostStatus>(`${path}/${action.type}`, {
        method: "POST", ...(action.type === "boost" ? {
          body: { amount: action.amount, request_id: action.request_id },
        } : {}),
      });
      if (!current()) return;
      if (!validStatus(result, questionId)) throw new Error("Invalid boost response");
      setStatus(result);
      setPending(null);
      setAmount("");
      setMessage({ ok: true, text: action.type === "close" ? t.closeSuccess : t.success });
      if (result.closed) onClosed();
    } catch (error) {
      if (!current()) return;
      const known = error instanceof ApiRequestError && error.status >= 400
        && error.status < 500 && error.status !== 408;
      if (known) setPending(null);
      setMessage({ ok: false, text: error instanceof ApiRequestError && error.code === "insufficient_credits"
        ? t.insufficient : known ? t.rejected : t.failed });
    } finally {
      inFlight.current = false;
      if (current()) setBusy(false);
    }
  }

  if (loadFailed) return <Card as="section"><p role="status">{t.unavailable}</p>
    <Button variant="secondary" onClick={() => {
      setLoadFailed(false); setStatus(null); setRevision(x => x + 1);
    }}>{t.retry}</Button></Card>;
  if (!status) return <Card as="section"><p role="status">{t.loading}</p></Card>;

  return <Card as="section" className="space-y-3">
    <h2 className="text-lg font-semibold">{t.title}</h2>
    <dl className="grid grid-cols-2 gap-3 text-sm">
      <div><dt>{t.balance}</dt><dd className="font-semibold">{status.balance}</dd></div>
      <div><dt>{t.held}</dt><dd className="font-semibold">{status.held_credits}</dd></div>
    </dl>
    {status.closed ? <p role="status">{t.closed}</p> : <>
      <p className="text-sm">{t.minimum}: {status.minimum_boost}</p>
      <label className="block text-sm" htmlFor="boost-amount">{t.amount}</label>
      <input id="boost-amount" type="number" min={status.minimum_boost}
        max={Math.min(status.balance, 2147483647)} step={1} value={amount}
        disabled={busy || pending !== null}
        onChange={e => setAmount(e.target.value)}
        className="min-h-11 w-full rounded-lg border border-[var(--input-border)] bg-[var(--surface)] px-3 py-2"/>
      {amount && !validAmount && <p className="text-sm text-[var(--muted)]">{t.invalid}</p>}
      <div className="flex flex-wrap gap-2">
        <Button disabled={!validAmount || busy || !!pending} onClick={askBoost}>{t.boost}</Button>
        <Button variant="secondary" disabled={busy || !!pending} onClick={() => setConfirm({ type: "close" })}>{t.close}</Button>
        {pending && <Button busy={busy} onClick={() => void submit(pending)}>{t.retry}</Button>}
      </div>
    </>}
    {message && <p role={message.ok ? "status" : "alert"}>{message.text}</p>}
    <ConfirmDialog open={confirm !== null}
      title={confirm?.type === "boost" ? t.boost : t.close}
      message={confirm?.type === "boost" ? t.confirmBoost(confirm.amount) : t.confirmClose}
      onConfirm={() => { if (confirm) void submit(confirm); }} onCancel={() => setConfirm(null)} />
  </Card>;
}
