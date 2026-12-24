// Dependency-free DOM contract test for the actual purchase card functions.
// This tests rendering and event logic, NOT browser layout/CSS geometry.
"use strict";
const fs=require("node:fs"),path=require("node:path"),vm=require("node:vm"),assert=require("node:assert/strict");
class Element {
  constructor(tag){this.tagName=tag;this.children=[];this.attributes={};this.listeners={};this.hidden=false;this.open=false;this.className="";this.value="";this._text=""}
  set textContent(value){this._text=String(value);this.children=[]}
  get textContent(){return this._text+this.children.map(c=>c.textContent).join("")}
  get childElementCount(){return this.children.length}
  append(...nodes){this.children.push(...nodes)}
  replaceChildren(...nodes){this._text="";this.children=nodes}
  setAttribute(k,v){this.attributes[k]=String(v)}
  getAttribute(k){return this.attributes[k]??null}
  addEventListener(type,handler){this.listeners[type]=handler}
  querySelectorAll(selector){assert.ok(selector.startsWith("."),selector);const cls=selector.slice(1),out=[];for(const child of this.children){if(child.className.split(/\s+/).includes(cls))out.push(child);out.push(...child.querySelectorAll(selector))}return out}
  querySelector(s){return this.querySelectorAll(s)[0]??null}
  click(){this.listeners.click?.()}
}
const ids=Object.fromEntries(["plan-rows","plan-count","toggle-reasons","explain-status"].map(id=>[id,new Element("div")]));
const context=vm.createContext({document:{createElement:tag=>new Element(tag),getElementById:id=>ids[id]},Intl,Date,console,state:{plan:null,summary:{groq_enabled:true,can_manage:true}}});
const source=fs.readFileSync(path.resolve(__dirname,"../../src/procure_iq/ui/static/manager.js"),"utf8");
const between=(a,b)=>source.slice(source.indexOf(a),source.indexOf(b));
vm.runInContext(between("const money=","const actions=")+between("function el(","function notice(")+
  between("function sourceLink(","async function loadHotelCatalog(")+between("const sectionNames=","function quoteExpired(")+
  between("function quoteTime(","function renderSupplier(")+between("function purchaseValue(","function renderPlan(")+
  between("function managerPlanPayload(",'$("buying-form").addEventListener("submit"'),vm.createContext(Object.assign(context,{ $:id=>ids[id], rid:()=>"test-id"})));
const sections=[{section:"season",text:"January falls within the recommended window."},{section:"festival",text:"Local celebration is not confirmed."},{section:"economics",text:"All amounts are modeled."},{section:"risk",text:"Actual losses can exceed scenarios."}];
const base={service_date:"2027-01-01",lead_days:8,units:5,unit_cost_paise:219926,capital_paise:1099630,expected_contribution_paise:462606,worst_position_loss_paise:898096,explanation:sections};
const hotel={...base,key:"h",product:"Ginger Indore, Nipania · room-night",product_type:"hotel",city:"Indore",hotel:{locality:"Nipania",source_url:"https://example.com/hotel"},opportunity:{rank:4},season_context:{visit_guidance:"recommended_window",guidance_url:"https://example.com/season"},festival_context:[{event:"New Year's Day",scope:"national_calendar",source_url:"https://example.com/calendar"}]};
hotel.purchase_strategy={recommended_ask_paise:319643};hotel.supplier_quote={expires_at:"2026-12-24T08:00:00Z"};
const flight={...base,key:"f",product:"Simulated Delhi → Goa seat",product_type:"flight",origin:"Delhi",city:"Goa",expected_contribution_paise:-20000,explanation:sections};
const plan={plan_id:"test-plan",positions:[hotel,flight]};context.plan=plan;context.state.plan=plan;
vm.runInContext("renderPurchases(plan)",context);
const rows=ids["plan-rows"],btn=ids["toggle-reasons"];
assert.equal(rows.children.length,2);
assert.equal(ids["plan-count"].textContent,"2");
const [h,f]=rows.children;
assert.equal(h.tagName,"article");
assert.match(h.className,/hotel-card/);
assert.match(f.className,/flight-card/);
assert.match(h.textContent,/Ginger Indore, Nipania/);
assert.match(h.textContent,/10,996\.30/);
assert.match(h.textContent,/4,626\.06/);
assert.match(h.textContent,/8,980\.96/);
assert.match(h.textContent,/Calendar: New Year's Day/);
assert.match(h.textContent,/Suggested selling price/);
assert.match(h.textContent,/3,196\.43/);
assert.match(h.textContent,/Buy-by review/);
assert.match(h.textContent,/Mock quote expiry/);
assert.equal(f.querySelector(".purchase-strategy"),null);
assert.match(f.textContent,/Delhi → Goa/);
assert.match(f.querySelector(".purchase-return").className,/negative/);
assert.equal(h.querySelector(".purchase-reason").open,false);
assert.equal(h.querySelector(".reason-list").children.length,4);
assert.equal(h.querySelector(".reason-sources").children.length,3);
btn.click();assert.equal(btn.getAttribute("aria-expanded"),"true");assert.ok(rows.querySelectorAll(".purchase-reason").every(d=>d.open));
btn.click();assert.equal(btn.getAttribute("aria-expanded"),"false");assert.ok(rows.querySelectorAll(".purchase-reason").every(d=>!d.open));
// All four horizons submit the same objective-aligned automatic settings.
context.form=new Map([["budget"," 80000 "],["profile","aggressive"],["forecast_mode","simulation"],["supplier_strategy",false],["event_sensitivity",false]]);
for(const horizon of ["weekly","monthly","quarterly","yearly"]){
  context.horizon=horizon;
  const result=vm.runInContext('managerPlanPayload(form,horizon,"Indore",null)',context);
  assert.equal(result.budget,"80000");
  assert.equal(result.horizon,horizon);
  assert.equal(result.city,"Indore");
  assert.equal(result.profile,"aggressive");
  assert.equal(result.forecast_mode,"advanced");
  assert.equal(result.event_sensitivity,true);
  assert.equal(result.supplier_strategy,true);
  assert.equal("focus_date" in result,false);
}
assert.equal(vm.runInContext('managerPlanPayload(form,"monthly","Indore","2027-01-01").focus_date',context),"2027-01-01");
(async()=>{
  // Exercise the asynchronous explanation refresh against existing cards.
  context.api=async()=>({mode:"groq_edited_verified_facts",rows:[{key:"h",sections:sections.map(s=>({...s,text:"Updated "+s.text}))}]});
  await vm.runInContext("enhanceReasons(plan)",context);
  assert.match(h.querySelector(".why").textContent,/Updated/);
  assert.doesNotMatch(f.querySelector(".why").textContent,/Updated/);
  assert.match(ids["explain-status"].textContent,/Groq-assisted/);
  vm.runInContext("renderPurchases({positions:[]})",context);
  assert.equal(rows.children.length,1);assert.match(rows.textContent,/No recommended purchases/);assert.equal(btn.hidden,true);
  console.log("Purchase card DOM contract: passed (hotel/flight, amounts, reasons, Groq update, expansion, empty state, automatic request for all horizons)");
})().catch(e=>{console.error(e);process.exitCode=1});
