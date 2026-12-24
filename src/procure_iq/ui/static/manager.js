"use strict";
const $=id=>document.getElementById(id);
const state={summary:null,page:"home",horizon:"monthly",inventoryOffset:0,auditOffset:0,eventPage:0,pending:new Map(),plan:null,context:null,events:[],lot:null,action:"price",generation:0};
const pages=["home","inventory","buying","audit","performance"];
const names={weekly:"Next week",monthly:"Next month",quarterly:"Next 3 months",yearly:"Next year"};
const money=p=>p==null?"—":new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",minimumFractionDigits:2,maximumFractionDigits:2}).format(p/100);
const num=x=>x==null?"—":new Intl.NumberFormat("en-IN").format(x);
const niceDate=d=>new Intl.DateTimeFormat("en-IN",{day:"2-digit",month:"short",year:"numeric",timeZone:"Asia/Kolkata"}).format(new Date(d+"T00:00:00+05:30"));
const signed=n=>n<0?"negative":n>0?"positive":"";
const text=(id,value)=>{$(id).textContent=value};
const actions={initialize:"Opening budget",purchase:"Purchase",price_adjustment:"Price change",settle_sale:"Recorded sale",expire:"Expired"};
const statusNames={published_schedule:"Published schedule",official_holiday_calendar:"Holiday calendar",fixed_date_rule:"Calendar date",moon_dependent_calendar:"Verify date",recurring_window:"Estimated window",tentative_schedule:"Tentative"};
function el(tag,content,cls){const n=document.createElement(tag);if(content!==undefined)n.textContent=content;if(cls)n.className=cls;return n}
function notice(message,error=false){const n=$("notice");n.className=error?"notice error":"notice";n.hidden=false;n.textContent=message;window.scrollTo({top:0,behavior:"smooth"})}
function errorText(detail){if(typeof detail==="string")return detail;if(Array.isArray(detail))return detail.map(v=>(v.loc?.slice(1).join(" · ")||"Input")+": "+v.msg).join("; ");return "Request failed. Try again."}
async function api(path,body){const res=await fetch("/api/v2"+path,{credentials:"same-origin",...(body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)})});const data=await res.json().catch(()=>({detail:"Server response unavailable."}));if(!res.ok){const e=new Error(errorText(data.detail));e.status=res.status;throw e}return data}
function rid(){return crypto.randomUUID?crypto.randomUUID().replaceAll("-",""):Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,"0")).join("")}
async function mutate(path,body){const key=path+"|"+JSON.stringify(body);if(!state.pending.has(key))state.pending.set(key,rid());try{const data=await api(path,{...body,request_id:state.pending.get(key)});state.pending.delete(key);return data}catch(e){if(e.status&&e.status<500)state.pending.delete(key);throw e}}
function setBusy(button,busy){button.disabled=busy;button.setAttribute("aria-busy",String(busy))}
function rowCell(tr,title,detail){const td=el("td");td.append(el("strong",title));if(detail)td.append(el("small",detail));tr.append(td);return td}
function empty(tbody,n,msg){tbody.replaceChildren();const tr=el("tr"),td=el("td",msg,"empty");td.colSpan=n;tr.append(td);tbody.append(tr)}
function card(label,amount,hint,cls=""){const a=el("article",undefined,"money-card");a.append(el("span",label),el("strong",amount,cls),el("small",hint));return a}
function refreshControls(){const s=state.summary;if(!s)return;document.querySelectorAll(".requires-planner").forEach(b=>b.disabled=!s.can_manage);$("generate-buying").disabled=!s.can_manage||!s.initialized||!!state.generating;$("approve-buying").disabled=!s.can_manage||!state.plan?.positions?.length||!!state.plan?.approval||!$("confirm-buying").checked||!!state.approving||quoteExpired(state.plan)}
function renderSummary(){const s=state.summary;
  text("clock",niceDate(s.as_of_ist)+" · India");text("user-role",s.can_manage?"M":"V");$("user-role").title=s.can_manage?"Manager":"Viewer";
  text("available",s.initialized?money(s.available_cash_paise):"₹—");text("opening",s.initialized?money(s.opening_budget_paise):"Not set");
  text("outstanding",money(s.outstanding_cost_paise));text("unsold",num(s.by_type.hotel.unsold_units+s.by_type.flight.unsold_units));
  text("inventory-breakdown",num(s.by_type.hotel.unsold_units)+" room-nights · "+num(s.by_type.flight.unsold_units)+" seats");
  text("hotel-units",num(s.by_type.hotel.unsold_units)+" room-nights remaining");text("hotel-cost",money(s.by_type.hotel.outstanding_paise));
  text("flight-units",num(s.by_type.flight.unsold_units)+" seats remaining");text("flight-cost",money(s.by_type.flight.outstanding_paise));
  text("expiry-review",num(s.expiry_review_lots)+" lots to review");text("buying-cash","Available "+money(s.available_cash_paise));
  $("budget-form").hidden=s.initialized||!s.can_manage;
  const city=$("calendar-city");if(city.options.length===1)for(const c of s.markets){const o=el("option",c);o.value=c;city.append(o)}
  refreshControls();
}
async function refreshSummary(){state.summary=await api("/summary");renderSummary()}
async function finishMutation(message){try{await refreshSummary();notice(message);if(state.page==="inventory")await loadInventory();if(state.page==="audit")await loadAudit();if(state.page==="performance")await loadPerformance()}catch(e){notice(message+" Refresh failed: "+e.message,true)}}
function go(page){page=pages.includes(page)?page:"home";if(location.hash!=="#"+page)location.hash=page;else showPage(page)}
function showPage(page){if(!pages.includes(page))page="home";state.page=page;document.querySelectorAll(".page").forEach(p=>p.hidden=p.id!=="page-"+page);
  document.querySelectorAll("[data-page]").forEach(b=>{const active=b.dataset.page===page;b.classList.toggle("active",active);if(active)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current")});
  window.scrollTo({top:0});
  if(page==="home"){refreshSummary().catch(e=>notice(e.message,true));loadHomeEvents()}
  if(page==="buying"){loadHotelCatalog();loadContext();refreshSummary().catch(e=>notice(e.message,true))}
  if(page==="inventory")loadInventory();if(page==="audit")loadAudit();if(page==="performance")loadPerformance();
}
document.querySelectorAll("[data-page],[data-go]").forEach(b=>b.addEventListener("click",()=>{$("notice").hidden=true;go(b.dataset.page||b.dataset.go)}));
window.addEventListener("hashchange",()=>showPage(location.hash.slice(1)));
$("budget-form").addEventListener("submit",async e=>{e.preventDefault();const b=e.target.querySelector("button");setBusy(b,true);try{await mutate("/budget",{budget:String(new FormData(e.target).get("budget")).trim()});await finishMutation("Budget set. You can now plan purchases.");e.target.reset()}catch(err){notice(err.message,true)}finally{setBusy(b,false);refreshControls()}});
const PAGE=15;let invSeq=0,auditSeq=0,performanceSeq=0;
function updatePager(prefix,result){text(prefix+"-page",result.total?num(result.offset+1)+"–"+num(Math.min(result.offset+result.limit,result.total))+" of "+num(result.total):"0 records");$(prefix+"-prev").disabled=result.offset===0;$(prefix+"-next").disabled=result.offset+result.limit>=result.total}
async function loadInventory(){const seq=++invSeq,body=$("inventory-rows");try{const p=await api("/inventory?"+new URLSearchParams({limit:PAGE,offset:state.inventoryOffset,status:$("inventory-status").value,product_type:$("inventory-kind").value}));if(seq!==invSeq)return;
  if(p.total&&!p.records.length&&state.inventoryOffset){state.inventoryOffset=Math.max(0,state.inventoryOffset-PAGE);return loadInventory()}text("inventory-count",num(p.total)+" lots");body.replaceChildren();if(!p.records.length)empty(body,8,"No inventory here yet. Confirm a purchase from Buying.");
  for(const r of p.records){const tr=el("tr");rowCell(tr,r.product,(r.origin?r.origin+" → ":"")+r.city+" · "+r.reference);tr.append(el("td",niceDate(r.service_date)),el("td",num(r.remaining)+" / "+num(r.units)),el("td",money(r.unit_cost_paise)),el("td",money(r.ask_paise)),el("td",money(r.outstanding_paise)));const td=el("td");td.append(el("span",r.state==="expiry_review"?"Review expiry":r.state==="active"?"Unsold":"Closed","tag "+(r.state==="expiry_review"?"warn":r.state)));tr.append(td);const c=el("td"),b=el("button","Manage","secondary");b.disabled=!state.summary?.can_manage||!r.remaining;b.addEventListener("click",()=>openLot(r));c.append(b);tr.append(c);body.append(tr)}updatePager("inventory",p)
}catch(e){if(seq===invSeq)empty(body,8,e.message)}}
for(const id of ["inventory-kind","inventory-status"])$(id).addEventListener("change",()=>{state.inventoryOffset=0;loadInventory()});
$("inventory-prev").addEventListener("click",()=>{state.inventoryOffset=Math.max(0,state.inventoryOffset-PAGE);loadInventory()});$("inventory-next").addEventListener("click",()=>{state.inventoryOffset+=PAGE;loadInventory()});
function auditDetail(r){const d=r.detail;if(r.action==="purchase")return num(d.units)+" units · "+money(d.unit_cost_paise)+"/unit · "+d.city+(d.plan_id?" · Plan "+d.plan_id.slice(0,8):"");if(r.action==="price_adjustment")return money(d.old_ask_paise)+" → "+money(d.new_ask_paise)+" · "+d.reason;if(r.action==="settle_sale")return num(d.units)+" units · "+money(d.net_receipt_paise)+" net · "+d.reason;if(r.action==="expire")return num(d.units)+" units expired · "+d.reason;return "Opening INR capital"}
async function loadAudit(){const seq=++auditSeq,body=$("audit-rows");try{const p=await api("/audit?"+new URLSearchParams({limit:PAGE,offset:state.auditOffset,action:$("audit-filter").value}));if(seq!==auditSeq)return;
  if(p.total&&!p.records.length&&state.auditOffset){state.auditOffset=Math.max(0,state.auditOffset-PAGE);return loadAudit()}text("audit-count",num(p.total)+" recorded entries");body.replaceChildren();if(!p.records.length)empty(body,6,"No records match this filter.");
  for(const r of p.records){const tr=el("tr");tr.append(el("td",new Date(r.at).toLocaleString("en-IN",{timeZone:"Asia/Kolkata",dateStyle:"medium",timeStyle:"short"})),el("td",actions[r.action]||r.action));rowCell(tr,r.detail.reference||"Budget",auditDetail(r));tr.append(el("td",money(r.cash_delta),signed(r.cash_delta)),el("td",money(r.realized_delta),signed(r.realized_delta)),el("td",r.actor));body.append(tr)}updatePager("audit",p)
}catch(e){if(seq===auditSeq)empty(body,6,e.message)}}
$("audit-filter").addEventListener("change",()=>{state.auditOffset=0;loadAudit()});
$("audit-prev").addEventListener("click",()=>{state.auditOffset=Math.max(0,state.auditOffset-PAGE);loadAudit()});$("audit-next").addEventListener("click",()=>{state.auditOffset+=PAGE;loadAudit()});
$("verify-journal").addEventListener("click",async()=>{const b=$("verify-journal");setBusy(b,true);try{const r=await api("/verify");notice("Verified "+num(r.journal_entries)+" entries and "+num(r.lots)+" inventory lots. Available budget: "+money(r.cash_paise))}catch(e){notice(e.message,true)}finally{setBusy(b,false)}});
const lf=$("lot-form"),dialog=$("lot-dialog");
function switchAction(action){state.action=action;for(const [key,id] of [["price","price-fields"],["settlement","settlement-fields"],["expire","expiry-fields"]]){$(id).hidden=key!==action;$(id).querySelectorAll("input").forEach(i=>{i.disabled=key!==action;i.required=key===action})}document.querySelectorAll("[data-action]").forEach(b=>{b.classList.toggle("selected",b.dataset.action===action);b.setAttribute("aria-pressed",String(b.dataset.action===action))});text("dialog-submit",action==="price"?"Confirm price":action==="settlement"?"Record sale":"Confirm expiry");$("dialog-error").hidden=true}
function openLot(r){state.lot=r;lf.reset();text("dialog-title",r.product);text("dialog-subtitle",r.reference+" · "+num(r.remaining)+" remaining · "+niceDate(r.service_date));lf.elements.new_ask.value=(r.ask_paise/100).toFixed(2);lf.elements.unit_revenue.value=(r.ask_paise/100).toFixed(2);lf.elements.settled_units.max=r.remaining;lf.elements.settled_units.value=1;
  document.querySelectorAll("[data-action]").forEach(b=>b.disabled=(b.dataset.action==="expire"&&r.state!=="expiry_review")||(b.dataset.action==="price"&&r.state==="expiry_review"));switchAction(r.state==="expiry_review"?"settlement":"price");dialog.showModal()}
document.querySelectorAll("[data-action]").forEach(b=>b.addEventListener("click",()=>switchAction(b.dataset.action)));
$("dialog-close").addEventListener("click",()=>dialog.close());$("dialog-cancel").addEventListener("click",()=>dialog.close());
lf.addEventListener("submit",async e=>{e.preventDefault();const r=state.lot,f=new FormData(lf),act=state.action,b=$("dialog-submit");const base={version:r.version,reason:String(f.get("reason"))};let endpoint,body;
  if(act==="price"){endpoint="price";body={...base,ask:String(f.get("new_ask"))}}else if(act==="settlement"){endpoint="settlements";body={...base,units:Number(f.get("settled_units")),unit_revenue:String(f.get("unit_revenue")),fees:String(f.get("fees"))}}else{endpoint="expire";body=base}
  setBusy(b,true);$("dialog-error").hidden=true;try{await mutate("/inventory/"+r.id+"/"+endpoint,body);dialog.close();await finishMutation(act==="price"?"Asking price updated.":act==="settlement"?"Sale recorded. Net proceeds returned to budget.":"Expired units written off.")}catch(e){$("dialog-error").hidden=false;text("dialog-error",e.message)}finally{setBusy(b,false)}});
// Buying, calendar and map.
let contextSeq=0,homeSeq=0,signalSeq=0;
const svgNS="http://www.w3.org/2000/svg";
function svgNode(tag,attrs={}){const node=document.createElementNS(svgNS,tag);for(const [k,v] of Object.entries(attrs))node.setAttribute(k,String(v));return node}
function mapPoint(lon,lat){return [44+(lon-67)*12.65,27+(37.5-lat)*16.1]}
const labelOffsets={Mumbai:[-9,-14],Pune:[13,9],Goa:[-10,14],Kochi:[-9,15],Bengaluru:[-12,-12],Chennai:[11,12],Hyderabad:[12,-6],Indore:[11,12],Jaipur:[-12,-10],Ahmedabad:[-13,13],Delhi:[10,12],Chandigarh:[-12,-12],Lucknow:[11,-9],Kolkata:[11,-8],Bhubaneswar:[10,13]};
const monthName=m=>new Intl.DateTimeFormat("en-IN",{month:"short",timeZone:"UTC"}).format(new Date(Date.UTC(2026,m-1,1)));
function eventCard(r){const card=el("div",undefined,"event-item"),dt=el("div",undefined,"event-date");const d=new Date(r.starts+"T00:00:00+05:30");dt.append(el("b",r.precision==="month_window"?"~":d.toLocaleDateString("en-IN",{day:"2-digit",timeZone:"Asia/Kolkata"})),el("small",d.toLocaleDateString("en-IN",{month:"short",timeZone:"Asia/Kolkata"})));
  const t=el("div",undefined,"event-text");const status=r.kind==="provider"?(r.stale?"Stale provider record":r.priority?"Priority event":"Provider event"):(statusNames[r.status]||"Calendar review");t.append(el("strong",r.title),el("small",r.city+" · "+status),el("small",niceDate(r.starts)+(r.ends===r.starts?"":" – "+niceDate(r.ends))));card.append(dt,t);if(typeof r.source_url==="string"&&/^https:\/\//.test(r.source_url)){const a=el("a","Source ↗");a.href=r.source_url;a.target="_blank";a.rel="noopener noreferrer";a.title=r.source;card.append(a)}
  const b=el("button","Plan ↗","event-plan");b.title="Plan purchases for this event";b.addEventListener("click",()=>focusEvent(r));card.append(b);return card}
function sourceSummary(r){return (r.calendar_available?"Calendar available":"Calendar unavailable")+" · "+r.fresh_scopes+"/"+r.scopes+" fresh live markets"+(r.calendar_coverage_warning?" · dates beyond calendar coverage":"")}
async function loadHomeEvents(){const seq=++homeSeq,b=$("home-event-list");try{const r=await api("/signals?horizon=monthly&limit=4");if(seq!==homeSeq)return;text("home-event-status",num(r.total)+" upcoming signals · "+sourceSummary(r));b.replaceChildren();if(!r.records.length)b.append(el("p","No matching events in available sources.","muted"));else r.records.forEach(x=>b.append(eventCard(x)))}catch(e){if(seq===homeSeq){text("home-event-status","Event feed unavailable");b.replaceChildren(el("p",e.message,"muted"))}}}
function renderMap(){const c=state.context,svg=$("india-map");svg.replaceChildren();if(!c)return;
  const outline=INDIA_BOUNDARY.map(ring=>ring.map((pair,i)=>{const [x,y]=mapPoint(...pair);return(i?"L":"M")+x.toFixed(1)+","+y.toFixed(1)}).join(" ")+"Z").join(" ");svg.append(svgNode("path",{d:outline,class:"india-outline"}));
  const loc=new Map(c.markers.map(m=>[m.city,mapPoint(m.longitude,m.latitude)]));
  const elevated=c.routes.filter(r=>r.elevated).slice(0,12);
  for(const r of elevated){const a=loc.get(r.origin),b=loc.get(r.destination);if(!a||!b)continue;const[x1,y1]=a,[x2,y2]=b,mx=(x1+x2)/2+(y2-y1)*.10,my=(y1+y2)/2-(x2-x1)*.10,path=svgNode("path",{d:`M ${x1} ${y1} Q ${mx} ${my} ${x2} ${y2}`,class:"demand-route"+(state.mapRoute===r.origin+"|"+r.destination?" highlighted":"")});const t=svgNode("title");t.textContent=r.origin+" → "+r.destination+" · peak index "+r.peak_index+" in "+monthName(r.peak_month);path.append(t);svg.append(path)}
  const flagged=new Set(state.eventCities||[]);
  for(const m of c.markers){const [x,y]=loc.get(m.city),[dx,dy]=labelOffsets[m.city]||[10,-10];const group=svgNode("g",{class:"map-city",tabindex:0,role:"button","aria-label":m.city+(flagged.has(m.city)?", event to review":"")});if(flagged.has(m.city))group.append(svgNode("circle",{cx:x,cy:y,r:10,class:"map-event-halo"}));group.append(svgNode("circle",{cx:x,cy:y,r:c.city===m.city?6.8:4.8,class:"map-pin"+(c.city===m.city?" selected":"")}));const t=svgNode("text",{x:x+dx,y:y+dy,"text-anchor":dx<0?"end":"start",class:"map-label"});t.textContent=m.city;group.append(t);
    const select=()=>{$("calendar-city").value=m.city;changeScope()};group.addEventListener("click",select);group.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();select()}});svg.append(group)}
}
function renderRoutes(){const c=state.context,b=$("route-watch");b.replaceChildren();if(!c)return;const routes=c.routes.filter(x=>x.elevated);if(!routes.length)b.append(el("p","No route exceeds the seasonal peak threshold in this selection.","muted"));
  for(const r of routes.slice(0,8)){const btn=el("button",undefined,"route-button");btn.append(el("span",r.origin+" → "+r.destination),el("b","+"+Math.round(r.peak_index-100)+"% · "+monthName(r.peak_month)));btn.addEventListener("click",()=>{state.mapRoute=r.origin+"|"+r.destination;text("market-readout",r.origin+" → "+r.destination+" · "+monthName(r.peak_month)+" historical passenger index "+r.peak_index+" (100 = usual monthly average)");renderMap()});b.append(btn)}
  if(routes.length>8)b.append(el("p","Showing eight strongest of "+routes.length+" routes. Select a city to narrow results.","muted"))
}
async function loadEvents(scope,seq){const s=++signalSeq,body=$("event-list");try{const r=await api("/signals?"+new URLSearchParams({horizon:scope.horizon,city:scope.city,offset:state.eventPage*8,limit:8}));if(s!==signalSeq||seq!==contextSeq)return;if(r.total&&r.offset>=r.total){state.eventPage=0;return loadEvents(scope,seq)}state.eventCities=r.event_cities;renderMap();text("event-status",num(r.total)+" signals · "+sourceSummary(r));body.replaceChildren();if(!r.records.length)body.append(el("p","No matching events in available sources.","muted"));else r.records.forEach(x=>body.append(eventCard(x)));updatePager("events",r);
  text("signal-source","Calendar: 2024–2028. Live feed covers a bounded 45-day window and may be incomplete."+ (r.truncated?" Provider snapshot truncated.":"")+(r.live_status==="unavailable"?" Live feed could not be verified.":""))
}catch(e){if(s===signalSeq&&seq===contextSeq){text("event-status",e.message);state.eventCities=[];body.replaceChildren();renderMap();$("events-prev").disabled=true;$("events-next").disabled=true}}}
async function loadContext(){const seq=++contextSeq,scope={horizon:state.horizon,city:$("calendar-city").value};state.eventPage=0;state.eventCities=[];state.mapRoute=null;state.context=null;$("india-map").replaceChildren();$("route-watch").replaceChildren();text("map-status","Checking historical market data…");text("event-status","Updating alerts…");$("event-list").replaceChildren();
  const events=loadEvents(scope,seq);
  try{const c=await api("/market-context?"+new URLSearchParams(scope));if(seq!==contextSeq)return;state.context=c;text("window-dates",niceDate(c.as_of)+" — "+niceDate(c.end_exclusive)+" (end exclusive)");text("map-status",num(c.markers.length)+" cities · "+names[c.horizon]);const selected=c.markers.find(x=>x.city===c.city);text("market-readout",selected?selected.city+" · seasonal arrival index "+(selected.arrival_index??"unavailable")+" (100 = usual average)":"Select a city or route to see its historical demand context.");renderMap();renderRoutes()}catch(e){if(seq===contextSeq){text("map-status",e.message);text("window-dates","Window unavailable")}}await events
}
function invalidatePlan(){if(state.plan&&!state.approving){state.plan=null;$("buying-result").hidden=true;$("confirm-buying").checked=false;refreshControls()}}
function clearFocus(){state.focusDate=null;state.focusTitle=null;$("focus-chip").hidden=true}
function changeScope(){clearFocus();invalidatePlan();state.generation++;loadContext()}
function focusEvent(r){
  if(state.approving||!state.summary)return;
  if(state.page==="home")state.horizon="monthly";
  const city=state.summary.markets.includes(r.city)?r.city:"all";$("calendar-city").value=city;
  clearFocus();
  const today=state.summary.as_of_ist;
  if(r.precision!=="month_window"&&!r.stale&&r.ends>=today){state.focusDate=r.starts<today?today:r.starts;state.focusTitle=r.title;text("focus-label","Event review date: "+niceDate(state.focusDate)+" · "+r.title);$("focus-chip").hidden=false}
  else{state.focusTitle=r.title;text("focus-label","Review "+r.title+" · date not confirmed; using the selected period");$("focus-chip").hidden=false}
  document.querySelectorAll("[data-horizon]").forEach(b=>{b.classList.toggle("selected",b.dataset.horizon===state.horizon);b.setAttribute("aria-pressed",String(b.dataset.horizon===state.horizon))});
  invalidatePlan();state.generation++;go("buying");if(state.page==="buying")$("buying-form").scrollIntoView({behavior:"smooth",block:"center"});
}
$("clear-focus").addEventListener("click",()=>{clearFocus();invalidatePlan();state.generation++});
document.querySelectorAll("[data-horizon]").forEach(b=>b.addEventListener("click",()=>{state.horizon=b.dataset.horizon;document.querySelectorAll("[data-horizon]").forEach(btn=>{btn.classList.toggle("selected",btn===b);btn.setAttribute("aria-pressed",String(btn===b))});changeScope()}));
$("calendar-city").addEventListener("change",changeScope);$("refresh-calendar").addEventListener("click",()=>loadContext());
$("events-prev").addEventListener("click",()=>{state.eventPage=Math.max(0,state.eventPage-1);loadEvents({horizon:state.horizon,city:$("calendar-city").value},contextSeq)});
$("events-next").addEventListener("click",()=>{state.eventPage++;loadEvents({horizon:state.horizon,city:$("calendar-city").value},contextSeq)});
$("plan-profile").addEventListener("change",()=>{const val=$("plan-profile").value,m={conservative:5,balanced:10,aggressive:20};text("risk-caption","Modeled tail-loss limit: "+m[val]+"% of new budget and separately "+m[val]+"% of the whole planning envelope. Actual losses can be higher.");invalidatePlan();state.generation++});
$("plan-budget").addEventListener("input",()=>{invalidatePlan();state.generation++});
function sourceLink(label,url){if(typeof url!=="string"||!/^https:\/\//.test(url))return el("span",label);const a=el("a",label+" ↗");a.href=url;a.target="_blank";a.rel="noopener noreferrer";return a}
async function loadHotelCatalog(){const target=$("hotel-catalog");if(target.dataset.loaded)return;try{const data=await api("/hotel-catalog");target.replaceChildren();const groups=new Map();for(const r of data.records){if(!groups.has(r.city))groups.set(r.city,[]);groups.get(r.city).push(r)}for(const [city,rows] of groups){const box=el("div",undefined,"catalog-city");box.append(el("strong",city));for(const r of rows){const line=el("div");line.append(sourceLink(r.hotel_name,r.source_url),el("small",r.locality));box.append(line)}target.append(box)}target.dataset.loaded="yes"}catch(e){target.textContent=e.message}}
const sectionNames={season:"Season & travel pattern",festival:"Festivals & timing",economics:"Why this quantity",risk:"Risk & checks"};
function renderReasons(td,r,sections){td.replaceChildren();if(!sections?.length){td.append(el("p","Earlier draft: generate again for detailed verified reasons.","muted"));return}
  const list=el("div",undefined,"reason-list");for(const section of sections){const part=el("div",undefined,"reason-part");part.append(el("strong",sectionNames[section.section]||section.section),el("p",section.text));list.append(part)}td.append(list);
  const links=el("div",undefined,"reason-sources");if(r.hotel)links.append(sourceLink("Property listing",r.hotel.source_url));if(r.season_context)links.append(sourceLink("Season source",r.season_context.guidance_url));for(const e of r.festival_context||[])links.append(sourceLink(e.event,e.source_url));td.append(links)
}
async function enhanceReasons(p){if(!state.summary?.groq_enabled||!state.summary.can_manage||!p.positions.length||p.approval)return;text("explain-status","Groq is organizing the verified facts…");
  try{const result=await api("/buying/plans/"+p.plan_id+"/explain",{request_id:rid()});if(state.plan?.plan_id!==p.plan_id)return;const rows=new Map(result.rows.map(r=>[r.key,r.sections]));p.positions.forEach((r,i)=>{const td=$("plan-rows").children[i]?.querySelector(".why");if(td&&rows.has(r.key))renderReasons(td,r,rows.get(r.key))});text("explain-status",result.mode==="groq_edited_verified_facts"?"Groq-assisted wording · verified facts and numbers":"Verified plain-language explanations · Groq unavailable or rate-limited.")}catch(e){if(state.plan?.plan_id===p.plan_id)text("explain-status","Verified plain-language explanations · Groq unavailable.")}
}
function quoteExpired(p){return !!p?.supplier_strategy_version&&!p.approval&&p.positions.some(r=>Date.parse(r.supplier_quote.expires_at)<=Date.now())}
function quoteTime(value){return new Date(value).toLocaleString("en-IN",{timeZone:"Asia/Kolkata",day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"})+" IST"}
function renderSupplier(p){
  $("supplier-panel").hidden=!p.supplier_strategy_version;if(!p.supplier_strategy_version)return;
  const review=p.supplier_review,c=review.counts,tbody=$("supplier-rows"),waits=$("wait-rows");tbody.replaceChildren();waits.replaceChildren();
  $("supplier-details").open=!p.positions.length;
  const expiry=p.positions.length?new Date(Math.min(...p.positions.map(r=>Date.parse(r.supplier_quote.expires_at)))).toISOString():null;
  text("quote-summary",p.approval?"Approved simulated quotes recorded in audit.":quoteExpired(p)?"Mock quotes expired. Generate a fresh plan before approval.":num(c.quoted_products)+" mock quoted products · "+num(c.buy_now_lots)+" buy-now lots · "+num(c.wait_lots)+" deferred · "+num(c.economic_rejected)+" economics/risk rejected · "+num(c.lot_size_rejected)+" quote/budget rejected"+(expiry?" · approve before "+quoteTime(expiry):""));
  if(!p.positions.length)empty(tbody,6,"No selected buy-now lot.");
  for(const r of p.positions){const tr=el("tr"),q=r.supplier_quote,s=r.purchase_strategy,w=s.wait;
    rowCell(tr,r.product,niceDate(r.service_date));rowCell(tr,money(q.unit_cost_paise)+"/unit",num(q.available_units)+" units · min "+num(q.minimum_units)+" · step "+num(q.lot_step));
    rowCell(tr,quoteTime(q.expires_at),"Mock quote "+q.quote_id.slice(0,8));rowCell(tr,money(s.max_acquisition_paise),"No-event ceiling");
    const pc=rowCell(tr,money(s.recommended_ask_paise),s.price_factor_pct+"% of reference · gross");
    for(const t of s.price_trials)pc.append(el("small",money(t.ask_paise)+" · expected "+money(t.expected_contribution_paise)+" · CVaR "+money(t.cvar_paise)+(t.price_factor_pct===s.price_factor_pct?" · chosen":t.eligible?"":" · screened out")));
    rowCell(tr,"Now: "+money(s.buy_now.expected_contribution_paise),w.status==="comparison"?"Wait: "+money(w.expected_contribution_paise)+" · tail "+money(w.cvar_paise)+" · "+w.available_scenarios+"/20 feasible · "+niceDate(w.review_date):"No later pre-service window");tbody.append(tr)
  }
  text("wait-summary",num(review.deferred_product_count)+" product/date opportunities with a lot better deferred under the assumed scenarios · up to 12 shown.");
  if(!review.watchlist.length)empty(waits,5,"No feasible lot preferred waiting under these assumptions.");
  for(const w of review.watchlist){const tr=el("tr");rowCell(tr,w.product,niceDate(w.service_date));rowCell(tr,num(w.units)+" units",money(w.unit_cost_paise)+"/unit now");rowCell(tr,money(w.buy_now.expected_contribution_paise),"Tail loss "+money(w.buy_now.cvar_paise));rowCell(tr,money(w.wait.expected_contribution_paise),"Tail loss "+money(w.wait.cvar_paise)+" · "+w.wait.available_scenarios+"/20 feasible scenarios");rowCell(tr,niceDate(w.review_date),"Requote manually");waits.append(tr)}
}
setInterval(()=>{if(state.plan?.supplier_strategy_version&&quoteExpired(state.plan)){text("quote-summary","Mock quotes expired. Generate a fresh plan before approval.");refreshControls()}},1000);
function renderPortfolio(p){
  const r=p.portfolio_risk;
  $("portfolio-panel").hidden=!r;if(!r)return;
  const metrics=$("portfolio-metrics");metrics.replaceChildren();
  const ok=r.eligible;
  text("portfolio-scope",num(r.open_lot_count)+" existing open lots · Planning envelope "+money(r.envelope_paise)+" · No-event risk gate");
  text("portfolio-status",ok?"Within modeled limits":"Limit breach · buying blocked");$("portfolio-status").className="pill "+(ok?"portfolio-ok":"portfolio-block");
  const cards=[
    ["Existing outstanding cost",r.existing_capital_paise,"All open inventory"],
    ["Combined cost if approved",r.combined_capital_paise,"Cash after: "+money(r.cash_after_paise)],
    ["Combined tail loss",r.after_no_event.cvar_paise,"Before "+money(r.before.cvar_paise)+" · limit "+money(r.combined_cvar_limit_paise)],
    ["Severe stress loss",r.after_stress_worst_loss_paise,"Before "+money(r.before_stress_worst_loss_paise)+" · limit "+money(r.combined_stress_limit_paise)]
  ];
  for(const [label,v,hint] of cards){const d=el("div",undefined,"plan-stat");d.append(el("span",label),el("strong",money(v)),el("small",hint));metrics.append(d)}
  const names={existing_cvar_limit:"Existing modeled tail loss exceeds its combined limit",existing_stress_limit:"Existing stress loss exceeds its combined limit",existing_concentration:"Existing concentration exceeds limit",combined_cvar_limit:"Combined modeled tail-loss limit exceeded",combined_stress_limit:"Combined stress limit exceeded",combined_concentration:"Combined exposure exceeds limit"};
  const reasons=[...new Set([...r.preexisting_breaches,...r.violations])].map(x=>{const parts=x.split(":");return (names[parts[0]]||parts[0].replaceAll("_"," "))+(parts.length>1?" · "+parts.slice(1).join(" / "):"")});
  $("portfolio-alert").hidden=ok;text("portfolio-alert",reasons.join("; ")+(ok?"":". Review existing inventory; no new allocation will be approved. No automatic inventory liquidation."));
  const exp=$("portfolio-exposure");exp.replaceChildren();
  if(!r.exposure.length)empty(exp,5,"No committed inventory in this plan.");
  for(const x of r.exposure){const tr=el("tr");rowCell(tr,x.name,x.group.replace("_cap_pct",""));rowCell(tr,money(x.existing_paise));rowCell(tr,money(x.new_paise));rowCell(tr,money(x.combined_paise),x.combined_paise>x.limit_paise?"Limit exceeded":"Within limit");rowCell(tr,money(x.limit_paise));exp.append(tr)}
  const labels={approved_forecast_runoff:"Conservative approved forecast runoff",no_verified_forecast:"No verified forecast · zero recovery",service_due_or_past:"Service due/past · zero recovery",shared_demand_overlap:"Shared demand overlap · zero recovery"};
  text("portfolio-valuation",Object.entries(r.valuation_counts).map(([k,v])=>num(v)+" · "+(labels[k]||k)).join(" · ")||"No existing holdings.");
  const lots=$("portfolio-holdings");lots.replaceChildren();if(!r.largest_stressed_holdings.length)empty(lots,5,"No open inventory.");
  for(const h of r.largest_stressed_holdings){const tr=el("tr");rowCell(tr,h.product,niceDate(h.service_date));rowCell(tr,num(h.remaining_units));rowCell(tr,money(h.capital_paise));rowCell(tr,labels[h.reason]||h.reason);rowCell(tr,money(h.worst_loss_paise));lots.append(tr)}
}
// Native disclosure cards keep every original explanation and source available,
// without turning a short purchase list into a very tall table.
function purchaseValue(label,value,hint="",cls=""){
  const item=el("div",undefined,"purchase-value "+cls);
  item.append(el("span",label),el("strong",value));
  if(hint)item.append(el("small",hint));
  return item
}
function purchaseCard(r,i){
  const hotel=r.product_type==="hotel";
  const card=el("article",undefined,"purchase-card "+(hotel?"hotel-card":"flight-card"));
  const header=el("div",undefined,"purchase-card-header");
  const meta=el("div",undefined,"purchase-card-meta");
  const identity=el("div",undefined,"purchase-identity");
  const icon=el("span",hotel?"H":"✈","purchase-icon");icon.setAttribute("aria-hidden","true");
  identity.append(icon,el("span",hotel?"Hotel · simulated offer":"Flight · simulated offer"));
  meta.append(identity);
  if(r.opportunity?.rank!=null)meta.append(el("span","Opportunity #"+num(r.opportunity.rank),"purchase-rank"));
  const title=el("h4",hotel?r.product.replace(/ · room-night$/,""):r.product.replace(/^Simulated /,""));
  title.id="purchase-title-"+i;card.setAttribute("aria-labelledby",title.id);
  const location=[r.origin?r.origin+" → "+r.city:r.city,r.hotel?.locality].filter(Boolean).join(" · ");
  header.append(meta,title,el("p",location,"purchase-location"));
  const body=el("div",undefined,"purchase-card-body");
  const figures=el("div",undefined,"purchase-figures");
  figures.append(purchaseValue("Total cost",money(r.capital_paise),"If approved","purchase-cost"),
    purchaseValue("Expected profit",money(r.expected_contribution_paise),"Modeled · not earned","purchase-return "+signed(r.expected_contribution_paise)));
  const facts=el("div",undefined,"purchase-facts");
  facts.append(purchaseValue("Travel date",niceDate(r.service_date),num(r.lead_days)+" days away"),
    purchaseValue("Quantity",num(r.units),hotel?(r.units===1?"room-night":"room-nights"):(r.units===1?"seat":"seats")),
    purchaseValue("Buy price / unit",money(r.unit_cost_paise)));
  body.append(figures,facts);
  // Surface the existing strategy output; never invent a quote or selling price.
  if(r.purchase_strategy&&r.supplier_quote){
    const strategy=el("div",undefined,"purchase-strategy");
    strategy.append(purchaseValue("Suggested selling price",money(r.purchase_strategy.recommended_ask_paise),"Per unit · gross, modeled"),
      purchaseValue("Buy-by review",quoteTime(r.supplier_quote.expires_at),"Mock quote expiry"));
    body.append(strategy)
  }
  const context=el("div",undefined,"purchase-context");
  if(r.season_context?.visit_guidance==="recommended_window"){
    context.append(el("span","Recommended travel season","context-chip season-chip"));
  }else if(r.season_context?.visit_guidance==="outside_documented_window"){
    context.append(el("span","Outside suggested travel season","context-chip neutral-chip"));
  }
  const events=r.festival_context||[];
  if(events.length){
    const event=events[0],prefix=event.scope==="local_provider"?"Event to review: ":"Calendar: ";
    context.append(el("span",prefix+event.event+(events.length>1?" +"+(events.length-1)+" more":""),"context-chip event-chip"));
  }
  if(context.childElementCount)body.append(context);
  if(r.worst_position_loss_paise!=null){
    const risk=el("div",undefined,"purchase-risk");
    risk.append(el("span","Worst modeled lot loss"),el("strong",money(r.worst_position_loss_paise)));
    body.append(risk);
  }
  const details=el("details",undefined,"purchase-reason");
  const summary=el("summary");
  summary.append(el("span","Why buy this lot?"),el("span","Season · events · economics · risk","reason-summary-hint"));
  const reasons=el("div",undefined,"why");renderReasons(reasons,r,r.explanation);
  details.append(summary,reasons);details.addEventListener("toggle",syncReasonToggle);
  card.append(header,body,details);
  return card
}
function syncReasonToggle(){
  const list=[...$("plan-rows").querySelectorAll(".purchase-reason")],all=list.length>0&&list.every(d=>d.open);
  const b=$("toggle-reasons");b.hidden=!list.length;b.setAttribute("aria-expanded",String(all));
  b.textContent=all?"Collapse all reasoning":"Expand all reasoning";
}
$("toggle-reasons").addEventListener("click",()=>{
  const open=$("toggle-reasons").getAttribute("aria-expanded")!=="true";
  $("plan-rows").querySelectorAll(".purchase-reason").forEach(d=>d.open=open);
  syncReasonToggle();
});
function renderPurchases(p){
  const list=$("plan-rows");list.replaceChildren();
  text("plan-count",num(p.positions.length));
  if(!p.positions.length){
    const empty=el("div",undefined,"purchase-empty");
    empty.append(el("strong","No recommended purchases"),el("p","Your budget remains uncommitted. Review the modeled constraints above or adjust your planning inputs."));
    list.append(empty)
  }else p.positions.forEach((r,i)=>list.append(purchaseCard(r,i)));
  syncReasonToggle();
}
function renderPlan(p){state.plan=p;const m=p.metrics;const buy=p.positions.length>0;const budget=p.inputs.budget_paise;
  $("buying-result").hidden=false;text("plan-context",(({advanced:"History-based ML · synthetic-trained",ml:"Earlier ML · synthetic-trained"})[p.inputs.forecast_mode]||"Original simulation")+" · "+names[p.inputs.horizon]+" · "+(p.inputs.city==="all"?"All cities":p.inputs.city)+" · "+(p.inputs.focus_date?"Event date "+niceDate(p.inputs.focus_date):niceDate(p.as_of_ist)));text("plan-status",p.approval?"Purchased":buy?"Ready for review":"No purchase proposed");$("plan-status").className="pill "+(p.approval?"status-approved":buy?"status-ready":"status-no-buy");
  const grid=$("plan-metrics");grid.replaceChildren();for(const [label,v,hint,cls] of [["New investment if approved",m.capital_paise,"From "+money(budget),""],["Unspent budget",m.remaining_budget_paise,"Retained as cash",""],["Expected profit",m.expected_contribution_paise,"Modeled · not earned",signed(m.expected_contribution_paise)],["New-lot tail loss",m.cvar_paise,"Limit "+money(m.risk_limit_paise),""]]){const d=el("div",undefined,"plan-stat");d.append(el("span",label),el("strong",money(v),cls),el("small",hint));grid.append(d)}
  const noBuy={no_positive_no_event_plan:"No proposed allocation passed the no-event risk-adjusted check. Event upside alone cannot justify a purchase.",no_eligible_options:"No candidate lot passed the budget, minimum-lot and expected-profit checks.",no_positive_risk_adjusted_plan:"Eligible lots were found, but the modeled downside outweighed the expected return for this risk preference.",no_verified_solver_solution:"The solver did not return a verified feasible allocation.",exact_audit_rejected:"The proposed allocation did not pass the final audit."};
  noBuy.existing_portfolio_limit_breach="Existing inventory already breaches portfolio risk or concentration limits. Review current holdings before new purchases.";
  noBuy.exact_portfolio_audit_rejected="No allocation passed the independent combined portfolio risk audit.";
  if(p.supplier_strategy_version)noBuy.no_eligible_options="No buy-now lot passed quote, economic, risk and timing gates. Check the wait watchlist and screening counts.";
  const counts=num(p.candidate_count)+" candidates · "+num(p.eligible_option_count)+" eligible lot options. ";
  text("plan-why",counts+(buy?"These lots offer positive estimated margin while staying within the selected new budget and modeled risk limits. Unused budget stays available.":(noBuy[p.solver_status]||"No verified positive allocation was returned.")+" Your budget stays uncommitted."));
  renderPurchases(p);
  $("opportunities-panel").hidden=!p.opportunity_version;$("opportunities-panel").open=!buy&&!!p.opportunities?.length;$("event-comparison").hidden=!p.opportunity_version||!p.inputs.event_sensitivity;
  if(p.opportunity_version){
    const t=$("opportunity-rows");t.replaceChildren();
    const ev=p.event_snapshot||{}, base=p.no_event_same_lots||m, n=ev.events?.length||0;
    text("rank-status",num(p.ranked_opportunity_count)+" ranked product/date opportunities · top 12 shown · ranking considers modeled return, downside and archived scarcity.");
    const stateText=ev.status==="disabled"?"Event sensitivity off":n?num(n)+" eligible fresh provider signals":"No qualifying live-event evidence ("+(ev.status||"unavailable").replaceAll("_"," ")+")";
    text("event-comparison",stateText+". Same selected lots without event upside: "+money(base.expected_contribution_paise)+". With selected settings: "+money(m.expected_contribution_paise)+". Difference: "+money(m.expected_contribution_paise-base.expected_contribution_paise)+". Simulated, not a second portfolio optimization.");
    if(!p.opportunities.length)empty(t,7,"No qualified product/date lots.");
    for(const o of p.opportunities){const r=el("tr"),a=o.opportunity;rowCell(r,"#"+o.rank+" · "+o.product,o.city+(o.selected?" · selected lot":" · review only"));rowCell(r,niceDate(o.service_date));rowCell(r,num(o.units)+" units",money(o.capital_paise));rowCell(r,money(o.expected_contribution_paise??a.expected_contribution_paise),(a.expected_return_bp/100).toFixed(1)+"% of capital");rowCell(r,money(a.tail_loss_paise),"Modeled tail");rowCell(r,a.future_stockout_probability==null?"Not predicted":(100*a.future_stockout_probability).toFixed(0)+"% stockout proxy",a.archived_available_units==null?"No archived quote quantity":a.archived_available_units.toFixed(1)+" archived units · unconfirmed");const ec=rowCell(r,o.event_uplift_pct?"+"+o.event_uplift_pct+"% assumed":"No uplift",o.event||"No matching signal");if(o.event_evidence){ec.append(el("small","Provider rank "+o.event_evidence.rank+"/100 · "+o.event_evidence.retrieved_at.slice(0,16)+" UTC"));ec.append(sourceLink("Provider",o.event_evidence.source_url))}t.append(r)}
  }
  renderPortfolio(p);
  renderSupplier(p);
  text("explain-status",buy?"Verified plain-language explanations · based on sourced context and modeled scenarios.":"");if(buy)enhanceReasons(p);

  const detail=$("plan-risk-detail");detail.replaceChildren(el("p","Risk is the average of the two worst losses across 20 assumed scenarios (90% CVaR). Worst modeled loss: "+money(m.worst_loss_paise)+". Actual loss may be higher. "+(p.portfolio_risk?"The combined portfolio adds every open lot and tests 20% lower demand and 15% lower net selling prices, with zero unsold recovery.":"Earlier draft: existing inventory was excluded; regenerate before approval."),"muted"));
  if(p.portfolio_risk){const r=p.portfolio_risk;detail.append(el("p","New-lot stress loss: "+money(r.new_stress_worst_loss_paise)+" / "+money(r.new_stress_limit_paise)+". Incremental no-event risk-adjusted contribution: "+money(r.incremental_no_event_objective_paise)+". Combined CVaR change: "+money(r.incremental_cvar_paise)+". These are scenario estimates, not guaranteed losses or profit.","muted"))}
  $("confirm-buying").checked=false;$("confirm-buying").disabled=!!p.approval||!buy||!state.summary?.can_manage;text("approval-status",p.approval?"Recorded. Inventory and budget have been updated.":"Approval updates your simulated budget and inventory together.");refreshControls();
}
// The manager chooses business constraints, not implementation switches.
function managerPlanPayload(form,horizon,city,focusDate){
  return {budget:String(form.get("budget")).trim(),horizon,city,profile:String(form.get("profile")),minimum_lead_days:0,
    forecast_mode:"advanced",event_sensitivity:true,supplier_strategy:true,...(focusDate?{focus_date:focusDate}:{})}
}
$("buying-form").addEventListener("submit",async e=>{e.preventDefault();if(state.generating)return;const button=$("generate-buying"),f=new FormData(e.target),generation=++state.generation;state.generating=true;invalidatePlan();button.disabled=true;button.textContent="Finding purchases…";text("buying-status","Forecasting demand, evaluating supplier opportunities and optimizing within your risk limits…");
  try{const p=await mutate("/buying/plans",managerPlanPayload(f,state.horizon,$("calendar-city").value,state.focusDate));if(generation!==state.generation){text("buying-status","Inputs changed. Generate again to use your new selection.");return}renderPlan(p);text("buying-status","");$("buying-result").scrollIntoView({behavior:"smooth",block:"start"})}catch(e){text("buying-status",e.message);notice(e.message,true)}finally{state.generating=false;button.textContent="Find purchases ↗";refreshControls()}});
$("confirm-buying").addEventListener("change",()=>refreshControls());
$("approve-buying").addEventListener("click",async()=>{if(!state.plan||!$("confirm-buying").checked||state.approving||quoteExpired(state.plan))return;const id=state.plan.plan_id,b=$("approve-buying");state.approving=true;b.disabled=true;b.textContent="Recording…";try{const r=await mutate("/buying/plans/"+id+"/approve",{confirmed:true});renderPlan(await api("/buying/plans/"+id));await refreshSummary();go("inventory");notice("Purchase recorded: "+num(r.lot_ids.length)+" lots, "+money(r.capital_paise)+" invested.")}catch(e){text("approval-status",e.message);notice(e.message,true)}finally{state.approving=false;b.textContent="Confirm purchase ↗";refreshControls()}});
setInterval(()=>{if(state.page==="home")loadHomeEvents();else if(state.page==="buying")loadEvents({horizon:state.horizon,city:$("calendar-city").value},contextSeq)},60000);
// Performance: accounting and understandable next-purchase suggestions.
function drawProfitChart(points){const svg=$("profit-chart");svg.replaceChildren();const label=(x,y,value,cls="chart-label",anchor="start")=>{const t=svgNode("text",{x,y,class:cls,"text-anchor":anchor});t.textContent=value;svg.append(t)};
  if(!points.length){label(20,105,"No recorded sales or expired inventory yet.","chart-empty");return}
  const values=points.map(p=>p.cumulative_realized_paise);let low=Math.min(0,...values),high=Math.max(0,...values);if(low===high){high=100;low=-100}
  const x0=120,x1=680,y0=22,y1=174,first=Date.parse(points[0].date),last=Date.parse(points.at(-1).date);
  const x=i=>first===last?(x0+x1)/2:x0+(Date.parse(points[i].date)-first)/(last-first)*(x1-x0),y=v=>y1-(v-low)/(high-low)*(y1-y0);
  for(const v of [...new Set([high,0,low])]){svg.append(svgNode("line",{x1:x0,y1:y(v),x2:x1,y2:y(v),class:v===0?"chart-zero":"chart-grid"}));label(0,y(v)+4,money(v))}
  const coords=values.map((v,i)=>[x(i),y(v)]);if(coords.length>1)svg.append(svgNode("polyline",{points:coords.map(p=>p.join(",")).join(" "),class:"profit-line"}));const end=coords.at(-1);svg.append(svgNode("circle",{cx:end[0],cy:end[1],r:5,class:"profit-dot"}));label(x0,201,niceDate(points[0].date));if(points.length>1)label(x1,201,niceDate(points.at(-1).date),"chart-label","end")
}
async function loadPerformance(){const seq=++performanceSeq;text("performance-status","Checking recorded outcomes…");try{const d=await api("/performance?limit=1");if(seq!==performanceSeq)return;const m=d.metrics,l=d.learning,grid=$("performance-metrics");grid.replaceChildren(card("Realized profit / loss",money(m.realized_net_paise),"Recorded sales margin less expiry",signed(m.realized_net_paise)),card("Total net sales receipts",money(m.settled_receipts_paise),"Returned to the buying budget"),card("Unsold inventory cost",money(m.outstanding_cost_paise),"Still invested, not realized loss"));
  $("performance-evidence").hidden=false;text("performance-status","");text("trend-total",money(m.realized_net_paise));$("trend-total").className="big-value "+signed(m.realized_net_paise);drawProfitChart(d.trend);text("settled-contribution",money(m.settled_contribution_paise));text("expiry-cost",money(m.expired_cost_paise));
  text("learning-support",l.eligible_closed_lots?num(l.eligible_closed_lots)+" comparable completed purchases · "+num(l.adjusted_cohorts)+" markets adjusted":"Learning starts after you record completed purchases.");
  const cards=$("learning-cohorts");cards.replaceChildren();const cohort=[...l.cohorts].sort((a,b)=>(a.demand_pct+a.net_price_pct)-(b.demand_pct+b.net_price_pct));
  if(!cohort.length){const a=el("div",undefined,"advice");a.append(el("strong","Build your purchase history"),el("p","Record sales and expired stock in Inventory & Pricing. The model needs at least five comparable lots on three past service dates before changing demand or price assumptions."));cards.append(a)}
  for(const r of cohort){const adjusted=r.demand_pct<100||r.net_price_pct<100,a=el("div",undefined,"advice");a.append(el("strong",r.label),el("p",adjusted?"Reduce exposure next time. The buying engine now uses "+r.demand_pct+"% of baseline modeled demand and "+r.net_price_pct+"% of baseline net selling price for this market.":"Keep the baseline assumptions. There is not enough evidence of material repeated downside to change them."),el("small",num(r.closed_lots)+" completed lots · "+num(r.distinct_service_dates)+" travel dates"));cards.append(a)}
  const body=$("attribution-rows");body.replaceChildren();if(!d.mature_cohorts.length)empty(body,6,"No fully completed past-date purchases yet.");for(const r of d.mature_cohorts){const t=el("tr");rowCell(t,r.label,num(r.lots)+" completed lots");t.append(el("td",num(r.sold)+" / "+num(r.units)),el("td",num(r.expired)),el("td",money(r.settled_contribution_paise),signed(r.settled_contribution_paise)),el("td",money(r.expired_cost_paise)),el("td",money(r.realized_paise),signed(r.realized_paise)));body.append(t)}
  text("forecast-expected",money(m.expected_contribution_paise));text("forecast-actual",money(m.actual_contribution_paise));$("forecast-actual").className=signed(m.actual_contribution_paise);text("forecast-support",m.mature_modeled_lots?num(m.mature_modeled_lots)+" completed modeled lots. Expected numbers use original simulated scenarios.":"Only completed modeled purchases with past travel dates can be compared.");
}catch(e){if(seq===performanceSeq){$("performance-evidence").hidden=true;text("performance-status","Unable to verify results: "+e.message)}}}
async function loadValidationReference(){
  const body=$("validation-rows");body.replaceChildren();text("validation-note","Verifying reference evidence…");text("validation-stress","");
  try{const d=await api("/validation");if(d.commercial_validated!==false||d.execution_authorized!==false)throw Error("Unexpected reference status");
    text("validation-note","Independent "+money(d.budget_paise)+" budget per strategy and horizon · "+num(d.cohorts)+" service-date cohorts · "+d.service_start+" to "+d.service_end+". Frozen synthetic contribution, not real TBO profit. Do not add horizons.");
    for(const h of ["yearly","quarterly","monthly","weekly"]){const r=el("tr");r.append(el("td",h));for(const mode of ["buy_none","seasonal_greedy","simulation","history_ml"]){const v=d.horizons[h][mode].contribution_paise;r.append(el("td",money(v),signed(v)))}body.append(r)}
    const base=d.horizons.weekly.simulation;
    text("validation-stress","Weekly simulator: "+money(base.contribution_paise)+" baseline; "+money(base.stress_fixed_trades_contribution_paise)+" under the fixed-trade 20% demand / 15% price stress. No model is universally superior. Reference is for the original H6 model.");
  }catch(e){text("validation-note","Reference unavailable: "+e.message)}
}
$("validation-reference").addEventListener("toggle",()=>{if($("validation-reference").open)loadValidationReference()});
$("refresh-performance").addEventListener("click",()=>loadPerformance());
async function init(){try{await refreshSummary();showPage(location.hash.slice(1)||"home")}catch(e){$("load-error").hidden=false;text("load-error","Unable to load workspace: "+e.message);document.querySelectorAll(".requires-planner").forEach(b=>b.disabled=true)}}
init();
