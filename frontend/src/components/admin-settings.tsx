"use client";

import { useRef,useState } from "react";
import { CREDIT_MAX, features, numericKeys, validSetting, type Setting } from "@/lib/admin";
import { useAuth } from "./auth-provider";
import { useAdminLanguage } from "./admin-shell";
import { Feedback, errorKey, type FeedbackKey, inputStyle, primary, useAdminList, useAdminOperationFence } from "./admin-common";

export function AdminSettings() {
  const {t}=useAdminLanguage();
  const data=useAdminList<Setting>("/admin/settings");
  const supported=new Set<string>([...numericKeys,...features.map(feature=>"ai_feature."+feature)]);
  return <section className="space-y-6"><h2 className="text-2xl font-semibold">{t.settings}</h2>
    <p>{t.settingsNote}</p><Feedback loading={data.loading} error={data.error}/>
    {!data.loading&&!data.error&&data.items.length===0&&<p>{t.empty}</p>}
    <div className="divide-y">{data.items.filter(item=>supported.has(item.key)).map(item=><SettingEditor key={item.key+":"+item.value} item={item} reload={data.reload}/>)}</div>
  </section>;
}
function SettingEditor({item,reload}:{item:Setting;reload:()=>void}) {
  const {t}=useAdminLanguage();
  const {patch}=useAuth();
  const [value,setValue]=useState(String(item.value));
  const [pending,setPending]=useState(false);
  const [message,setMessage]=useState<FeedbackKey | null>(null);
  const busy=useRef(false);
  const isCurrent=useAdminOperationFence();
  const feature=item.key.startsWith("ai_feature.")?item.key.slice(11):null;
  const label=t[(feature??item.key) as keyof typeof t];
  const minimum=item.key==="minimum_question_boost"?1:0;
  async function save(event:React.FormEvent) {
    event.preventDefault();
    if(busy.current || !isCurrent())return;
    if(!feature&&!validSetting(item.key,value)){setMessage("invalidNumber");return;}
    busy.current=true;setPending(true);setMessage(null);
    try{
      await patch("/admin/settings/"+encodeURIComponent(item.key),{value:feature?value==="true":Number(value)});
      if(isCurrent())setMessage("saved");
    }catch(error){if(isCurrent())setMessage(errorKey(error,true));}
    finally{busy.current=false;if(isCurrent())setPending(false);}
  }
  return <form onSubmit={save} className="space-y-3 py-5">
    <label className="block max-w-lg">{label}
      {feature?<select aria-label={label} disabled={pending} className={inputStyle} value={value} onChange={e=>setValue(e.target.value)}>
        <option value="true">{t.enabled}</option><option value="false">{t.disabled}</option>
      </select>:<input aria-label={label} disabled={pending} className={inputStyle} inputMode="numeric" value={value} onChange={e=>setValue(e.target.value)} aria-describedby={"range-"+item.key}/>}
    </label>
    {!feature&&<p id={"range-"+item.key} className="text-sm">{minimum}-{CREDIT_MAX.toLocaleString("en-US")}</p>}
    <div className="flex flex-wrap gap-3"><button className={primary} disabled={pending}>{pending?t.loading:t.save}</button>
      <button type="button" className="underline" disabled={pending} onClick={reload}>{t.current}</button></div>
    <Feedback message={message}/>
  </form>;
}
