"use client";

import { useRef,useState } from "react";
import { PAGE_SIZE, queryPath, type ManagedUser } from "@/lib/admin";
import { useAuth } from "./auth-provider";
import { useAdminLanguage } from "./admin-shell";
import { Confirmation, Feedback, Pagination, errorKey, type FeedbackKey, inputStyle, primary, secondary, useAdminList, useAdminOperationFence } from "./admin-common";

export function AdminUsers() {
  const {user,patch}=useAuth();
  const {t}=useAdminLanguage();
  const form=useRef<HTMLFormElement>(null);
  const busy=useRef(false);
  const isCurrent=useAdminOperationFence();
  const [path,setPath]=useState("/admin/users?limit="+PAGE_SIZE);
  const data=useAdminList<ManagedUser>(path);
  const [choice,setChoice]=useState<{user:ManagedUser;role?:string;suspended?:boolean}|null>(null);
  const [pending,setPending]=useState(false);
  const [message,setMessage]=useState<FeedbackKey | null>(null);
  function load(after?:string) {
    if (after) {
      const params = new URLSearchParams(path.split("?")[1]);
      params.set("after", after);
      setPath(path.split("?")[0] + "?" + params.toString());
    } else if (form.current) {
      setPath(queryPath("/admin/users", form.current));
    }
    data.reload();setMessage(null);
  }
  async function confirm() {
    if(!choice || busy.current || !isCurrent())return;
    busy.current=true;setPending(true);setMessage(null);
    try{
      const operation=choice.role?"role":"suspension";
      const body=choice.role?{role:choice.role,confirmed:true}:{suspended:choice.suspended,confirmed:true};
      await patch("/admin/users/"+choice.user.id+"/"+operation,body);
      if(isCurrent())setMessage("saved");
    }catch(error){if(isCurrent())setMessage(errorKey(error,true));}
    finally{busy.current=false;if(isCurrent()){setChoice(null);setPending(false);data.reload();}}
  }
  return <section className="space-y-6">
    <h2 className="text-2xl font-semibold">{t.users}</h2><p>{t.noPromotion}</p>
    <form ref={form} onSubmit={e=>{e.preventDefault();load();}} className="grid items-end gap-4 sm:grid-cols-2 lg:grid-cols-5">
      <label>{t.nameEmail}<input className={inputStyle} name="search" maxLength={254}/></label>
      <label>{t.role}<select className={inputStyle} name="role"><option value="">{t.all}</option>{(["student","owner","admin"] as const).map(role=><option key={role} value={role}>{t[role]}</option>)}</select></label>
      <label>{t.verified}<select className={inputStyle} name="verified"><option value="">{t.all}</option><option value="true">{t.yes}</option><option value="false">{t.no}</option></select></label>
      <label>{t.suspension}<select className={inputStyle} name="suspended"><option value="">{t.all}</option><option value="true">{t.suspended}</option><option value="false">{t.active}</option></select></label>
      <button className={primary} disabled={pending}>{t.apply}</button>
    </form>
    <Feedback loading={data.loading} error={data.error} message={message}/>
    {!data.loading&&!data.error&&data.items.length===0&&<p>{t.empty}</p>}
    <ul className="divide-y">{data.items.map(item=><li key={item.id} className="space-y-3 py-5">
      <h3 className="font-semibold">{item.name}</h3><p className="break-all">{item.email}</p>
      <p>{t[item.role]} · {t.verified}: {item.verified?t.yes:t.no} · {item.suspended?t.suspended:t.active}</p>
      <div className="flex flex-wrap gap-3">
        {(["student","owner"] as const).filter(role=>role!==item.role).map(role=><button key={role} className={secondary} disabled={pending||user?.id===item.id} onClick={()=>setChoice({user:item,role})}>{t.changeRole}: {t[role]}</button>)}
        <button className={secondary} disabled={pending||(!item.suspended&&user?.id===item.id)} onClick={()=>setChoice({user:item,suspended:!item.suspended})}>{item.suspended?t.reactivate:t.suspend}</button>
      </div>
    </li>)}</ul>
    <Pagination first={()=>load()} next={()=>load(data.items.at(-1)?.id)} disabled={data.loading||data.items.length<PAGE_SIZE||pending}/>
    {choice&&<Confirmation name={choice.user.name} action={choice.role?t.changeRole+": "+t[choice.role as "student"|"owner"]:choice.suspended?t.suspend:t.reactivate} confirm={()=>void confirm()} cancel={()=>setChoice(null)} pending={pending}/>}
  </section>;
}
