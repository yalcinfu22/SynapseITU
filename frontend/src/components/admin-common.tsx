"use client";

import { useEffect, useRef, useState } from "react";
import { ApiRequestError } from "@/lib/api";
import type { Items } from "@/lib/admin";
import { useAuth } from "./auth-provider";
import { useAdminLanguage } from "./admin-shell";
import type { en } from "./admin-texts";

export const inputStyle = "mt-1 block w-full rounded border bg-transparent p-2";
export const primary = "rounded bg-[var(--foreground)] px-4 py-2 text-[var(--background)] disabled:opacity-50";
export const secondary = "rounded border px-4 py-2 disabled:opacity-50";

export function errorText(error: unknown, t: typeof en, write = false) {
  if (error instanceof ApiRequestError) {
    if ([401,403,409].includes(error.status) && error.code === "browser_session_changed") return t.forbidden;
    if ([401,403].includes(error.status)) return t.forbidden;
    if (error.status === 409) return t.conflict;
  }
  return write ? t.uncertain : t.loadError;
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

export function Feedback({loading,error,message}:{loading?:boolean;error?:unknown;message?:string}) {
  const {t}=useAdminLanguage();
  return <>{loading && <p role="status">{t.loading}</p>}{error && <p role="alert">{errorText(error,t)}</p>}{message && <p role="status">{message}</p>}</>;
}

export function Pagination({next,first,disabled}:{next:()=>void;first:()=>void;disabled:boolean}) {
  const {t}=useAdminLanguage();
  return <nav aria-label={t.next} className="flex gap-3">
    <button className={secondary} onClick={first}>{t.first}</button>
    <button className={secondary} onClick={next} disabled={disabled}>{t.next}</button>
  </nav>;
}

export function Confirmation({name,action,confirm,cancel,pending}:{name:string;action:string;confirm:()=>void;cancel:()=>void;pending:boolean}) {
  const {t}=useAdminLanguage();
  const dialog=useRef<HTMLDialogElement>(null);
  useEffect(()=>{dialog.current?.showModal();},[]);
  return <dialog ref={dialog} onCancel={e=>{e.preventDefault();if(!pending)cancel();}} aria-labelledby="admin-confirm-title" className="m-auto w-full max-w-lg space-y-4 rounded border bg-[var(--background)] p-6 text-[var(--foreground)]">
    <h3 id="admin-confirm-title" className="text-xl font-semibold">{t.confirmTitle}</h3>
    <p>{name} — {action}</p><p>{t.confirmText}</p>
    <div className="flex gap-3"><button className={secondary} disabled={pending} onClick={cancel}>{t.cancel}</button>
      <button autoFocus className={primary} disabled={pending} onClick={confirm}>{t.confirm}</button></div>
  </dialog>;
}
