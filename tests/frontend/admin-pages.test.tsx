import { act, cleanup,fireEvent,render as renderBase,screen,waitFor,within } from "@testing-library/react";
import { afterEach,beforeEach,expect,it,vi } from "vitest";
import { AdminShell,Dashboard } from "@/components/admin-shell";
import { AdminVerification } from "@/components/admin-verification";
import { AdminUsers } from "@/components/admin-users";
import { AdminSettings } from "@/components/admin-settings";
import { AdminAudit } from "@/components/admin-audit";
import { validSetting,numericKeys } from "@/lib/admin";
import { ApiRequestError } from "@/lib/api";
import { LanguageProvider } from "@/i18n/language-provider";
import { LanguageSwitcher } from "@/components/layout/language-switcher";

function render(ui: Parameters<typeof renderBase>[0]) {
  return renderBase(ui, {
    wrapper: ({ children }) => <LanguageProvider initialLanguage="en"><LanguageSwitcher />{children}</LanguageProvider>,
  });
}

const state=vi.hoisted(()=>({user:{id:"admin",role:"admin",suspended:false} as {id:string;role:string;suspended:boolean}|null,ready:true,get:vi.fn(),patch:vi.fn()}));
vi.mock("@/components/auth-provider",()=>({useAuth: () => ({ ...state, isCurrentIdentity: (id: string) => state.user?.id === id && state.user.role === "admin" && !state.user.suspended })}));
beforeEach(()=>{
  state.user={id:"admin",role:"admin",suspended:false};state.ready=true;
  state.get.mockResolvedValue({items:[]});state.patch.mockResolvedValue({});
  HTMLDialogElement.prototype.showModal=function(){this.setAttribute("open","");};
});
afterEach(()=>{cleanup();state.get.mockReset();state.patch.mockReset();});
const renderAdmin=(child:React.ReactNode)=>render(<AdminShell>{child}</AdminShell>);
const target={id:"00000000-0000-0000-0000-000000000002",name:"Synthetic user",email:"synthetic@example.edu",role:"student",verified:false,suspended:false};

it.each([null,{id:"x",role:"student",suspended:false},{id:"x",role:"owner",suspended:false},{id:"x",role:"admin",suspended:true}])("denies unauthorized identities",user=>{
  state.user=user;renderAdmin(<Dashboard/>);
  expect(screen.queryByText("Manage account access, feature policy and the administrative audit trail.")).toBeNull();
});
it("hides protected children during identity restoration and account switching",async()=>{
  state.ready=false;
  const view=renderAdmin(<AdminUsers/>);
  expect(state.get).not.toHaveBeenCalled();
  state.ready=true;view.rerender(<AdminShell><AdminUsers/></AdminShell>);
  await screen.findByRole("button",{name:"Apply filters"});
  state.user={id:"other",role:"student",suspended:false};
  view.rerender(<AdminShell><AdminUsers/></AdminShell>);
  expect(screen.queryByRole("button",{name:"Apply filters"})).toBeNull();
});
it("switches administration text resources at runtime",()=>{
  renderAdmin(<Dashboard/>);
  fireEvent.click(screen.getByRole("button", { name: /^TR/ }));
  expect(screen.getByRole("heading",{level:1,name:"Yönetim"})).toBeTruthy();
});

