"use client";

import { useRef,useState } from "react";
import { PAGE_SIZE,queryPath,type Audit } from "@/lib/admin";
import { useAuth } from "./auth-provider";
import { useAdminLanguage } from "./admin-shell";
import { Feedback,Pagination,errorKey, type FeedbackKey,inputStyle,primary,secondary,useAdminList } from "./admin-common";
import { formatDateTime } from "@/lib/format-date";

export function AdminAudit() {
  const {t,language}=useAdminLanguage();
  const {get}=useAuth();
  const form=useRef<HTMLFormElement>(null);
  const [path,setPath]=useState("/admin/audit-events?limit="+PAGE_SIZE);
  const data=useAdminList<Audit>(path);
  const [detail,setDetail]=useState<Audit|null>(null);
  const [message,setMessage]=useState<FeedbackKey | null>(null);
  const [pending,setPending]=useState(false);
  const sequence=useRef(0);
  const descriptions:Record<string,string>={"user.role_changed":t.userChanged,"user.suspended":t.userSuspended,"user.reactivated":t.userReactivated,"settings.update":t.settingChanged,"verification.approve":t.verificationApproved,"verification.deny":t.verificationDenied};
  function load(nextPath:string) {
    setPath(nextPath);
    sequence.current++;setDetail(null);setPending(false);setMessage(null);data.reload();
  }
  function applyFilters() {
    if(!form.current)return;
    const fields=new FormData(form.current);
    const since=String(fields.get("since")??""),until=String(fields.get("until")??"");
    if(since&&until&&since>=until){setMessage("invalidDates");return;}
    load(queryPath("/admin/audit-events", form.current));
  }
  function paginate(before?:string) {
    const [endpoint,query]=path.split("?");
    const params=new URLSearchParams(query);
    if(before)params.set("before",before);
    else params.delete("before");
    load(endpoint+"?"+params.toString());
  }
  async function select(id:string) {
    const started=++sequence.current;
    setPending(true);setMessage(null);setDetail(null);
    try{const result=await get<Audit>("/admin/audit-events/"+id);if(sequence.current===started)setDetail(result);}
    catch(error){if(sequence.current===started)setMessage(errorKey(error));}
    finally{if(sequence.current===started)setPending(false);}
  }
  const time=(value:string)=>formatDateTime(value, language);
  return <section className="space-y-6"><h2 className="text-2xl font-semibold">{t.audit}</h2><p>{t.auditNote}</p>
    <form ref={form} onSubmit={e=>{e.preventDefault();applyFilters();}} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      <label>{t.action}<input className={inputStyle} name="action" maxLength={100}/></label>
      <label>{t.administrator}<input className={inputStyle} name="admin_id" pattern="[a-fA-F0-9]{8}(-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}"/></label>
      <label>{t.target}<input className={inputStyle} name="target_ref" maxLength={254}/></label>
      <label>{t.since}<input className={inputStyle} name="since" type="datetime-local"/></label>
      <label>{t.until}<input className={inputStyle} name="until" type="datetime-local"/></label>
      <button className={primary}>{t.apply}</button>
    </form>
    <Feedback loading={data.loading||pending} error={data.error} message={message}/>
    {!data.loading&&!data.error&&data.items.length===0&&<p>{t.empty}</p>}
    <ul className="divide-y">{data.items.map(item=><li key={item.id} className="flex flex-wrap items-center justify-between gap-4 py-4">
      <div><h3 className="font-medium">{descriptions[item.action]??t.otherAction}</h3><time dateTime={item.occurred_at}>{time(item.occurred_at)}</time></div>
      <button className={secondary} onClick={()=>void select(item.id)}>{t.selectDetails}</button>
    </li>)}</ul>
    {detail&&<section aria-label={t.details} className="space-y-2 rounded border p-4">
      <h3 className="font-semibold">{descriptions[detail.action]??t.otherAction}</h3>
      <p>{t.timestamp}: {time(detail.occurred_at)}</p>
      {detail.admin_id && <p className="break-all">{t.administrator}: {detail.admin_id}</p>}
      <p className="break-all">{t.target}: {detail.target_ref}</p>
    </section>}
    <Pagination first={()=>paginate()} next={()=>paginate(data.items.at(-1)?.id)} disabled={data.loading||data.items.length<PAGE_SIZE}/>
  </section>;
}
