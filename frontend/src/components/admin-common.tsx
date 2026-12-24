"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ApiRequestError } from "@/lib/api";
import type { Items } from "@/lib/admin";
import { useAuth } from "./auth-provider";
import { useAdminLanguage } from "./admin-shell";

export const inputStyle = "mt-1 block w-full rounded-md border border-[var(--input-border)] bg-[var(--surface)] p-2 hover:border-[var(--foreground)]";
export const primary = "min-h-11 rounded-full bg-[var(--primary)] px-5 py-2 font-semibold text-[var(--primary-foreground)] hover:bg-[var(--primary-hover)] disabled:opacity-50";
export const secondary = "min-h-11 rounded-full border border-[var(--input-border)] bg-[var(--surface)] px-5 py-2 font-semibold hover:bg-[var(--surface-hover)] disabled:opacity-50";

export type FeedbackKey = "saved" | "invalidDates" | "invalidNumber" | "forbidden" | "conflict" | "uncertain" | "loadError" | "reportClosed" | "targetUnavailable" | "reportMissing";

export function errorKey(error: unknown, write = false): FeedbackKey {
  if (error instanceof ApiRequestError) {
    if ([401,403,409].includes(error.status) && error.code === "browser_session_changed") return "forbidden";
    if ([401,403].includes(error.status)) return "forbidden";
    if (error.status === 409) return "conflict";
  }
  return write ? "uncertain" : "loadError";
}

export function useAdminList<T>(path: string) {
  const {get} = useAuth();
  const [state,setState] = useState<{items:T[]; loading:boolean; error:unknown}>({items:[],loading:true,error:null});
  const [revision,reload] = useState(0);
  useEffect(()=>{
    let live = true;
    async function load() {
      setState({items:[],loading:true,error:null});
      try {
        const result = await get<Items<T>>(path);
        if (live) setState({items:result.items,loading:false,error:null});
      } catch(error) {if(live) setState({items:[],loading:false,error});}
    }
    void load();
    return ()=>{live=false;};
  },[path,revision,get]);
  return {...state,reload:()=>reload(value=>value+1)};
}

export function Feedback({loading,error,message}:{loading?:boolean;error?:unknown;message?:FeedbackKey | null}) {
  const {t}=useAdminLanguage();
  return <>{loading && <p role="status">{t.loading}</p>}{error && <p role="alert">{t[errorKey(error)]}</p>}{message && <p role={message === "saved" ? "status" : "alert"} tabIndex={-1} data-admin-feedback>{t[message]}</p>}</>;
}

export function Pagination({next,first,disabled}:{next:()=>void;first:()=>void;disabled:boolean}) {
  const {t}=useAdminLanguage();
  return <nav aria-label={t.next} className="flex gap-3">
    <button className={secondary} onClick={first}>{t.first}</button>
    <button className={secondary} onClick={next} disabled={disabled}>{t.next}</button>
  </nav>;
}

export function Confirmation({name,action,confirm,cancel,pending,title,text}:{name:string;action:string;confirm:()=>void;cancel:()=>void;pending:boolean;title?:string;text?:string}) {
  const {t}=useAdminLanguage();
  const dialog=useRef<HTMLDialogElement>(null);
  // The dialog leaves the page with the focus inside it. The focus goes back to the button
  // that opened it; when that button is gone or disabled (the list is read again after a
  // change), it goes to the message of the result.
  useEffect(()=>{
    const opener=document.activeElement;
    dialog.current?.showModal();
    return ()=>{window.setTimeout(()=>{
      if(document.activeElement&&document.activeElement!==document.body)return;
      const back=opener instanceof HTMLButtonElement&&opener.isConnected&&!opener.disabled;
      (back?opener:document.querySelector<HTMLElement>("[data-admin-feedback]"))?.focus();
    },0);};
  },[]);
  return <dialog ref={dialog} onCancel={e=>{e.preventDefault();if(!pending)cancel();}} aria-labelledby="admin-confirm-title" className="dialog-panel">
    <h3 id="admin-confirm-title" className="dialog-head">{title??t.confirmTitle}</h3>
    <div className="dialog-body space-y-2"><p className="font-semibold">{name} — {action}</p><p className="text-[var(--muted)]">{text??t.confirmText}</p></div>
    <div className="dialog-actions"><button className={secondary} disabled={pending} onClick={cancel}>{t.cancel}</button>
      <button autoFocus className={primary} disabled={pending} onClick={confirm}>{t.confirm}</button></div>
  </dialog>;
}

/** Capture the originating identity and reject continuations after retirement. */
export function useAdminOperationFence() {
  const { user, isCurrentIdentity } = useAuth();
  const live = useRef(false);
  useLayoutEffect(() => {
    live.current = true;
    return () => { live.current = false; };
  }, []);
  return () => live.current && !!user && user.role === "admin" && !user.suspended && isCurrentIdentity(user.id, user.sessionGeneration, user.role);
}
