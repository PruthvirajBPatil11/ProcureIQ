// Logic smoke harness: exercises the bundled JS against captured real API payloads.
// This is a narrow DOM double, NOT a Chromium/layout/accessibility test.
import fs from "node:fs";
import vm from "node:vm";
import assert from "node:assert/strict";
import {setTimeout as sleep} from "node:timers/promises";
const payload = JSON.parse(fs.readFileSync(process.argv[2],"utf8"));
const html=fs.readFileSync("src/procure_iq/ui/static/index.html","utf8");
const script=fs.readFileSync("src/procure_iq/ui/static/app.js","utf8");
class Element {
  constructor(tag="div",id=""){this.tagName=tag;this.id=id;this.children=[];this._text="";this._classes=new Set();this.handlers={};this.style={};this.attributes={};this.dataset={};this.disabled=false;this._value="";this.clientWidth=900;this.clientHeight=250;}
  get textContent(){return this._text+this.children.map(x=>x.textContent).join("");}
  set textContent(v){this._text=String(v);this.children=[];}
  set className(v){this._classes=new Set(String(v).split(/\s+/).filter(Boolean));}
  get className(){return [...this._classes].join(" ");}
  get classList(){return {toggle:(name,on)=>{const active=on===undefined?!this._classes.has(name):on;if(active)this._classes.add(name);else this._classes.delete(name);},remove:name=>this._classes.delete(name),contains:name=>this._classes.has(name)};}
  get options(){return this.children.filter(c=>c.tagName==="option");}
  get selectedOptions(){return this.options.filter(c=>c.value===this.value);}
  get value(){return this.tagName==="select"?(this.options.find(x=>x.value===this._value)?.value??this.options.find(x=>!x.disabled)?.value??""):this._value;}
  set value(v){this._value=String(v);}
  append(...children){for(const c of children){if(c instanceof Element)this.children.push(c);else{const t=new Element("text");t.textContent=c;this.children.push(t);}}}
  replaceChildren(...c){this._text="";this.children=[];this.append(...c);}
  addEventListener(name,fn){this.handlers[name]=fn;}
  setAttribute(n,v){this.attributes[n]=String(v);}
  scrollIntoView(){}
  getContext(){return new Proxy({},{get:()=>()=>{},set:()=>true});}
}
const elements=new Map();
for(const m of html.matchAll(/<([\w-]+)[^>]*\bid="([^"]+)"[^>]*>/g)){
  const e=new Element(m[1],m[2]);const cls=m[0].match(/class="([^"]*)"/);if(cls)e.className=cls[1];const val=m[0].match(/value="([^"]*)"/);if(val)e.value=val[1];elements.set(m[2],e);
}
const get=id=>{assert(elements.has(id),"Unknown DOM ID "+id);return elements.get(id);};
const fill=(id,values,selected)=>{const target=get(id);for(const [value,label] of values){const o=new Element("option");o.value=value;o.textContent=label;target.append(o);}target.value=selected;};
fill("profile",[["balanced","Balanced"],["conservative","Conservative"],["aggressive","Aggressive"]],"balanced");
fill("opp-type",[["all","All"],["flight","Flights"],["hotel","Hotels"]],"all");
fill("opp-status",[["qualified","Qualified"],["screened_out","Screened out"],["all","All"]],"qualified");
fill("event-priority",[["","All"],["surge_review","Surge"],["disruption_review","Disruption"],["unverified_notice","Unverified"],["monitor","Monitor"]],"");
fill("live-provider",[["all","All"],["weather","Weather"],["predicthq","Events"]],"all");
const nav=["planner","opportunities","replay","sources","events","live"].map(name=>{const n=new Element("button");n.dataset.page=name;return n;});
const pages=Array.from(elements.values()).filter(x=>x.id.startsWith("page-"));
const calls=[];
const document={getElementById:get,createElement:tag=>new Element(tag),createTextNode:text=>{const e=new Element("text");e.textContent=text;return e;},querySelectorAll:selector=>selector===".nav-button"?nav:pages};
const ctx={document,Node:Element,location:{hash:"#planner"},window:{devicePixelRatio:1,addEventListener(){}},setInterval,clearInterval,URLSearchParams,Intl,console,fetch:async(url,opts)=>{
  calls.push({url,opts});let p;
  if(url==="/api/v1/status")p=payload.status;
  else if(url==="/api/v1/plans/default")p=payload.plan;
  else if(url==="/api/v1/plans"&&opts.method==="POST")p=payload.generated;
  else if(url.startsWith("/api/v1/opportunities?"))p=payload.opportunities;
  else if(url.startsWith("/api/v1/forecasts?"))p=payload.forecast;
  else if(url.startsWith("/api/v1/explanations/opportunity?"))p=payload.explanation;
  else if(url.startsWith("/api/v1/events?"))p=payload.events;
  else if(url.startsWith("/api/v1/live-events?"))p=payload.live;
  else if(url==="/api/v1/replays/stress")p=payload.replay;
  else throw new Error("Unexpected URL "+url);
  return {ok:true,status:200,json:async()=>p};
}};
vm.createContext(ctx);vm.runInContext(script,ctx);
async function waitFor(predicate){for(let i=0;i<100;i++){if(predicate())return;await sleep(10);}throw new Error("UI update timed out");}
await waitFor(()=>!get("plan-results").classList.contains("hidden"));
const cash=v=>Number(v).toLocaleString("en-US",{style:"currency",currency:payload.plan.playbook.currency,minimumFractionDigits:2});
assert(get("plan-metrics").textContent.includes(cash(payload.plan.playbook.capital_used)));
assert.equal(get("positions").children.length,payload.plan.playbook.positions.length);
if(payload.plan.explanation)assert.equal(get("plan-constraints").children.length,payload.plan.explanation.constraints.length);
assert.equal(get("download").href,payload.plan.download_url);
get("budget").value="5000";get("profile").value="balanced";
await get("plan-form").handlers.submit({preventDefault(){}});
assert.equal(JSON.parse(calls.find(c=>c.opts?.method==="POST").opts.body).budget,"5000");
assert(get("plan-metrics").textContent.includes(cash(payload.generated.playbook.capital_used)));
assert.equal(get("positions").children.length,payload.generated.playbook.positions.length);
assert.equal(get("download").href,payload.generated.download_url);
nav[1].handlers.click();
await waitFor(()=>!get("forecast-panel").classList.contains("hidden"));
assert(get("opp-message").textContent.includes(String(payload.opportunities.total)));
assert(get("demand-bars").children.length===3&&get("price-bars").children.length===3);
assert(get("forecast-history").children.length===payload.forecast.history.length);
if(payload.explanation){
  await waitFor(()=>get("explain-gates").children.length===payload.explanation.gates.length);
  assert.equal(get("explain-sensitivity").children.length,payload.explanation.sensitivity.length||1);
  if(payload.explanation.attribution)assert.equal(get("explain-attributions").children.length,10);
  console.log("PASS: recorded screening gates, central-case sensitivity, grouped Shapley drivers and allocation constraints.");
}
get("scenario").value="stress";nav[2].handlers.click();
await waitFor(()=>!get("replay-results").classList.contains("hidden"));
assert(payload.replay.summary.freeze_day);
assert(get("freeze-banner").textContent.includes(payload.replay.summary.freeze_day));
get("replay-slider").value=String(payload.replay.daily.findIndex(r=>r.day===payload.replay.summary.freeze_day));get("replay-slider").handlers.input();
assert(get("replay-date").textContent.includes(payload.replay.summary.freeze_day));
assert(get("day-status").textContent.includes("frozen"));
assert(get("day-events").textContent.includes("stop loss freeze"));
console.log("PASS: DOM logic smoke with actual saved API data: initial plan, budget POST, updated position rows, PDF link, ranking rows, forecast quantiles/history, stress replay and day scrubber.");