it("searches, filters and sends the actual user cursor",async()=>{
  state.get.mockResolvedValue({items:Array.from({length:20},(_,i)=>({...target,id:String(i)}))});
  renderAdmin(<AdminUsers/>);
  await screen.findAllByText("Synthetic user");
  fireEvent.change(screen.getByLabelText("Name or email"),{target:{value:"Synthetic"}});
  fireEvent.change(screen.getByLabelText("Role"),{target:{value:"owner"}});
  fireEvent.change(screen.getByLabelText("Verified"),{target:{value:"true"}});
  fireEvent.change(screen.getByLabelText("Suspension"),{target:{value:"false"}});
  fireEvent.click(screen.getByRole("button",{name:"Apply filters"}));
  await waitFor(()=>expect(state.get).toHaveBeenCalledWith(expect.stringContaining("search=Synthetic")));
  fireEvent.click(screen.getByRole("button",{name:"Next page"}));
  await waitFor(()=>expect(state.get).toHaveBeenCalledWith(expect.stringMatching(/role=owner.*verified=true.*suspended=false.*after=19/)));
});
it.each(["success","rejected"])("requires confirmation and handles %s user updates",async outcome=>{
  state.get.mockResolvedValue({items:[target]});
  if(outcome==="rejected")state.patch.mockRejectedValue(new ApiRequestError(409,"last_active_admin"));
  renderAdmin(<AdminUsers/>);await screen.findByText("Synthetic user");
  fireEvent.click(screen.getByRole("button",{name:"Suspend",exact:true}));
  expect(state.patch).not.toHaveBeenCalled();
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button",{name:"Confirm change"}));
  await waitFor(()=>expect(state.patch).toHaveBeenCalledExactlyOnceWith("/admin/users/"+target.id+"/suspension",{suspended:true,confirmed:true}));
  const result=await screen.findByText(outcome==="success"?"Update saved.":/administrator protection/);
  // The dialog is gone and the list is read again: the focus is on the message of the result.
  await waitFor(()=>expect(document.activeElement).toBe(result));
});
it("disables self changes and offers no admin promotion action",async()=>{
  state.get.mockResolvedValue({items:[{...target,id:"admin",role:"admin"}]});
  renderAdmin(<AdminUsers/>);await screen.findByText("Synthetic user");
  expect(screen.getByRole("button",{name:"Suspend",exact:true})).toHaveProperty("disabled",true);
  expect(screen.getByRole("button",{name:"Change role: Student"})).toHaveProperty("disabled",true);
  expect(screen.queryByRole("button",{name:"Change role: Administrator"})).toBeNull();
});
it("validates numeric boundaries and saves switches as booleans",async()=>{
  state.get.mockResolvedValue({items:[{key:"monthly_limit",value:10},{key:"ai_feature.chatbot",value:false}]});
  renderAdmin(<AdminSettings/>);
  const number=await screen.findByLabelText("Monthly AI allowance");
  fireEvent.change(number,{target:{value:"2147483648"}});
  fireEvent.submit(number.closest("form")!);
  await screen.findByText("Enter a whole number within the displayed range.");
  expect(state.patch).not.toHaveBeenCalled();
  fireEvent.change(number,{target:{value:"2147483647"}});
  fireEvent.submit(number.closest("form")!);
  await waitFor(()=>expect(state.patch).toHaveBeenCalledWith("/admin/settings/monthly_limit",{value:2147483647}));
  const chatbot=screen.getByLabelText("Chatbot");
  fireEvent.change(chatbot,{target:{value:"true"}});fireEvent.submit(chatbot.closest("form")!);
  await waitFor(()=>expect(state.patch).toHaveBeenCalledWith("/admin/settings/ai_feature.chatbot",{value:true}));
});

