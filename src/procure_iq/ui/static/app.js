"use strict";
const $ = id => document.getElementById(id);
const state = {status:null, plan:null, page:"planner", offset:0, limit:12, oppSeq:0,
  forecastSeq:0, replaySeq:0, eventSeq:0, eventWatch:null, liveSeq:0, liveOffset:0, liveLimit:25, replay:null, replayTimer:null, planBusy:false, currency:"USD"};
const titles = {planner:"Portfolio planner", opportunities:"Opportunities", events:"Event intelligence", live:"Live market signals", replay:"Market replay", sources:"Data & evidence"};
const number = (v, digits=0) => v===null || v===undefined || v==="" ? "—" : Number(v).toLocaleString("en-US",{maximumFractionDigits:digits,minimumFractionDigits:digits});
const money = v => v===null || v===undefined || v==="" ? "—" : Number(v).toLocaleString("en-US",{style:"currency",currency:state.currency,maximumFractionDigits:2,minimumFractionDigits:2});
const compactMoney = v => Number(v).toLocaleString("en-US",{style:"currency",currency:state.currency,notation:"compact",maximumFractionDigits:1});
const percent = v => v===null || v===undefined || v==="" ? "—" : (Number(v)*100).toFixed(1)+"%";
const short = v => v ? v.slice(0,12) : "—";
const cap = v => v ? v[0].toUpperCase()+v.slice(1) : "—";
const day = v => v ? String(v).slice(0,10) : "—";
const human = v => String(v ?? "—").replaceAll("_"," ");
const node=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=String(text);return e;};
const clear=e=>e.replaceChildren();
const set=(id,text)=>$(id).textContent=String(text);
const show=(id,visible=true)=>$(id).classList.toggle("hidden",!visible);
const cell=(tr,content,cls="")=>{const td=node("td",cls);if(content instanceof Node)td.append(content);else td.textContent=String(content??"—");tr.append(td);return td;};
function stacked(a,b){const e=node("div");e.append(node("strong","",a),node("small","",b));return e;}
function button(text,fn){const e=node("button","table-link",text);e.type="button";e.addEventListener("click",fn);return e;}
function pill(text,kind="neutral"){return node("span","pill "+kind,text);}
function metrics(id,items){const target=$(id);clear(target);for(const [label,value,note,kind] of items){const e=node("div","metric");e.append(node("div","metric-label",label),node("div","metric-value "+(kind||""),value),node("div","metric-note",note||""));target.append(e);}}
function pairRows(id,items){const target=$(id);clear(target);for(const [label,value] of items){const e=node("div","risk-row");e.append(node("span","",label),node("strong","",value));target.append(e);}}
function options(id,items,selection){const e=$(id);clear(e);for(const item of items){const opt=node("option","",item.label??item.value);opt.value=item.value;opt.disabled=!!item.disabled;e.append(opt);}if(selection!==undefined&&items.some(x=>x.value===selection))e.value=selection;}
function emptyRow(tbody,span,message){const tr=node("tr"),td=node("td","empty",message);td.colSpan=span;tr.append(td);tbody.append(tr);}
async function api(path,opts){const response=await fetch("/api/v1"+path,{...opts,headers:{"Accept":"application/json",...(opts?.headers||{})}});
  let payload;try{payload=await response.json();}catch{throw Error("Unexpected server response ("+response.status+").");}
  if(!response.ok){const detail=payload.detail;throw Error(typeof detail==="string"?detail:Array.isArray(detail)?detail.map(x=>x.msg).join("; "):"API request failed ("+response.status+").");}return payload;
}
function selectPage(name){
  if(!titles[name])name="planner";state.page=name;
  for(const nav of document.querySelectorAll(".nav-button")){const active=nav.dataset.page===name;nav.classList.toggle("active",active);nav.setAttribute("aria-current",active?"page":"false");}
  for(const page of document.querySelectorAll(".page"))page.classList.toggle("hidden",page.id!=="page-"+name);
  set("breadcrumb",titles[name]);if(name!=="replay")stopReplay();
  if(name==="opportunities"&&state.status?.ranking.available)loadOpportunities();
  if(name==="events"&&state.status)loadEvents();
  if(name==="live")loadLive();
  if(name==="replay"){if(state.replay)renderReplayDay();else if($("scenario").value)loadReplay();}
  if(name==="sources"&&state.status)renderSources();
}
function globalError(message){set("global-error",message);show("global-error",!!message);}
function planMessage(text,error=false){set("plan-message",text);$("plan-message").classList.toggle("error-text",error);}
function setReady(busy){$("generate").disabled=busy||!state.status?.planner_available||state.status?.can_generate===false;$("load-plan").disabled=busy;$("plan-cutoff").disabled=!state.status?.planner_available||busy;$("profile").disabled=busy;$("budget").disabled=busy;state.planBusy=busy;}
function checkPolicy(){const budget=Number($("budget").value),p=state.status?.profiles[$("profile").value];set("policy-limit",p&&Number.isFinite(budget)?p+"% modeled limit · "+money(budget*Number(p)/100):"Risk target —");}
function addSaved(run){if(run!=="default"&&state.status&&!state.status.saved_runs.includes(run))state.status.saved_runs.unshift(run);const sel=$("saved-plan");if(![...sel.options].some(o=>o.value===run)){const opt=node("option","",short(run));opt.value=run;sel.append(opt);}sel.value=run;}
async function loadStatus(initial=false){
  globalError("");
  try{
    const s=await api("/status");state.status=s;set("access-role",s.role==="viewer"?"Viewer · read only":s.role==="planner"?"Planner · authenticated":"Local mode");state.currency=s.currency;set("budget-currency",s.currency);
    $("connection").className="pill "+(s.planner_available?"green":"amber");set("connection",s.planner_available?"Artifacts ready":"Artifacts missing");
    const cutoffs=s.ranking.cutoffs.map(value=>({value,label:value}));
    options("plan-cutoff",cutoffs,$("plan-cutoff").value);
    options("opp-cutoff",cutoffs,$("opp-cutoff").value);
    options("event-cutoff",cutoffs,$("event-cutoff").value);
    options("event-city",[{value:"",label:"All cities"},...s.ranking.cities.map(value=>({value,label:value}))],$("event-city").value);
    options("opp-city",[{value:"",label:"All cities"},...s.ranking.cities.map(value=>({value,label:value}))],$("opp-city").value);
    options("scenario",s.replays.map(r=>({value:r.id,label:r.label+(r.present?"":" · not generated"),disabled:!r.present})),$("scenario").value);
    if(!$("scenario").selectedOptions[0]||$("scenario").selectedOptions[0].disabled){const first=s.replays.find(r=>r.present);$("scenario").value=first?.id||"";}
    options("saved-plan",[{value:"default",label:s.default_plan_present?"Original Phase 7 draft":"Original draft · not generated",disabled:!s.default_plan_present},
      ...s.saved_runs.map(value=>({value,label:"Saved "+short(value)}))],state.plan?.run_id);
    if(!state.plan&& !s.default_plan_present&&s.saved_runs.length)$("saved-plan").value=s.saved_runs[0];
    if(initial)$("budget").value=s.default_budget;
    checkPolicy();setReady(false);renderSources();
    if(!s.planner_available){planMessage(s.ranking.message||"Planning configuration or currency mismatch.",true);globalError(s.ranking.available?"Review the local planning settings and currency.":"Generate the Phase 5 ranking before planning. Sources are checked, not replaced with demo values.");}
    else if(initial&&s.default_plan_present){await loadPlan("default");}
    else if(initial&&s.saved_runs.length){await loadPlan(s.saved_runs[0]);}
    else if(!state.plan){planMessage("Choose inputs, then generate a verified proposal.");}
    else{planMessage("Source availability refreshed.");}
    if(state.page==="opportunities"&&s.ranking.available)loadOpportunities();
    if(state.page==="events")loadEvents();
    if(state.page==="replay"&&$("scenario").value&&!state.replay)loadReplay();
  }catch(e){$("connection").className="pill red";set("connection","Unavailable");globalError(e.message);planMessage("Unable to connect to the local API.",true);setReady(false);}
}
async function loadPlan(run){
  if(state.planBusy)return;
  if(!run)return planMessage("Select an available saved plan.",true);
  setReady(true);planMessage("Verifying saved plan and playbook…");
  try{const data=await api("/plans/"+encodeURIComponent(run));renderPlan(data);planMessage("Source plan and playbook reconciled.");addSaved(run);}
  catch(e){planMessage(e.message,true);show("plan-empty",!state.plan);}
  finally{setReady(false);}
}
async function generatePlan(event){
  event.preventDefault();if(state.planBusy||state.status?.can_generate===false)return;
  const request={budget:$("budget").value,risk_profile:$("profile").value,as_of:$("plan-cutoff").value};
  setReady(true);planMessage("Running integer optimization and verifying the new playbook…");$("generate").textContent="Optimizing…";
  try{const result=await api("/plans",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(request)});renderPlan(result);addSaved(result.run_id);planMessage("Verified simulation plan saved.");}
  catch(e){planMessage(e.message,true);}
  finally{setReady(false);$("generate").textContent="Generate plan ↗";}
}
function renderPlan(r){
  state.plan=r;const p=r.playbook;state.currency=p.currency;
  $("budget").value=p.budget;$("profile").value=p.risk_profile;$("plan-cutoff").value=day(p.observed_at);checkPolicy();
  show("plan-empty",false);show("plan-results");set("plan-context",day(p.observed_at)+" UTC · "+cap(p.risk_profile)+" · "+money(p.budget)+" budget");
  set("plan-id","Plan "+short(r.plan_id));$("download").href=r.download_url;$("download").classList.remove("disabled");$("download").setAttribute("aria-disabled","false");
  metrics("plan-metrics",[
    ["Budget",money(p.budget),"Original capital ceiling"],
    ["Capital committed",money(p.capital_used),money(p.unspent_capital)+" unspent"],
    ["Expected contribution",money(p.expected_incremental_profit),"Scenario-weighted, not realized",Number(p.expected_incremental_profit)>=0?"positive":"negative"],
    ["Modeled CVaR",money(p.risk.modeled_cvar_loss),"Target "+money(p.risk.stop_loss_target)]
  ]);
  const hotel=Number(p.capital_by_type.hotel||0),flight=Number(p.capital_by_type.flight||0),total=hotel+flight,budget=Number(p.budget);
  const flightShare=total?flight/total*100:0;
  $("allocation-donut").style.background=total?"conic-gradient(#139988 0% "+flightShare+"%, #7294b4 "+flightShare+"% 100%)":"#e6edf0";
  set("allocation-total",compactMoney(total));set("position-count",p.positions.length+" positions");
  clear($("allocation-legend"));for(const [label,value,color] of [["Flight seats",flight,"teal"],["Hotel rooms",hotel,"blue"],["Unspent budget",p.unspent_capital,"gray"]]){
    const row=node("div","legend-item"),span=node("span");span.append(node("i","swatch "+color),document.createTextNode(label));row.append(span,node("strong","",money(value)));$("allocation-legend").append(row);}
  const utilization=budget?total/budget:0;
  set("allocation-share",percent(utilization));$("allocation-bar").style.width=Math.min(100,utilization*100)+"%";
  const risk=p.risk,ratio=Number(risk.stop_loss_target)?Number(risk.modeled_cvar_loss)/Number(risk.stop_loss_target):0;
  clear($("risk-value"));$("risk-value").append(document.createTextNode(money(risk.modeled_cvar_loss)+" "),node("small","","/ "+money(risk.stop_loss_target)));
  set("risk-ratio",percent(ratio));$("risk-bar").style.width=Math.min(100,ratio*100)+"%";
  pairRows("risk-rows",[["Worst modeled regime",money(risk.worst_regime_profit)],["Headroom",money(risk.modeled_headroom)],["Greedy expected contribution",money(r.greedy_expected_incremental_profit)],["Solver",human(r.solver_status)]]);
  const pe=r.explanation;
  clear($("plan-constraints"));
  if(pe){
    pairRows("plan-objective",[["Expected incremental contribution",money(pe.expected_profit)],["Modeled risk penalty",money(pe.risk_penalty)],["Risk-adjusted objective",money(pe.objective)]]);
    for(const v of pe.constraints){const tr=node("tr"),fmt=v.unit==="count"?number:money;cell(tr,v.name);cell(tr,fmt(v.used),"num");cell(tr,fmt(v.limit),"num");cell(tr,fmt(v.headroom),"num");$("plan-constraints").append(tr);}
  }else{clear($("plan-objective"));emptyRow($("plan-constraints"),4,"Allocation explanation unavailable.");}
  const pos=$("positions");clear(pos);
  if(!p.positions.length)emptyRow(pos,7,"No pre-buy inventory selected under these inputs.");
  for(const item of p.positions){
    const row=node("tr");cell(row,stacked(item.product_id,item.product_type==="flight"?item.route: item.city+" · "+item.rate_plan));
    cell(row,item.service_date);cell(row,number(item.proposed_units),"num");cell(row,money(item.committed_capital),"num");cell(row,money(item.expected_incremental_profit),"num positive");cell(row,money(item.acquisition_price_ceiling),"num");cell(row,button("Review ›",()=>renderPosition(item)));pos.append(row);
  }
  show("position-detail",false);clear($("inquiry-rows"));
  if(!p.hotel_alternatives.length)emptyRow($("inquiry-rows"),5,"No qualifying non-binding hotel inquiries.");
  for(const h of p.hotel_alternatives){const tr=node("tr");cell(tr,stacked(h.product_id,h.rate_plan));cell(tr,h.city);cell(tr,h.service_date);cell(tr,number(h.indicative_request_units),"num");cell(tr,h.modes_to_inquire_about.map(human).join(", "));$("inquiry-rows").append(tr);}
}
function renderPosition(p){
  const d=$("position-detail");clear(d);d.append(node("h3","",p.product_id+" · "+p.service_date));
  d.append(node("p","", "Review before "+(p.buy_by?p.buy_by.replace("T"," ").replace("Z"," UTC"):"no remaining review window")+" · modeled sell-through "+percent(p.expected_sell_through)+" · standalone ceiling "+money(p.acquisition_price_ceiling)));
  const ul=node("ul");for(const v of p.reason_top_drivers)ul.append(node("li","",v));for(const r of p.exit_triggers)ul.append(node("li","",human(r.code)+": "+r.explanation));
  d.append(ul);show("position-detail");d.scrollIntoView({block:"nearest"});
}
async function loadOpportunities(){
  const cutoff=$("opp-cutoff").value;if(!cutoff)return;
  const seq=++state.oppSeq;++state.forecastSeq;show("forecast-panel",false);
  clear($("opp-rows"));emptyRow($("opp-rows"),8,"Loading verified opportunities…");set("opp-message","Loading…");$("prev").disabled=true;$("next").disabled=true;
  const params=new URLSearchParams({as_of:cutoff,product_type:$("opp-type").value,city:$("opp-city").value,disposition:$("opp-status").value,offset:state.offset,limit:state.limit});
  try{const data=await api("/opportunities?"+params);if(seq!==state.oppSeq)return;
    set("opportunity-profile","Recorded "+cap(data.ranking_profile)+" screening");set("opp-message",number(data.total)+" matching rows · "+data.as_of);
    set("page-number",Math.floor(data.offset/data.limit)+1+" / "+Math.max(1,Math.ceil(data.total/data.limit)));$("prev").disabled=data.offset===0;$("next").disabled=data.offset+data.limit>=data.total;
    clear($("opp-rows"));if(!data.rows.length)emptyRow($("opp-rows"),8,"No opportunities match your filters.");
    for(const r of data.rows){const tr=node("tr");cell(tr,r.rank??"—");cell(tr,stacked(r.product_id,r.product_type==="flight"?r.route:r.city+" · "+r.rate_plan));cell(tr,r.service_date);cell(tr,number(r.evaluated_units),"num");cell(tr,money(r.expected_incremental_profit),"num");cell(tr,percent(r.expected_incremental_roi),"num");cell(tr,pill(r.qualified?"Review":"Screened out",r.qualified?"green":"neutral"));cell(tr,button("Forecast ›",()=>loadForecast(r.row_id)));$("opp-rows").append(tr);}
    if(data.rows.length&&state.page==="opportunities")loadForecast(data.rows[0].row_id,false);
  }catch(e){if(seq!==state.oppSeq)return;clear($("opp-rows"));emptyRow($("opp-rows"),8,e.message);set("opp-message","Unable to load opportunities.");}
}
function quantileBars(id,values,formatter){
  const target=$(id);clear(target);const max=Math.max(...values.map(Number),0.01);
  ["P10","P50","P90"].forEach((label,i)=>{const row=node("div","quantile-row"+(i===1?" median":""));const track=node("div","quantile-track"),bar=node("div");bar.style.width=Math.max(0,Number(values[i])/max*100)+"%";track.append(bar);row.append(node("span","",label),track,node("strong","",formatter(values[i])));target.append(row);});
}
async function loadForecast(id,scroll=true){
  const seq=++state.forecastSeq;show("forecast-panel",false);
  try{const f=await api("/forecasts?"+new URLSearchParams({row_id:id}));if(seq!==state.forecastSeq)return;
    const r=f.selected;set("forecast-title",r.product_id+" · "+r.city);set("forecast-description",r.service_date+" service · "+r.lead_days+"-day lead · observed "+day(r.observed_at)+" UTC · "+r.known_event_count+" known synthetic events");set("forecast-cancel","Cancellation "+percent(r.cancellation_share));
    quantileBars("demand-bars",[r.demand_p10,r.demand_p50,r.demand_p90],v=>number(v,1));quantileBars("price-bars",[r.price_p10,r.price_p50,r.price_p90],money);
    set("forecast-reasons",r.qualified?"Qualified for minimum-lot review. Modeled loss weight "+percent(r.loss_weight)+". Qualification is not a portfolio allocation.":"Screening reasons: "+human(r.reasons));
    const body=$("forecast-history");clear(body);
    for(const h of f.history){const tr=node("tr");cell(tr,day(h.observed_at));cell(tr,h.lead_days);cell(tr,[h.demand_p10,h.demand_p50,h.demand_p90].map(v=>number(v,1)).join(" / "),"num");cell(tr,[h.price_p10,h.price_p50,h.price_p90].map(money).join(" / "),"num");body.append(tr);}
    show("forecast-panel");if(scroll)$("forecast-panel").scrollIntoView({block:"nearest"});
    await loadExplanation(id,seq);
  }catch(e){if(seq!==state.forecastSeq)return;set("opp-message",e.message);}
}
async function loadExplanation(id,seq){
  set("explain-message","Reading recorded screening gates…");
  set("explain-attribution-status","");
  for(const key of ["explain-gates","explain-attributions","explain-sensitivity"])clear($(key));
  try{
    const x=await api("/explanations/opportunity?"+new URLSearchParams({row_id:id}));
    if(seq!==state.forecastSeq)return;
    set("explain-message",x.qualified?"Qualified for review; rank "+x.rank+" at this cutoff (risk-adjusted ROI, then profit).":"Screened out: "+x.reasons.map(human).join(", "));
    const fmt=(value,unit)=>value==null?"Not evaluated":unit==="fraction"?percent(value):unit==="currency"?money(value):number(value);
    for(const g of x.gates){const tr=node("tr");cell(tr,g.metric);cell(tr,fmt(g.actual,g.unit),"num");cell(tr,g.operator+" "+fmt(g.threshold,g.unit),"num");cell(tr,pill(human(g.status),g.status==="passed"?"green":g.status==="failed"?"amber":"neutral"));$("explain-gates").append(tr);}
    if(x.attribution){
      const a=x.attribution.outputs, keys=["demand_p50","price_p50","cancellation_share"];
      const formatters=[v=>number(v,3),v=>money(v),v=>number(Number(v)*100,3)+" pp"];
      const line=(label,values)=>{const tr=node("tr"),level=label==="Reference baseline"||label==="Explained prediction";cell(tr,label);values.forEach((v,i)=>cell(tr,(!level&&Number(v)>0?"+":"")+(level&&i===2?percent(v):formatters[i](v)),"num"));$("explain-attributions").append(tr);};
      line("Reference baseline",keys.map(k=>a[k].baseline));
      for(const g of Object.keys(a.demand_p50.contributions))line(human(g),keys.map(k=>a[k].contributions[g]));
      line("Explained prediction",keys.map(k=>a[k].prediction));
      set("explain-attribution-status","Exact group attribution for four training references of the same product type and lead. Not causal; current live signals are excluded.");
    }else{
      set("explain-attribution-status","No saved model attribution for this row. Generate it offline with build-explanations --row-id and --trust-local-artifact.");
      emptyRow($("explain-attributions"),4,"No model attribution generated.");
    }
    for(const v of x.sensitivity){const tr=node("tr");cell(tr,v.scenario);cell(tr,number(v.addressable_units),"num");cell(tr,money(v.sale_quote),"num");cell(tr,money(v.incremental_profit),"num");$("explain-sensitivity").append(tr);}
    if(!x.sensitivity.length)emptyRow($("explain-sensitivity"),4,"Infeasible minimum lot; economics not evaluated.");
  }catch(e){if(seq===state.forecastSeq)set("explain-message",e.message);}
}
async function loadEvents(){
  const seq=++state.eventSeq;state.eventWatch=null;show("event-results",false);show("event-detail",false);show("event-message");
  if(!state.status?.event_scout_present){set("event-message","No event artifact. Run procure-iq scout-events, then refresh sources.");return;}
  const cutoff=$("event-cutoff").value;if(!cutoff){set("event-message","No available cutoff.");return;}
  set("event-message","Verifying event watchlist against the world and ranking…");
  try{const data=await api("/events?"+new URLSearchParams({as_of:cutoff}));
    if(seq!==state.eventSeq)return;state.eventWatch=data;state.currency=data.currency;
    set("scout-id","Scout "+short(data.scout_id));show("event-message",false);show("event-results");
    metrics("event-metrics",[
      ["Visible events",number(data.events.length),"Known by "+data.as_of+" UTC"],
      ["Disruption reviews",number(data.events.filter(e=>e.priority==="disruption_review").length),"Synthetic scenario flags"],
      ["Overlapping rows",number(data.unique_affected_rows),number(data.candidate_count)+" total cutoff candidates"],
      ["Qualified overlap",number(data.unique_qualified_rows),"Distinct ranked rows, before filters"]]);
    renderEvents();
  }catch(e){if(seq===state.eventSeq)set("event-message",e.message);}
}
function renderEvents(){
  const data=state.eventWatch;if(!data)return;
  const city=$("event-city").value,priority=$("event-priority").value;
  const events=data.events.filter(e=>(!city||e.city===city)&&(!priority||e.priority===priority));
  set("event-context",events.length+" matching announcements · "+data.lookahead_days+"-day watch horizon · counts are per cutoff");
  const body=$("event-rows");clear(body);show("event-detail",false);
  if(!events.length)emptyRow(body,7,"No visible announcements match this cutoff and filter.");
  for(const e of events){const tr=node("tr");
    cell(tr,stacked(e.title,e.city+" · "+human(e.provenance)));cell(tr,e.starts+" – "+e.ends);
    cell(tr,day(e.known_at)+(e.known_at.slice(11,16)!=="00:00"?" "+e.known_at.slice(11,16):""));
    cell(tr,pill(human(e.priority),e.priority==="disruption_review"?"red":e.priority==="unverified_notice"?"amber":"neutral"));
    cell(tr,number(e.affected_rows),"num");cell(tr,number(e.qualified_rows),"num");
    cell(tr,button("Inspect ›",()=>renderEventDetail(e)));body.append(tr);
  }
  if(events.length)renderEventDetail(events[0]);
}
function renderEventDetail(e){
  show("event-detail");set("event-title",e.title+" · "+e.city);
  set("event-provenance",e.provenance==="synthetic"?"Simulated event catalogue · not actual news":"Operator assertion · source not independently verified");
  set("event-review",human(e.priority));
  const mult=v=>v===null?"Not available":number(v,2)+"×";
  pairRows("event-facts",[
    ["Announcement available at",e.known_at],["Published at",e.published_at||"Not separately recorded"],
    ["Scenario demand multiplier",mult(e.demand_multiplier)],["Scenario price multiplier",mult(e.price_multiplier)],
    ["Matched hotel / flight rows",e.hotel_rows+" / "+e.flight_rows],["Confidence","Not estimated"],
    ["Source",e.source_url||"Phase 1 synthetic events.csv.gz"]]);
  set("event-reason",e.reason+" Forecasts are unchanged.");
  const body=$("event-matches");clear(body);
  if(!e.preview.length)emptyRow(body,6,"No matching ranking rows at this cutoff. Watchlist only.");
  for(const r of e.preview){const tr=node("tr");cell(tr,stacked(r.product_id,r.product_type));cell(tr,r.service_date);cell(tr,r.rank??"—");
    cell(tr,number(r.demand_p50,1),"num");cell(tr,money(r.price_p50),"num");
    cell(tr,pill(r.qualified?"Review":"Screened out",r.qualified?"green":"neutral"));body.append(tr);}
}
const utcLabel=v=>v?String(v).replace("T"," ").slice(0,16)+" UTC":"—";
const providerLabel=v=>v==="weather"?"Open-Meteo":"PredictHQ";
async function loadLive(){
  const seq=++state.liveSeq;
  show("live-results",false);set("live-message","Reading verified stored provider snapshots…");
  try{
    const data=await api("/live-events?"+new URLSearchParams({city:$("live-city").value,
      provider:$("live-provider").value,offset:state.liveOffset,limit:state.liveLimit}));
    if(seq!==state.liveSeq)return;
    options("live-city",[{value:"",label:"All markets"},...data.cities.map(value=>({value,label:value}))],$("live-city").value);
    const ready=data.providers.filter(p=>p.snapshot_at&&!p.stale&&p.snapshot_status==="ok").length;
    const incomplete=data.providers.filter(p=>p.last_attempt_status!=="ok"||p.stale).length;
    set("live-message",data.status==="not_initialized"?"No live feed yet. Start the optional worker with procure-iq serve-live --weather-mode demo (non-commercial).":data.status==="no_successful_snapshot"?"No successful snapshot for this selection. Check credentials, provider subscription, and connectivity.":"Stored provider data · "+utcLabel(data.generated_at)+". Review coverage and freshness before use.");
    metrics("live-metrics",[
      ["Upcoming records",number(data.total),"Matching selected markets/providers"],
      ["Fresh complete polls",number(ready),data.providers.length+" provider/market scopes"],
      ["Unavailable / incomplete / stale",number(incomplete),"Check coverage and latest errors"]]);
    set("live-upcoming","Provider assertions and weather predictions; not order recommendations.");
    set("live-page",(data.total?Math.min(data.offset+1,data.total):0)+"–"+Math.min(data.offset+data.limit,data.total)+" / "+data.total);
    $("live-prev").disabled=data.offset===0;$("live-next").disabled=data.offset+data.limit>=data.total;
    const body=$("live-rows");clear(body);
    if(!data.records.length)emptyRow(body,5,"No upcoming stored records for this selection.");
    for(const r of data.records){const tr=node("tr");
      cell(tr,stacked(r.title,r.city+" · "+providerLabel(r.provider)+" · "+human(r.category)));
      cell(tr,r.starts+(r.ends!==r.starts?" – "+r.ends:""));
      const context=r.provider==="weather"?"Rain "+number(r.precipitation_mm,1)+" mm · gust "+number(r.gust_kmh,1)+" km/h · WMO "+r.weather_code:"Local rank "+number(r.provider_rank)+" · provider attendance estimate "+number(r.estimated_attendance);
      cell(tr,context);
      cell(tr,stacked(human(r.priority)+(r.stale?" · stale":"")+(r.batch_status==="partial"?" · partial":""),r.reason));
      cell(tr,stacked(utcLabel(r.retrieved_at),"First seen "+utcLabel(r.first_seen_at)));body.append(tr);
    }
    const statuses=$("live-status-rows");clear(statuses);
    for(const p of data.providers){const tr=node("tr");cell(tr,stacked(p.city,providerLabel(p.provider)+(p.weather_mode?" · "+p.weather_mode:"")));
      cell(tr,stacked(human(p.last_attempt_status),p.last_error||utcLabel(p.last_attempt_at)));
      cell(tr,utcLabel(p.snapshot_at));cell(tr,number(p.snapshot_records));
      cell(tr,pill(!p.snapshot_at?"No data":p.stale?"Stale":p.snapshot_status==="partial"?"Partial":"Fresh",p.snapshot_at&&!p.stale&&p.snapshot_status==="ok"?"green":"amber"));
      statuses.append(tr);}
    show("live-results");
  }catch(e){if(seq===state.liveSeq)set("live-message",e.message);}
}
function stopReplay(){if(state.replayTimer!==null){clearInterval(state.replayTimer);state.replayTimer=null;}$("play").textContent="▶ Play";}
async function loadReplay(){
  stopReplay();const scenario=$("scenario").value;if(!scenario)return;
  const seq=++state.replaySeq;state.replay=null;show("replay-results",false);show("replay-message");set("replay-message","Reconstructing the saved decision journal and validating source artifacts…");
  try{const data=await api("/replays/"+encodeURIComponent(scenario));if(seq!==state.replaySeq)return;state.replay=data;renderReplay(data);}
  catch(e){if(seq!==state.replaySeq)return;set("replay-message",e.message);}
}
function renderReplay(r){
  const s=r.summary;set("replay-context",money(s.budget)+" · "+human(s.policy).toUpperCase()+" · "+s.days+" days");set("replay-id","Replay "+short(r.replay_id));
  metrics("replay-metrics",[["Incremental P&L",money(s.incremental_profit),"Realized synthetic contribution",Number(s.incremental_profit)>=0?"positive":"negative"],
    ["Peak capital",money(s.peak_committed_capital),money(s.budget)+" starting budget"],["Sell-through",percent(s.sell_through),s.units_sold+" of "+s.units_purchased+" units"],["Stop-loss",s.freeze_day?"Frozen":"Not triggered",s.freeze_day?"Latched "+s.freeze_day:"Target "+money(s.stop_loss_target),s.freeze_day?"negative":"positive"]]);
  const freeze=$("freeze-banner");freeze.className="notification "+(s.freeze_day?"error":"good");
  const event=r.events.find(e=>e.type==="stop_loss_freeze");
  freeze.textContent=event?"Risk freeze on "+event.day+": projected CVaR "+money(event.projected_cvar)+" vs target "+money(event.stop_loss_target)+". New commitments blocked; held inventory settles. A freeze is not a loss cap.":"No simulated freeze was triggered in this run. All holdings are settled; the modeled risk limit is not a loss guarantee.";
  const body=$("trades");clear(body);if(!r.trades.length)emptyRow(body,6,"No virtual purchases.");
  for(const t of r.trades){const tr=node("tr");cell(tr,stacked(t.product_id,t.product_type+" · "+t.city));cell(tr,t.acquired_on);cell(tr,t.service_date);cell(tr,t.sold_units+" / "+t.units,"num");cell(tr,money(t.capital),"num");cell(tr,money(t.incremental_profit),"num "+(Number(t.incremental_profit)<0?"negative":"positive"));body.append(tr);}
  $("replay-slider").max=String(r.daily.length-1);$("replay-slider").value=String(r.daily.length-1);
  show("replay-message",false);show("replay-results");renderReplayDay();
}
function chart(canvas,series,labels,index,formatter){
  const w=canvas.clientWidth,h=canvas.clientHeight;if(!w||!h||!labels.length)return;
  const dpr=Math.min(window.devicePixelRatio||1,2);canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);
  const ctx=canvas.getContext("2d");ctx.scale(dpr,dpr);const all=series.flatMap(s=>s.values.map(Number)).filter(Number.isFinite);
  let low=Math.min(0,...all),high=Math.max(0,...all);if(high===low)high=1;
  const left=w<400?59:77,right=14,top=12,bottom=29,plotW=Math.max(1,w-left-right),plotH=Math.max(1,h-top-bottom);
  const x=i=>left+(labels.length===1?plotW/2:i/(labels.length-1)*plotW),y=v=>top+(high-v)/(high-low)*plotH;
  ctx.font="11px Segoe UI, sans-serif";ctx.textBaseline="middle";ctx.textAlign="right";
  for(let i=0;i<=4;i++){const value=low+(high-low)*i/4,yy=y(value);ctx.strokeStyle="#e3eaee";ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(left,yy);ctx.lineTo(w-right,yy);ctx.stroke();ctx.fillStyle="#637c8d";ctx.fillText(formatter(value),left-7,yy);}
  const ticks=Math.min(w<420?3:5,labels.length);
  ctx.textBaseline="top";ctx.textAlign="center";ctx.fillStyle="#637c8d";
  for(let i=0;i<ticks;i++){const k=ticks===1?0:Math.round(i*(labels.length-1)/(ticks-1));ctx.fillText(labels[k].slice(5),x(k),h-bottom+8);}
  for(const s of series){ctx.strokeStyle=s.color;ctx.lineWidth=2.4;ctx.setLineDash(s.dash||[]);ctx.beginPath();s.values.forEach((v,i)=>i?ctx.lineTo(x(i),y(Number(v))):ctx.moveTo(x(i),y(Number(v))));ctx.stroke();ctx.setLineDash([]);}
  ctx.strokeStyle="#718d9d";ctx.setLineDash([3,4]);ctx.beginPath();ctx.moveTo(x(index),top);ctx.lineTo(x(index),h-bottom);ctx.stroke();ctx.setLineDash([]);
  for(const s of series){ctx.fillStyle=s.color;ctx.beginPath();ctx.arc(x(index),y(Number(s.values[index])),4,0,Math.PI*2);ctx.fill();ctx.strokeStyle="white";ctx.lineWidth=1.5;ctx.stroke();}
}
function renderReplayDay(){
  const r=state.replay;if(!r||state.page!=="replay")return;const idx=Number($("replay-slider").value);const d=r.daily[idx];if(!d)return;
  set("replay-date",d.day+" UTC");set("scrub-label","Day "+(idx+1)+" / "+r.daily.length);set("day-status",d.frozen==="True"?"New commitments frozen":human(d.solver_status));
  pairRows("day-metrics",[["Cash available",money(d.cash_available)],["Committed capital",money(d.capital_committed)],["Active positions",d.active_positions],["New purchases / matured",d.buys+" / "+d.matured],["Cumulative P&L",money(d.cumulative_incremental_profit)],["Modeled CVaR",money(d.post_commit_cvar)],["Oldest held mark",d.max_mark_age_days+" days"]]);
  const events=$("day-events");clear(events);const matching=r.events.filter(e=>e.day===d.day);
  if(!matching.length)events.append(node("div","event-line","No journal events on this date."));
  for(const e of matching){const line=node("div","event-line");line.append(node("strong","",human(e.type)),document.createTextNode(" · "+(e.row_id||e.action||"scenario update")+(e.incremental_profit!==undefined?" · "+money(e.incremental_profit):"")));events.append(line);}
  const dates=r.daily.map(x=>x.day);
  chart($("pnl-chart"),[{values:r.daily.map(x=>x.cumulative_incremental_profit),color:Number(r.summary.incremental_profit)<0?"#af3941":"#087c78"}],dates,idx,compactMoney);
  chart($("risk-chart"),[{values:r.daily.map(x=>x.post_commit_cvar),color:"#af3941"},{values:r.daily.map(x=>x.stop_loss_target),color:"#b37815",dash:[6,4]}],dates,idx,compactMoney);
}
function playReplay(){
  if(!state.replay)return;if(state.replayTimer!==null){stopReplay();return;}
  const slider=$("replay-slider");if(Number(slider.value)>=Number(slider.max))slider.value="0";
  $("play").textContent="Ⅱ Pause";renderReplayDay();
  state.replayTimer=setInterval(()=>{if(Number(slider.value)>=Number(slider.max)){stopReplay();return;}slider.value=String(Number(slider.value)+1);renderReplayDay();},180);
}
function renderSources(){
  const s=state.status;if(!s)return;const r=s.ranking;
  metrics("source-metrics",[["Forecast rows",number(r.candidates),"Verified ranking cohort"],["Decision cutoffs",number(r.cutoffs.length),"Held-out UTC checkpoints"],["Qualified rows",number(r.qualified),"Recorded minimum-lot screens"]]);
  const list=$("source-list");clear(list);
  function entry(title,detail,tag,kind){const e=node("div","source-entry");const left=node("div");left.append(node("strong","",title),node("small","",detail));e.append(left,pill(tag,kind));list.append(e);}
  entry("Phase 5 opportunity ranking",r.ranking_id||r.message,r.available?"Verified":"Missing / invalid",r.available?"green":"amber");
  entry("Phase 10 event scout","Point-in-time semantic verification occurs when opened.",s.event_scout_present?"Present":"Not generated",s.event_scout_present?"neutral":"amber");
  entry("Phase 10.1 live feed","Separate provider snapshots; read-only verification occurs in Live signals.",s.live_feed_present?"Present":"Not fetched",s.live_feed_present?"neutral":"amber");
  entry("Phase 7 default playbook","Source reconciliation occurs when opened.",s.default_plan_present?"Present":"Not generated",s.default_plan_present?"neutral":"amber");
  entry("Dashboard-generated plans","Persisted in this local workspace",s.saved_runs.length+" saved","neutral");
  for(const rpl of s.replays)entry(rpl.label+" replay","Full ledger reconstruction occurs when opened.",rpl.present?"Present":"Not generated",rpl.present?"neutral":"amber");
}
document.querySelectorAll(".nav-button").forEach(b=>b.addEventListener("click",()=>{location.hash=b.dataset.page;selectPage(b.dataset.page);}));
window.addEventListener("hashchange",()=>{const name=location.hash.slice(1);if(name!==state.page)selectPage(name);});
$("plan-form").addEventListener("submit",generatePlan);$("load-plan").addEventListener("click",()=>loadPlan($("saved-plan").value));$("budget").addEventListener("input",checkPolicy);$("profile").addEventListener("change",checkPolicy);
for(const id of ["opp-cutoff","opp-type","opp-city","opp-status"])$(id).addEventListener("change",()=>{state.offset=0;loadOpportunities();});
$("prev").addEventListener("click",()=>{state.offset=Math.max(0,state.offset-state.limit);loadOpportunities();});
$("next").addEventListener("click",()=>{state.offset+=state.limit;loadOpportunities();});
$("event-cutoff").addEventListener("change",loadEvents);$("event-city").addEventListener("change",renderEvents);$("event-priority").addEventListener("change",renderEvents);
$("live-refresh").addEventListener("click",loadLive);
for(const id of ["live-city","live-provider"])$(id).addEventListener("change",()=>{state.liveOffset=0;loadLive();});
$("live-prev").addEventListener("click",()=>{state.liveOffset=Math.max(0,state.liveOffset-state.liveLimit);loadLive();});
$("live-next").addEventListener("click",()=>{state.liveOffset+=state.liveLimit;loadLive();});
$("scenario").addEventListener("change",loadReplay);$("replay-slider").addEventListener("input",()=>{stopReplay();renderReplayDay();});$("play").addEventListener("click",playReplay);
$("refresh-status").addEventListener("click",()=>loadStatus(false));
window.addEventListener("resize",()=>{if(state.page==="replay")renderReplayDay();});
selectPage(location.hash.slice(1)||"planner");loadStatus(true);