if(payload.events){
  get("event-cutoff").value=payload.events.as_of;
  nav[4].handlers.click();
  await waitFor(()=>!get("event-results").classList.contains("hidden"));
  assert.equal(get("event-rows").children.length,payload.events.events.length);
  assert(get("event-metrics").textContent.includes(String(payload.events.unique_affected_rows)));
  const weather=payload.events.events.find(e=>e.priority==="disruption_review");
  assert(weather);
  get("event-priority").value="disruption_review";
  get("event-priority").handlers.change();
  assert.equal(get("event-rows").children.length,payload.events.events.filter(e=>e.priority==="disruption_review").length);
  assert(get("event-title").textContent.includes(weather.city));
  assert.equal(get("event-matches").children.length,weather.preview.length);
  console.log("PASS: event cutoff, visible announcements, disruption filter, provenance and overlapping forecast rows.");
}

if(payload.live){
  nav[5].handlers.click();
  await waitFor(()=>!get("live-results").classList.contains("hidden"));
  assert.equal(get("live-rows").children.length,payload.live.records.length||1);
  assert.equal(get("live-status-rows").children.length,payload.live.providers.length);
  assert(get("live-metrics").textContent.includes(String(payload.live.total)));
  if(payload.live.records.some(r=>r.provider==="weather"))assert(get("live-rows").textContent.includes("Open-Meteo"));
  for(const p of payload.live.providers.filter(p=>p.last_error))assert(get("live-status-rows").textContent.includes(p.last_error));
  await get("live-refresh").handlers.click();
  await waitFor(()=>!get("live-results").classList.contains("hidden"));
  console.log("PASS: live stored weather records, missing event credential, provider freshness and refresh.");
}

// Simulate a role change using the same real API fixture; server enforcement
// is independently exercised by secured integration tests.
payload.status={...payload.status,role:"viewer",access_mode:"required",can_generate:false};
nav[0].handlers.click();
await get("refresh-status").handlers.click();
await waitFor(()=>get("access-role").textContent.includes("Viewer"));
assert(get("generate").disabled);
const posts=calls.filter(c=>c.opts?.method==="POST").length;
await get("plan-form").handlers.submit({preventDefault(){}});
assert.equal(calls.filter(c=>c.opts?.method==="POST").length,posts);
console.log("PASS: viewer role labels and UI prevents plan submission (server authorization tested independently).");