it("shows and saves the Knowledge Search switch in both languages", async () => {
  state.get.mockResolvedValue({ items: [{ key: "ai_feature.knowledge_search", value: false }] });
  renderAdmin(<AdminSettings />);
  await screen.findByLabelText("Knowledge search");
  fireEvent.click(screen.getByRole("button", { name: /^TR/ }));
  const setting = screen.getByLabelText("Bilgi arama");
  fireEvent.change(setting, { target: { value: "true" } });
  fireEvent.submit(setting.closest("form")!);
  await waitFor(() =>
    expect(state.patch).toHaveBeenCalledExactlyOnceWith("/admin/settings/ai_feature.knowledge_search", { value: true }),
  );
});
it.each(numericKeys)("enforces semantics for %s",key=>{
  expect(validSetting(key,"2147483647")).toBe(true);expect(validSetting(key,"2147483648")).toBe(false);
  expect(validSetting(key,"-1")).toBe(false);expect(validSetting(key,"1.2")).toBe(false);
  expect(validSetting(key,"true")).toBe(false);
  expect(validSetting(key,"0")).toBe(key!=="minimum_question_boost");
});
it("paginates applied audit filters independently of invalid draft dates",async()=>{
  const item={action:"settings.update",target_ref:"reference",occurred_at:"2026-12-08T10:00:00Z"};
  state.get.mockResolvedValue({items:Array.from({length:20},(_,i)=>({...item,id:"audit-"+i}))});
  renderAdmin(<AdminAudit/>);
  await screen.findAllByText("Setting changed");
  const action=screen.getByLabelText("Action");
  const since=screen.getByLabelText("From");
  const until=screen.getByLabelText("Until");
  const apply=screen.getByRole("button",{name:"Apply filters"});
  fireEvent.change(action,{target:{value:"settings.update"}});
  fireEvent.change(since,{target:{value:"2026-12-08T09:00"}});
  fireEvent.change(until,{target:{value:"2026-12-08T11:00"}});
  fireEvent.click(apply);
  await waitFor(()=>expect(state.get).toHaveBeenCalledTimes(2));
  await screen.findAllByText("Setting changed");
  const applied=new URL(state.get.mock.calls[1][0],"https://example.test");
  expect(applied.searchParams.get("action")).toBe("settings.update");
  expect(applied.searchParams.has("since")).toBe(true);
  expect(applied.searchParams.has("until")).toBe(true);

  fireEvent.change(action,{target:{value:"user.suspended"}});
  fireEvent.change(since,{target:{value:"2026-12-08T12:00"}});
  fireEvent.click(screen.getByRole("button",{name:"Next page"}));
  await waitFor(()=>expect(state.get).toHaveBeenCalledTimes(3));
  const next=new URL(state.get.mock.calls[2][0],"https://example.test");
  expect(next.searchParams.get("before")).toBe("audit-19");
  next.searchParams.delete("before");
  expect(next.href).toBe(applied.href);

  // Even valid unsaved edits must not become the applied filters.
  fireEvent.change(until,{target:{value:"2026-12-08T13:00"}});
  fireEvent.click(screen.getByRole("button",{name:"First page"}));
  await waitFor(()=>expect(state.get).toHaveBeenCalledTimes(4));
  expect(new URL(state.get.mock.calls[3][0],"https://example.test").href).toBe(applied.href);
  expect(screen.queryByRole("alert")).toBeNull();

  fireEvent.change(until,{target:{value:"2026-12-08T11:00"}});
  fireEvent.click(apply);
  expect(screen.getByRole("alert").textContent).toBe("The start must precede the end.");
  expect(state.get).toHaveBeenCalledTimes(4);
});

it("filters and paginates audit rows and hides unapproved details",async()=>{
  const item={id:"last",action:"user.suspended",target_type:"user",target_ref:"reference",occurred_at:"2026-12-08T10:00:00Z",details:{secret:"never render"},admin_id:"admin"};
  state.get.mockImplementation(async path=>path.includes("?")?{items:Array.from({length:20},(_,i)=>({...item,id:"row"+i}))}:item);
  renderAdmin(<AdminAudit/>);
  await screen.findAllByText("User suspended");
  fireEvent.change(screen.getByLabelText("Action"),{target:{value:"user.suspended"}});
  fireEvent.click(screen.getByRole("button",{name:"Apply filters"}));
  await waitFor(()=>expect(state.get).toHaveBeenCalledWith(expect.stringContaining("action=user.suspended")));
  fireEvent.click(screen.getByRole("button",{name:"Next page"}));
  await waitFor(()=>expect(state.get).toHaveBeenCalledWith(expect.stringContaining("before=row19")));
  fireEvent.click(screen.getAllByRole("button",{name:"View details"})[0]);
  await screen.findByText("Target reference: reference");
  expect(screen.getByText("Administrator ID: admin")).toBeTruthy();
  expect(screen.queryByText("never render")).toBeNull();
});

it("cancels account changes without a mutation and supports confirmed reactivation",async()=>{
  state.get.mockResolvedValue({items:[{...target,suspended:true}]});
  renderAdmin(<AdminUsers/>);await screen.findByText("Synthetic user");
  fireEvent.click(screen.getByRole("button",{name:"Reactivate",exact:true}));
  fireEvent.click(screen.getByRole("button",{name:"Cancel"}));
  expect(state.patch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button",{name:"Reactivate",exact:true}));
  fireEvent.click(screen.getByRole("button",{name:"Confirm change"}));
  await waitFor(()=>expect(state.patch).toHaveBeenCalledWith("/admin/users/"+target.id+"/suspension",{suspended:false,confirmed:true}));
});

it("drops stale audit details when filters change during a read",async()=>{
  const item={id:"one",action:"settings.update",target_ref:"old",occurred_at:"2026-12-08T10:00:00Z"};
  let finish!:(value:unknown)=>void;
  state.get.mockImplementation(path=>path.includes("?")?Promise.resolve({items:[item]}):new Promise(resolve=>{finish=resolve;}));
  renderAdmin(<AdminAudit/>);await screen.findByText("Setting changed");
  fireEvent.click(screen.getByRole("button",{name:"View details"}));
  await waitFor(()=>expect(finish).toBeTypeOf("function"));
  fireEvent.click(screen.getByRole("button",{name:"Apply filters"}));
  await waitFor(()=>expect(state.get).toHaveBeenCalledTimes(3));
  await screen.findByText("Setting changed");
  await act(async()=>finish(item));
  expect(screen.queryByText("Loading\u2026")).toBeNull();
  expect(screen.queryByText("Target reference: old")).toBeNull();
});

it("disables numeric inputs and switches until their saves settle", async()=>{
  state.get.mockResolvedValue({items:[{key:"monthly_limit",value:10},{key:"ai_feature.chatbot",value:false}]});
  renderAdmin(<AdminSettings/>);
  for (const label of ["Monthly AI allowance","Chatbot"]) {
    let finish!:()=>void;
    state.patch.mockImplementationOnce(()=>new Promise<void>(resolve=>{finish=resolve;}));
    const input=await screen.findByLabelText(label);
    fireEvent.submit(input.closest("form")!);
    expect(input).toHaveProperty("disabled",true);
    await act(async()=>finish());
    expect(input).toHaveProperty("disabled",false);
  }
});

it("provides exactly one focusable main landmark", () => {
  renderAdmin(<Dashboard />);
  expect(screen.getAllByRole("main")).toHaveLength(1);
  const main = screen.getByRole("main");
  expect(main.id).toBe("main-content");
  main.focus();
  expect(document.activeElement).toBe(main);
});

it.each([true, false])("confirms an audited manual verification decision (%s)", async approved => {
  const request = {request_id:"a".repeat(64),user_id:target.id,name:target.name,email:target.email,failed_at:"2026-12-19T10:00:00Z"};
  state.get.mockResolvedValue({items:[request]});
  renderAdmin(<AdminVerification/>);
  await screen.findByText(target.email);
  fireEvent.click(screen.getByRole("button",{name:approved?"Approve verification":"Deny verification"}));
  expect(state.patch).not.toHaveBeenCalled();
  const dialog = screen.getByRole("dialog");
  if(approved) expect(within(dialog).getByText(/independently checked/)).toBeTruthy();
  fireEvent.click(within(dialog).getByRole("button",{name:"Confirm change"}));
  await waitFor(()=>expect(state.patch).toHaveBeenCalledExactlyOnceWith("/admin/verification-requests/"+request.request_id,{approved,confirmed:true,identity_checked:approved}));
  await screen.findByText("Update saved.");
});

it("refreshes the manual verification queue when another decision wins", async () => {
  const request = {request_id:"a".repeat(64),user_id:target.id,name:target.name,email:target.email,failed_at:"2026-12-19T10:00:00Z"};
  state.get.mockResolvedValueOnce({items:[request]}).mockResolvedValue({items:[]});
  state.patch.mockRejectedValueOnce(new ApiRequestError(409,"verification_request_closed"));
  renderAdmin(<AdminVerification/>);
  await screen.findByText(target.email);
  fireEvent.click(screen.getByRole("button",{name:"Approve verification"}));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button",{name:"Confirm change"}));
  await screen.findByText("No results found.");
  expect(screen.getByRole("alert").textContent).toMatch(/Reload and review/);
  expect(screen.queryByText(target.email)).toBeNull();
  expect(state.patch).toHaveBeenCalledTimes(1);
});
