"""Build the Phase 13 documentation snapshot (no pipeline execution)."""
from pathlib import Path
import sys, csv, json, math
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor, white
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, Table, TableStyle
from xml.sax.saxutils import escape

ROOT=Path(__file__).resolve().parents[1]
OUT=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'docs/ProcureIQ_Final_Engineering_Report.pdf'
OUT.parent.mkdir(parents=True,exist_ok=True)
fonts=Path('/usr/share/fonts/truetype/dejavu')
if fonts.exists():
    for n,f in [('Body','DejaVuSans.ttf'),('Heavy','DejaVuSans-Bold.ttf'),('Code','DejaVuSansMono.ttf')]:
        pdfmetrics.registerFont(TTFont(n,str(fonts/f)))
    F,B,C='Body','Heavy','Code'
else: F,B,C='Helvetica','Helvetica-Bold','Courier'
pdfmetrics.registerFontFamily(F,normal=F,bold=B,italic=F,boldItalic=B)
W,H=A4; M=43; CW=W-2*M
INK=HexColor('#16283C'); NAVY=HexColor('#102942'); TEAL=HexColor('#087B78')
MUTED=HexColor('#52677B'); PALE=HexColor('#EAF5F4'); GREY=HexColor('#F0F4F7')
LINE=HexColor('#D7E2E9'); RED=HexColor('#BB4A36'); GOLD=HexColor('#9A6B22'); BLUE=HexColor('#2461A5')
TOTAL=24; pageno=0; y=0
c=canvas.Canvas(str(OUT),pagesize=A4)
c.setTitle("ProcureIQ - Final engineering report")
c.setAuthor("ProcureIQ project team")
def para(text,size=10.3,leading=15,after=7,color=INK,indent=0):
    global y
    st=ParagraphStyle('body',fontName=F,fontSize=size,leading=leading,textColor=color)
    p=Paragraph(text,st); _,h=p.wrap(CW-indent,1000);p.drawOn(c,M+indent,y-h);y-=h+after
def sub(text):
    global y
    y-=4;c.setFont(B,12);c.setFillColor(TEAL);c.drawString(M,y-14,text);y-=22
def box(label,text,color=PALE):
    global y
    st=ParagraphStyle('callout',fontName=F,fontSize=10.2,leading=14.1,textColor=INK)
    p=Paragraph(text,st);_,h=p.wrap(CW-26,1000);bh=h+31
    c.setFillColor(color);c.roundRect(M,y-bh,CW,bh,7,fill=1,stroke=0)
    c.setFont(B,10);c.setFillColor(TEAL);c.drawString(M+13,y-15,label)
    p.drawOn(c,M+13,y-23-h);y-=bh+10
def code(s):
    global y
    ls=s.splitlines();fs=9;lh=13.3;h=17+len(ls)*lh
    c.setFillColor(GREY);c.roundRect(M,y-h,CW,h,6,fill=1,stroke=0)
    c.setFillColor(INK);c.setFont(C,fs)
    for i,l in enumerate(ls):
        assert pdfmetrics.stringWidth(l,C,fs)<CW-20,(pageno,l)
        c.drawString(M+10,y-14-i*lh,l)
    y-=h+8
def table(headers,rows,widths=None,size=9.4):
    global y
    widths=widths or [CW/len(headers)]*len(headers)
    assert abs(sum(widths)-CW)<1
    def cell(t,head=False):
        return Paragraph(str(t),ParagraphStyle('cell',fontName=B if head else F,fontSize=size,leading=size+3.4,textColor=white if head else INK))
    data=[[cell(h,True) for h in headers]]+[[cell(t) for t in r] for r in rows]
    t=Table(data,colWidths=widths,hAlign='LEFT')
    t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),NAVY),('ROWBACKGROUNDS',(0,1),(-1,-1),[white,GREY]),('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6),('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8),('LINEBELOW',(0,0),(-1,0),0.5,LINE)]))
    _,h=t.wrap(CW,1000);t.drawOn(c,M,y-h);y-=h+10
def source(text):
    global y
    para('<b>Evidence / implementation:</b> '+text,size=8.2,leading=11.5,color=MUTED,after=0)
def begin(section,title,desc=None):
    global y,pageno
    pageno+=1
    c.setFillColor(NAVY);c.rect(0,H-89,W,89,fill=1,stroke=0)
    c.setFillColor(HexColor('#9CE3D7'));c.setFont(B,9.5);c.drawString(M,H-29,'PROCUREIQ   /   '+section.upper())
    c.setFillColor(white);c.setFont(B,21);assert pdfmetrics.stringWidth(title,B,21)<CW,(pageno,title)
    c.drawString(M,H-61,title)
    c.setStrokeColor(LINE);c.line(M,35,W-M,35);c.setFont(F,8);c.setFillColor(MUTED)
    c.drawString(M,21,'Engineering report  |  Phase 13  |  19 Dec 2026')
    c.drawRightString(W-M,21,f'{pageno:02d} / {TOTAL}')
    y=H-109
    if desc:para(desc,size=10.8,leading=15.8,after=10,color=MUTED)
def end():
    assert y>=45,(pageno,y)
    c.showPage()
def metric(values):
    global y
    w=(CW-12*(len(values)-1))/len(values)
    for i,(v,l) in enumerate(values):
        x=M+i*(w+12);c.setFillColor(PALE);c.roundRect(x,y-65,w,65,7,stroke=0,fill=1)
        c.setFillColor(TEAL);c.setFont(B,19 if len(v)<10 else 14);c.drawString(x+12,y-28,v)
        st=ParagraphStyle('metric',fontName=F,fontSize=9,leading=12,textColor=MUTED)
        pa=Paragraph(l,st);_,hh=pa.wrap(w-24,40);pa.drawOn(c,x+12,y-39-hh)
    y-=76
def bars(title,items,unit='',zero=False):
    global y
    sub(title)
    labelw=154; right=76; plotw=CW-labelw-right
    lo=min(0,min(v for _,v in items));hi=max(0,max(v for _,v in items)); span=hi-lo or 1
    x=M+labelw;x0=x+(0-lo)/span*plotw
    for label,v in items:
        c.setFont(F,9);c.setFillColor(INK);c.drawString(M,y-12,label)
        xx=x+(v-lo)/span*plotw;c.setFillColor(GREY);c.rect(x,y-17,plotw,14,stroke=0,fill=1)
        c.setFillColor(TEAL if v>=0 else RED);c.rect(min(x0,xx),y-17,max(1,abs(xx-x0)),14,stroke=0,fill=1)
        c.setStrokeColor(MUTED);c.line(x0,y-19,x0,y-1)
        c.setFillColor(INK);c.setFont(B,9);c.drawRightString(M+CW,y-12,format(v,',.2f')+unit)
        y-=25
    y-=5
def flow(nodes,foot=None):
    global y
    h=40;gap=12
    for i,(label,detail) in enumerate(nodes):
        c.setFillColor(PALE if i%2==0 else GREY);c.roundRect(M,y-h,CW,h,6,fill=1,stroke=0)
        c.setFillColor(INK);c.setFont(B,11);c.drawString(M+12,y-15,label)
        c.setFillColor(MUTED);c.setFont(F,8.6);c.drawString(M+12,y-29,detail)
        y-=h
        if i<len(nodes)-1:
            x=W/2;c.setStrokeColor(TEAL);c.line(x,y-1,x,y-gap+3);c.line(x,y-gap+3,x-3,y-gap+7);c.line(x,y-gap+3,x+3,y-gap+7);y-=gap
    y-=10
    if foot:para(foot,size=9.4,leading=13,color=MUTED)

# 1
begin('Executive summary','ProcureIQ', 'Risk-aware travel inventory procurement | Final engineering report')
para('<b>Business goal:</b> help a travel procurement manager decide which flight seats and hotel room-nights to reserve in advance, how many, by when, at what maximum acquisition price, and under what capital and downside constraints.',size=13,leading=20,after=13)
metric([('730','service days simulated'),('44,226','held-out forecast rows'),('275','local regression tests passed')])
sub('What has been delivered')
para('A working end-to-end decision-support system: a reproducible synthetic travel market, chronological forecasting, candidate screening, scenario-based integer allocation, procurement playbooks, historical replay, live event/weather monitoring, explainability and a secured local dashboard.')
box('The most important qualification','The models learn from synthetic history, not confidential TBO transactions. Live PredictHQ and Open-Meteo data are authentic provider signals, but are isolated from the historical forecasts. Recommendations are drafts; there is no live supplier connection or order execution.')
sub('How to read this report')
table(['Part','Pages','Focus'],[['Business and foundation','2-4','Use case, workflow and technology choices'],['Data and ML','5-10','Sources, assumptions, features, training and evaluation'],['Decision and risk','11-16','Economics, ranking, CVaR, optimization, playbook and replay'],['Serving and operations','17-22','Dashboard, live sources, explainability, security and evidence'],['Final handoff','23-24','Pilot validation, mentor discussion and evidence register']],[157,59,CW-216])
para('Documentation snapshot of the Phase 12 runtime, prepared for Phase 13 delivery. Code repository: github.com/PruthvirajBPatil11/ProcureIQ. Phase 14 rehearsal remains separate.',size=9.3,leading=14,color=MUTED)
end()
# 2
begin('Business','Why procure inventory?','The buyer is a B2B travel procurement manager, not an ordinary traveller.')
para('A travel intermediary can earn a commission on normal bookings, or negotiate prepaid inventory with the hope that the later selling price exceeds the acquisition cost. The second approach commits capital and exposes the company to unsold rooms/seats, cancellations, disruption and price changes.')
sub('Simple example: a hotel event')
table(['If we pre-buy 100 rooms at $60 each','Revenue at $100 each','Simple result'],[['100 sold','$10,000','+$4,000'],['80 sold','$8,000','+$2,000'],['60 sold','$6,000','$0'],['40 sold','$4,000','-$2,000']],[CW*.52,CW*.24,CW*.24])
para('Illustration only: assumes unsold inventory is nonrefundable, ignores financing, fees and ordinary commission. ProcureIQ uses richer accounting, comparing pre-buy contribution against the no-prebuy baseline rather than confusing sales revenue with profit.')
sub('Business requirements translated to software')
table(['Business question','What ProcureIQ returns'],[['What could sell?','Forecast demand range, estimated quote and cancellation share.'],['Is it worth considering?','Minimum-lot feasibility, economic gates and risk-adjusted rank.'],['How much and when?','Optimized integer quantities, buy-by review windows and price ceilings.'],['How much risk?','Modeled tail loss, exposure limits, historical settlement replay, review alerts.'],['Can I trust the decision?','Source IDs, verification, explanation, audit and human-review draft.']],[171,CW-171])
box('Success standard','Prove the decision workflow and its controls with repeatable experiments; then measure incremental contribution and downside on independent, real commercial data before committing real money.')
source('docs/SCOPE.md; docs/BACKTEST_SPEC.md; docs/PLAYBOOK_SPEC.md.')
end()
# 3
begin('Architecture','End-to-end data flow','One modular Python service with file-verifiable offline artifacts and a separately supervised live polling worker.')
flow([('01  Historical data generation / adapters','Synthetic catalog, observations, bookings, events, terms; immutable manifest'),('02  Features and probabilistic forecasts','Cutoff-safe features and separately stored mature targets; train offline'),('03  Opportunity screen + ranked snapshots','Demand/price scenarios, economics and reason-coded eligibility'),('04  Scenario portfolio optimizer','Choose integer lots, respecting capital, exposure and tail-risk constraints'),('05  Playbook and market replay','Human-review draft; virtual acquisition, maturity-only settlement and freeze'),('06  FastAPI + local browser dashboard','Verified reads, plan generation, PDF export, explanations and audit')])
box('Independent live signal path','PredictHQ + Open-Meteo -> isolated poller -> SQLite snapshots -> Live signals tab. It does not feed the historical ML, ranking or optimizer. Provider keys do not enter the browser or API child process.')
sub('Why a modular monolith?')
para('The offline stages are separate modules with typed boundaries and accountable outputs, but one Python project reduces deployment and integration complexity. A queue, microservices or shared feature store should follow measured volume and isolation needs, not precede them.')
source('docs/ARCHITECTURE.md; ADR 0001, 0003, 0011, 0013-live-provider-isolation.')
end()
# 4
begin('Phase 0','Engineering foundation','Start with contracts, reproducibility and explicit failure handling before implementing machine learning.')
table(['Tool / pattern','Why it was used; alternative'],[['Python 3.12 + setuptools','One language for data, ML, optimization, web API and CLI. Editable install simplifies local iteration.'],['Pydantic + YAML','Validate configuration, money and time fields. YAML makes assumptions editable without changing algorithms.'],['Decimal','Cent-rounded purchase/financing/salvage accounting. Binary float is suitable inside solvers, not final monetary audit.'],['Protocols / explicit registry','Replace implementations with agreed interfaces; duplicate/missing registrations fail closed.'],['Git + GitHub Actions','Track changes, tests and reproducible build gates. Remote workflow run must still be checked.'],['pytest / unittest','Unit, golden and integration tests. unittest runs in limited environments; pytest gives friendly reports.'],['Docker / Compose','Repeatable local container definition and isolation. Runtime verification remains a deployment gate.']],[158,CW-158],size=9.5)
sub('Phase 0 measured checkpoint')
para('25 local automated tests passed. User Windows receipt: 25 passed and 3 subtests in 1.49 s; Uvicorn started and CLI validated the config. The original health route correctly did not claim planner readiness.')
code('procure-iq validate-config\npython -m pytest -v')
box('Configuration is not business truth','Default currency USD and $1,000,000 capital are provisional brief examples. Risk profiles, monetary assumptions and permission to deploy must be confirmed by the business owner.')
source('docs/PHASE_00.md; configs/default.yaml; docs/adr/0001*, 0002*; docs/evidence/phase_00_*.')
end()
# 5
begin('Phase 1','Where the data comes from','Training provenance is deliberately explicit. Public dataset adapters exist, but their source bytes were not used in the default world.')
metric([('1,373,235','booking cohort records'),('551,880','market observations'),('126','catalog product slots')])
table(['Source','Content and status'],[['Generated world (used)','730 service days from 19 Dec 2024 through 18 Dec 2026. 15 cities, 45 hotels x 2 rate plans; 12 routes x 3 flight slots. Seed 42.'],['Hotel Booking Demand (candidate)','119,390 Portugal bookings described in research. Optional lead-time and cancellation benchmark. Not Indian demand; no raw source used.'],['EaseMyTrip fare data (candidate)','Roughly 300k Indian fare quotes described in listing. Optional near/far fare shape; not booking counts. No raw source used.'],['PredictHQ / Open-Meteo (live)','Fetched event and weather records under provider terms. Advisory SQLite feed, not historical training rows.'],['TBO data (missing)','Actual bookings, quote history, search logs, returns, contracts and capacity needed for commercial validation.']],[160,CW-160])
sub('Dataset directory')
code('data/synthetic/world-v1/\n  catalog.csv.gz           supplier_terms.csv.gz\n  booking_records.csv.gz   market_observations.csv.gz\n  events.csv.gz            oracle_outcomes.csv.gz\n  manifest.json')
para('The oracle table contains latent requests/rejected demand, used only for evaluation boundaries, never as an ML feature or normal label. Manifest declares synthetic provenance, seed, source settings and per-file SHA-256. The local manifest has calibration=null.')
source('docs/DATA_SOURCES.md; docs/PHASE_01_DATA_CONTRACT.md; evidence/phase_01_manifest.json; configs/tbo_schema_map.yaml.')
end()
# 6
begin('Phase 1','Market simulation logic','A controlled market generates plausible behavior from explicit hypothetical parameters, not empirically estimated TBO values.')
table(['Setting','Value','Rationale / limitation'],[['History / seed','24 months / 42','Two seasonal cycles; deterministic experiments. Not independent real observations.'],['Checkpoints','45, 30, 14, 7, 3, 0 days','Capture long-to-short lead booking and price changes; T-0 matures labels.'],['Capacity / base quote','45 / $84 hotel; 120 / $125 flight','Illustrative unit scales for scarcity and economics, not actual supplier prices.'],['Season / weekends','0.18 amplitude; 1.18 hotel / 1.08 flight','Create recurring variation and different leisure demand effects.'],['Lead / price gains','hotel 0.15; flight 0.66; scarcity 0.45','Model price growth near service and low capacity.'],['Cancellations','agent 4.5%, direct 2.5%','Per-checkpoint illustrative Binomial hazards, not final cancellation rates.'],['Search / event','search x3; event demand x2.8, price x1.35','Noisy demand indicators and scheduled event effects; severe weather demand x0.35.'],['Cost / salvage','supplier quote 75% of market; salvage 0','Hypothetical spreads and nonrefundable inventory.']],[123,128,CW-251],size=9.1)
sub('Generation mechanics')
para('Poisson draws produce requested units using capacity, lead weights, seasonal/weekend/event effects and inverse price elasticity (0.9). Binomial draws generate channel mix and cancellations. Accepted bookings cannot exceed remaining capacity; hidden rejected requests do not enter the observed features. An exponential lead term and scarcity factor determine quotes; events only affect checkpoints after their known_at timestamp.')
para('Full run: 5,334,246 booked units - 532,197 cancellations = 4,802,049 final confirmed. 24,041 sold-out checkpoints. 47 local tests passed; user reproduced aggregate counts on Windows, not identical bytes.')
source('configs/simulator.yaml; docs/PHASE_01_DATA_CONTRACT.md; evidence/phase_01_generation.txt.')
end()
# 7
begin('Phase 2','Backtest the simple strategies','A benchmark is needed before claiming that a more advanced system improves decisions.')
para('Each comparison runs on 365 service days (45,990 candidates) using a T-14 decision point. The earlier comparable service date is 364 days before, preserving weekday alignment. The label appears only at maturity. The hindsight comparator sees outcomes explicitly and is not deployable.')
bars('Incremental contribution, synthetic USD',[('No pre-buy',0),('Prior year same',172776.97),('Buy all hot',-255145.01),('Random',-275603.40),('Hindsight reference',294121.12)])
para('A no-prebuy baseline still earns ordinary commission; its incremental contribution is zero by definition. The simple prior-year strategy is positive here, whereas indiscriminate hot-market and random buying lose substantial modeled money. Hindsight is only a greedy reference, not an exact upper bound.')
table(['Setting','Reason'],[['14-day decision / 364-day lag','Fixed comparable buying point and weekday-aware comparison.'],['Growth 1.05; occupancy 0.45','Illustrative prior-year adjustment and hot-market trigger; not tuned claims.'],['Same budget and caps for policies','Fair comparison of modeled opportunity costs; no resetting budget each day.']],[199,CW-199])
box('Why use a baseline?','If a complex model cannot beat a simple rule under the same assumptions, its complexity has no demonstrated benefit. This annual baseline comparison differs from the shorter ML portfolio replay; do not directly compare their total profits.')
source('configs/backtest.yaml; docs/BACKTEST_SPEC.md; evidence/phase_02_metrics.csv; 67 local tests.')
end()
# 8
begin('Phase 3','Features without future leakage','Features describe only what the procurement manager could know when making a decision.')
metric([('459,900','feature/label rows'),('56','approved model inputs'),('24,948','purged boundary rows')])
table(['Feature family','What it tells the model'],[['Identity / calendar / lead','Hotel or flight, market, route/rate plan, weekday, seasonal sin/cos, time left.'],['Bookings / scarcity','Pace, cumulative bookings and cancellations, occupancy, remaining capacity, sold-out state.'],['Search / quote','Look-to-book, conversion, current quote, supplier spread, relative price movements.'],['Known events','City/service overlap only after announcement. Historical event assumptions are synthetic.'],['Prior-year / trailing history','364-day comparable pace; completed-history 7- and 28-day windows; missing values retained.']],[171,CW-171])
sub('Chronological split')
# proportional stacked bars
splits=[('Train',346500,TEAL),('Validation',44226,BLUE),('Test',44226,GOLD),('Purged',24948,HexColor('#A8B6C4'))]
xx=M
for lab,n,col in splits:
    wi=CW*n/459900;c.setFillColor(col);c.rect(xx,y-14,wi,14,fill=1,stroke=0);xx+=wi
y-=23
para('Train 346,500  |  Validation 44,226  |  Test 44,226  |  Purged 24,948',size=9.1,leading=13)
para('Five positive lead checkpoints become features. T-0 maturity creates separate label rows. Split by observed cutoff; purge any row whose outcome matures across the next boundary. 90-day validation and 90-day test windows balance later evaluation with train history; these are not tuned to returns.')
box('Why separate labels?','No future confirmed counts, price outcomes, metadata product IDs or oracle requested units are model inputs. Encoders fit train only. Verification checks schema, paired row IDs and temporal boundary rules.')
source('docs/FEATURE_SPEC.md; configs/features.yaml; data/processed/features-v1/feature_manifest.json; 85 local tests.')
end()
# 9
begin('Phase 4','Forecasting model design','Three learned outcomes: remaining net confirmed units, conditional future market quote and aggregate cancellation share.')
table(['Target','Definition and modeling choice'],[['Demand','max(0, final confirmed - cutoff confirmed). Censored, observable proxy. Predict P10/P50/P90 with independent quantile regressors.'],['Price','Future accepted-booking-weighted quote; only scored if future bookings exist. Predict P10/P50/P90.'],['Cancellation','Future cancellations / exposed units. Exposure-weighted regression; aggregate share, not personal cancellation probability.']],[134,CW-134])
sub('Why histogram gradient boosting (HGB)?')
para('Compared seasonal/event-adjusted demand, current-quote price and grouped cancellation baselines. scikit-learn HGB handles nonlinear interactions, missing values and categorical codes efficiently on CPU. Selection used validation mean pinball loss (demand/price) or weighted Brier (cancellation), not test results. HGB won all three tasks; seven fitted final estimators. No neural network, XGBoost or LightGBM was executed.')
table(['Hyperparameter','Value and rationale'],[['Seed / threads','42 / 4 - repeatable CPU-bounded fitting.'],['Iterations / leaves','60 / 15 - control compute and nonlinear complexity.'],['Min leaf / learning rate','50 / 0.1 - smoother leaves and incremental additive updates.'],['L2','0.5 - shrink unstable weights. No grid search claim.'],['Quantiles / interval','0.1, 0.5, 0.9 / 80% target - show downside, central and upside.'],['Calibration','50% maturity split, minimum 100/lead; pool smaller groups. Two 45-day walk-forward train-only diagnostics; 30 iterations there.']],[166,CW-166],size=9.3)
source('configs/forecast.yaml; docs/FORECAST_SPEC.md; docs/MODEL_CHOICES.md; evidence/phase_04_metrics.json.')
end()
# 10
begin('Phase 4','Forecast validation results','Held-out synthetic results, not real market accuracy or a profit guarantee.')
table(['Metric','Fixed baseline','Selected + calibrated'],[['Demand MAE (units)','4.410','2.996'],['Demand WAPE','21.06%','14.31%'],['Demand interval coverage','77.28%','83.53%'],['Price MAE (USD)','5.335','2.480'],['Price WAPE','3.12%','1.45%'],['Price interval coverage','80.92%','88.07%'],['Cancellation weighted MAE','2.463 pp','2.443 pp'],['Cancellation weighted Brier','0.065382','0.065366']],[CW*.42,CW*.29,CW*.29])
sub('Read these numbers correctly')
para('<b>MAE</b> = mean absolute prediction error. <b>WAPE</b> = sum absolute error / sum actual magnitude. <b>Pinball loss</b> penalizes over/under prediction asymmetrically for lower/upper quantiles. <b>Coverage</b> = observed fraction inside interval. <b>Brier</b> measures exposure-weighted aggregate cancellation forecast error. Lower error is better; coverage needs interval width context.')
para('Demand median MAE improved about 32%; price median MAE improved about 54%. Price interval width increases from $16.79 to $27.85, with 88.07% coverage against nominal 80%, so intervals are conservative, not necessarily sharper. Cancellation improvement is marginal.')
box('Calibration is not certainty','Validation uses a disjoint later maturity cohort for conformal widening: max(0, lower - actual, actual - upper); finite-sample rank per lead, pooled fallback. Demand coverage improves from raw 81.84% to 83.53%; price stays 88.07%. Temporal drift limits the guarantee.')
para('Demand/cancellation evaluated on 44,226 test rows; price on 43,983 eligible rows. Two train-only walk-forward demand diagnostics: HGB median MAE 3.114 / 3.092 vs seasonal 4.209 / 4.220. 100 local tests passed.')
source('docs/evidence/phase_04_metrics.json; docs/FORECAST_SPEC.md. Test values from the recorded local run.')
end()
# 11
begin('Phase 5','Opportunity economics','Convert the forecast into a financially interpretable review decision. Forecast accuracy alone does not decide what to purchase.')
table(['Economic assumption','Value','Reason'],[['Accessible demand share','35%','Not all market demand is addressable by the intermediary.'],['Supplier discount','10%','Illustrative pre-buy negotiation benefit.'],['Sale quote multiplier','95%','Conservative adjustment to forecast market quote.'],['Normal commission','10%','Subtract revenue forgone from ordinary bookings.'],['Annual financing rate','10%','Recognize capital tied up until service. Hurdles need real contract validation.'],['Minimum lot','10 units','Illustrative hotel/flight contract minimum.']],[156,85,CW-241],size=9.2)
sub('Calculate one lot, in each scenario')
code('C = supplier_quote * (1 - 0.10)\nF = C + financing(C, annual_rate, lead_days)\nD = floor(0.35 * net_demand_forecast)\nQ = 0.95 * market_quote_forecast\nsold = min(lot, D); unsold = lot - sold\nprofit = sold*Q + unsold*salvage - lot*F\n         - sold*commission_per_unit')
para('Amounts use cent-rounded unit components. Net demand already reflects cancellation effects: the cancellation share is a separate risk screen, never deducted again. Evaluate lower, median and upper demand and price with weights 0.2, 0.6, 0.2; independent axes create nine weighted states. These weights are illustrative, not learned probabilities.')
para('Expected incremental contribution = weighted mean profit across states. Expected ROI = expected contribution / committed capital. Loss weight = sum of weights for negative profit. Risk-adjusted ROI = ROI - risk aversion x expected downside / capital.')
source('configs/backtest.yaml, opportunity.yaml, default.yaml; docs/OPPORTUNITY_SPEC.md.')
end()
# 12
begin('Phase 5','Rank and screen opportunities','The screen is an economic materiality filter, not a statistical hypothesis test. Ranking is per decision cutoff, never across all lead dates.')
table(['Gate','Default','Why'],[['Feasible lot / horizon','10 / 180 days','Reject insufficient observed capacity/budget or out-of-horizon positions.'],['Expected contribution','$25 minimum','Avoid immaterial modeled gains.'],['Expected ROI','5% minimum','Require gain relative to financed capital.'],['Median sell-through','75% minimum','Reduce unsold inventory exposure.'],['Modeled loss weight','35% maximum','Reject poor grid downside; not calibrated loss probability.'],['Predicted cancellation','20% maximum','Extra aggregate review filter.'],['Risk-adjusted ROI','Above zero','Avoid negative downside-adjusted return.']],[147,111,CW-258],size=9.2)
metric([('44,226','tested candidates'),('15,709','qualified for review'),('28,517','screened out')])
table(['Isolated test-label evaluation','Mean incremental profit','Positive fraction'],[['Qualified (15,709)','$527.16','97.85%'],['Screened feasible (21,484)','-$437.73','15.92%'],['Top ranked (76 cutoffs)','$871.94','100%'],['Median-forecast ROI top (76)','$886.09','100%'],['Quote-margin top (76)','-$719.32','0%']],[CW*.5,CW*.27,CW*.23],size=9.0)
para('The median-forecast comparator actually has a higher mean than our risk-ranked top-one. It would be misleading to claim superiority on every metric. 7,033 infeasible rows excluded from outcome economics. Results are isolated recurring minimum-lot counterfactuals, not cumulative portfolio P&L.')
source('docs/evidence/phase_05_evaluation.json; docs/OPPORTUNITY_SPEC.md; 126 local tests.')
end()
# 13
begin('Phase 6','Risk-aware integer optimization','The portfolio must respect shared cash and concentration constraints; taking every individually attractive opportunity is not feasible.')
sub('Model formulation')
para('For each qualifying inventory i, enumerate allowed integer quantities q. Binary x(i,q) selects at most one quantity, or none. Every possible size has exact scenario profit and capital. All positions share one of nine demand/price regimes (2,000 weighted instances compressed to nine unique states).')
code('P_s = sum(profit_iqs * x_iq)\nL_s = max(0, -P_s)\nCVaR95 = min_eta [eta + sum(w_s * max(0,L_s-eta)) / 0.05]\nmaximize sum(w_s * P_s) - lambda * CVaR95\nsubject to sum(capital_iq*x_iq) <= budget\n           CVaR95 <= risk_target')
para('CVaR at alpha=0.95 is average loss in the worst 5% weighted tail, not a worst possible loss. Shared regimes intentionally model synchronized downside without pretending to learn covariance. Empty plan is feasible; buying all budget is not required.')
table(['Policy setting','Default and reason'],[['City / supplier / route','35% / 25% / 25% of original budget. Avoid concentration.'],['Position cap','10 - restrict simultaneous operational exposures.'],['Risk profiles','Conservative 5% cap / lambda 2; balanced 10% / 1; aggressive 20% / 0.5. Illustrative risk appetites.'],['SciPy HiGHS MILP','30 s limit; 0.001 (0.1%) gap target. Exact integer lots and sparse shared constraints.'],['Fallback / audit','Feasible greedy if missing or invalid incumbent; independent Decimal recomputation rejects violations.']],[153,CW-153],size=9.3)
source('configs/default.yaml, optimizer.yaml, risk_profiles/; docs/OPTIMIZER_SPEC.md; ADR 0008.')
end()
# 14
begin('Phase 6','Results and budget sensitivity','Verified first historical test cutoff: 20 Sep 2026. Budget sweeps are separate counterfactual plans, not cumulative purchases.')
table(['Default $1M plan','MILP','Constrained greedy'],[['Positions / units','10 / 260','10 / 100'],['Capital committed','$22,373.00','$8,675.90'],['Expected incremental contribution','$19,261.34','$8,137.96'],['Lowest modeled regime profit','$12,329.14','$7,320.50'],['Modeled CVaR loss','$0','$0'],['After locking: synthetic realized proxy','$18,346.50','$8,039.50']],[CW*.46,CW*.27,CW*.27])
sub('Small-budget sweep: expected contribution')
# line chart based on audited CSV, explicit coordinate labels
rows=list(csv.DictReader((ROOT/'docs/evidence/phase_06_sweep-low-v1_summary.csv').open()))
x0=M+48; x1=W-M-12; top=y-10; h=133; bot=top-h
c.setStrokeColor(LINE)
for val in [0,5000,10000,15000,20000]:
    z=bot+val/20000*h;c.line(x0,z,x1,z);c.setFillColor(MUTED);c.setFont(F,8);c.drawRightString(x0-6,z-3,f'${val//1000}k')
coords=[]
for r in rows:
    bu=float(r['budget']);pr=float(r['expected_incremental_profit'])
    xx=x0+bu/30000*(x1-x0);zz=bot+pr/20000*h;coords.append((xx,zz))
c.setStrokeColor(TEAL);c.setLineWidth(2)
for a,b in zip(coords,coords[1:]):c.line(*a,*b)
for xx,zz in coords:c.setFillColor(TEAL);c.circle(xx,zz,3,fill=1,stroke=0)
c.setFont(F,8);c.setFillColor(MUTED)
for val in [0,5000,10000,15000,20000,25000,30000]:c.drawCentredString(x0+val/30000*(x1-x0),bot-14,f'${val//1000}k')
y=bot-24
para('Budget (USD), held-out synthetic snapshot. $5k uses $4,990.98 and projects $4,617.39. At $30k, capital saturates at $22,373; default 250k-3M alternatives are flat because position/size constraints bind. The model does not force spending.')
box('Do not confuse risk limits with guarantees','Conservative $1M cap is $50k versus balanced $100k; allocation identical here because modeled tail loss is zero. The stress replay later demonstrates losses outside stated modeled limits.')
source('evidence/phase_06_preview.json; phase_06_sweep-low-v1_summary.csv; phase_06_evaluation.json; 154 local tests.')
end()
# 15
begin('Phase 7','From allocation to playbook','The report is for human review: proposed buy quantity, timing, acquisition ceiling and explicit exit/review conditions.')
metric([('$5,000','example budget'),('$4,990.98','committed capital'),('6','proposed positions')])
para('Actual saved mixed hotel/flight simulation: $4,559.68 financed flight capital and $431.30 hotel; expected incremental contribution $4,617.392. These high margins reflect hypothetical data and contract assumptions, not a forecast of actual commercial return.')
table(['Sample hotel position','Recorded draft'],[['Market / rate plan','Bhubaneswar / RO, synthetic-hotel-14-00'],['Service date / quantity','2026-11-04 / 10 room-nights'],['Acquisition / financed cost','$42.60 / $43.13 per unit'],['Modeled sale quote / ceiling','$85.80 / $71.19 standalone acquisition price'],['Buy-by review','2026-09-21 at 00:00 UTC'],['Modeled contribution','$325.46; approval required']],[203,CW-203],size=9.4)
sub('Timing and exit policies')
para('24-hour quote-review window, six-hour service buffer, sales checkpoint two days before service and 60% modeled sell-through review threshold. Chosen to make decisions time-limited and reviews operational; not real negotiated deadlines. Standalone price ceiling finds highest cent-valued acquisition cost meeting profit/ROI gates, not independently all portfolio constraints. Re-optimize if quote changes.')
para('Allotment/top-up hotel inquiries (up to five) are unconfirmed and separate from allocated prepaid inventory. JSON is canonical, CSV summarizes positions, ReportLab PDF shares the draft; manifest reconciles source plan and files.')
source('configs/playbook.yaml; docs/PLAYBOOK_SPEC.md; evidence/phase_07_playbook-mixed-v1_*; 172 local tests.')
end()
# 16
begin('Phase 8','Historical replay and stop-loss','An offline chronological ledger tests decisions over time, including what happens to already-committed capital.')
para('At each decision day: settle only matured positions, refresh held-position marks, compute cash and joint projected risk, latch freeze when the loss target is breached, then optimize qualified additions. Run off all holdings to settlement. No duplicate product/service-date purchase; no early release assumed.')
table(['Scenario','Incremental proxy contribution','Meaning'],[['$1M default (local)','$42,996.48','30 buys, 609 units bought / 571 sold.'],['$5k normal MILP (local)','$11,382.51','vs $10,370.96 constrained greedy.'],['$5k stress (local)','-$4,324.42','6 pre-freeze buys; no further buys.'],['$5k stress (Windows)','-$4,328.60','89 frozen days, 62 bought / 8 sold.']],[CW*.34,CW*.30,CW*.36],size=9.3)
sub('Stress walkthrough')
flow([('20 Sep 2026 | Initial simulated acquisition','Capital committed $4,990.98; balanced target $500.'),('21 Sep | Severe stress begins','Demand x0.10 and sale quote x0.50; marked CVaR $4,423.112.'),('Freeze new commitments','Breach > $500: stop new purchases for the remainder of replay.'),('Existing positions mature','No forced refund/early liquidation; final loss exceeds initial target.')])
para('Cash + cost-based commitments = original budget + realized cash profit. Incremental contribution additionally deducts forgone commission. The replay uses matured label proxy settlements, not actual seller transactions. Windows normal $11,340.61 differed from local $11,382.51; freeze behavior reproduced, exact platform equality not established.')
source('configs/replay*.yaml; docs/REPLAY_SPEC.md; evidence/phase_08_*_summary.json; ledger; 188 local tests.')
end()
# 17
begin('Phase 9','Dashboard and API','The application presents stored verified artifacts and permits new simulation drafts without requiring a frontend build server.')
table(['Workspace','How to use it'],[['Portfolio planner','Enter USD budget, risk profile, historical cutoff. Generate plan; inspect quantities, constraints and download PDF.'],['Opportunities','Filter by cutoff, product/city and decision. Inspect quantile forecasts, gate reasons and explanations.'],['Event intelligence','Historical known-at event watchlist and overlapping forecast rows.'],['Live signals','Upcoming provider snapshots and freshness. Review only.'],['Market replay','Choose normal/stress; scrub through dated cash, risk, trades and freeze.'],['Data &amp; evidence','Read source/verification status and local artifacts.']],[158,CW-158])
sub('API design')
table(['Endpoint','Role'],[['GET /health; GET /ready','Process liveness and dependency/write readiness respectively.'],['GET /api/v1/status','Artifact availability.'],['POST /api/v1/plans','Validate input and create atomic review-only run; planner in secure mode.'],['GET /api/v1/plans/{run_id}','Read verified plan and objective/constraint headroom.'],['GET /api/v1/live-events','Read saved SQLite signals. No network on GET.'],['GET /metrics','Protected operational metrics in required mode.']],[225,CW-225],size=9.1)
para('FastAPI/Pydantic provide typed HTTP contracts; Uvicorn serves the process, bundled HTML/CSS/JS avoids Node/CDN requirements. Same-origin browser requests, solver concurrency lock and max 20 saved runs keep local operations bounded. No external ordering endpoint. 198 local tests at Phase 9, Windows evidence 198 plus 9 subtests.')
source('docs/API_SPEC.md; docs/PHASE_09.md; evidence/phase_09_api_receipts.json; src/procure_iq/api and ui.')
end()
# 18
begin('Phase 10 + 10.1','Historical and live event signals','Two separate layers: what was known at the historical decision cutoff, and current provider announcements.')
table(['Signal','Implementation and parameter choices'],[['Historical Event Scout','Join city/service window and known_at <= cutoff. 45-day horizon matches longest forecast lead. Surge reviews at 1.5 demand / 1.2 quote; disruption at 0.75 demand / 0.9 quote. Review thresholds, not causal estimates.'],['PredictHQ Events API','Authenticated event search, 35 km around market centers, 45-day horizon, 50 records/page and max 3 pages. Local rank >=60 triggers review. Bounded query/coverage, no completeness claim.'],['Open-Meteo API','Seven daily forecast days; rain >=25 mm or wind gusts >=50 km/h trigger advisory review. Demo endpoint non-commercial; commercial credentials required.'],['Poll and freshness','Default Bengaluru every 60 min; 12s network timeout, 3 attempts, weather stale 12h, events stale 24h. Balance timeliness and quota; tune for contract.'],['SQLite journal','UTC retrieval, batch status, first-seen and revision IDs, SHA-256, retain successful snapshot on failure; no secrets/raw response body.']],[136,CW-136],size=9.2)
sub('What actually worked')
para('Historical: 87 cutoffs; 136 event-cutoff signals across four visible synthetic events, 432 matching rows, 73 qualified. User Windows verified live PredictHQ Bengaluru batch 21 with 73 records. Later secure auto-fetch log: weather batch 56 count 7, PredictHQ batch 57 count 73, both successful. Local first weather fetch: 105 forecast records across 15 cities.')
box('Separation is deliberate','Historical factors are already model inputs; do not apply them twice. A present-day provider record cannot automatically change a past forecast or prove real uplift. No live supplier prices, commercial entitlement or causal impact validated.')
source('docs/EVENT_SCOUT_SPEC.md; LIVE_FEED_SPEC.md; PHASE_10_1.md; configs/live_events.yaml; user receipt.')
end()
# 19
begin('Phase 11','Explainable recommendations','Explain the forecast, explain the screening decision, and explain the optimizer constraints as three distinct questions.')
table(['Explanation','What the user sees'],[['Forecast drivers','Grouped interventional Shapley attribution over final net-demand P50, quote P50 and cancellation share. Baseline plus signed group effects equals prediction.'],['Screening gates','Actual value vs threshold for feasibility and every economic filter; record immutable reasons. No assertion that a rejected row was purchased.'],['Sensitivity','Fixed minimum lot, central sale/demand; price +/-10%, demand +/-20%, combined downside. Not reranking or allocation.'],['Plan explanation','Expected contribution minus risk penalty; used, limit and headroom for capital, CVaR, positions and exposures. Not proof that a specific constraint caused a choice.']],[162,CW-162])
sub('Why grouped Shapley?')
para('56 inputs partitioned into eight semantic groups (market, calendar/lead, inventory/booking, search, quote, events, prior-year and trailing history). Exact 2^8 = 256 coalitions x four deterministic, matched mature training references = 1,024 hybrid evaluations per explained row. Grouping retains more internal relationships and bounds combinatorial cost; four references are deliberately small, not representative of all markets.')
para('For each group, average marginal prediction differences over all subsets without the group, weighted by 1 / (8 x choose(7, subset size)). Store baseline + contributions = prediction. Deep verifier recomputes the artifact; API reads JSON, never model pickle. Max 32 rows per artifact controls compute; seven default selected rows were generated.')
box('Evidence and limits','All 44,226 ranking gate explanations reconciled. 37,193 feasible sensitivity cases; 7,033 infeasible. Attributions are local/model-relative, not causal, global importance, or measured impact of real events. Standard SHAP/TreeSHAP package is not used.')
source('docs/PHASE_11.md; EXPLAINABILITY_SPEC.md; evidence/phase_11_*; 259 local tests.')
end()
# 20
begin('Phase 12','Security and service controls','Secured localhost pilot: real authentication and authorization, but not enterprise SSO or a public production deployment.')
table(['Implemented control','Why / exact decision'],[['Role-based access','Viewer reads existing drafts. Planner may create new simulated drafts. HTTP 401 missing/invalid auth, 403 disallowed role. Neither may order.'],['Generated access keys','256-bit random values; SHA-256 verifiers and constant-time verification for generated keys only. Plaintext secrets stored separately in ignored private directory. Fail closed if verifier absent.'],['Request safeguards','4,096-byte body limit, origin/type checks; 5 plan attempts / 60s, 20 invalid auth challenges / 60s. Single-process bounded limits, not internet DDoS defense.'],['Audit','Random request ID, UTC, known route, status, role, duration. No token, request body or arbitrary URL. Log retention/export require deployment design.'],['Readiness / metrics','Minimal public health/ready; ready checks verified ranking and real write probe. Planner-only Prometheus text counters/durations, reset on restart.'],['Worker isolation','Secure local launcher starts API and separate poller; does not pass provider secrets to API child. Loopback binding, no raw access logging.']],[145,CW-145],size=9.4)
box('Before the internet','Use approved TLS ingress, real per-user identity/SSO/MFA, scoped access and managed secrets, distributed limits, intrusion monitoring and independent security testing. The current design is intentionally for trusted localhost.')
source('docs/PHASE_12.md; OPERATIONS_RUNBOOK.md; ADR 0014; src/procure_iq/api/{access,operations}.py.')
end()
# 21
begin('Phase 12','Operational evidence','The benchmark verifies a small authenticated localhost read workload, not throughput for planning solves or a production SLA.')
table(['Probe metric','Local Linux','User Windows'],[['GET /api/v1/status','100 requests','100 requests'],['Concurrent clients','4','4'],['HTTP 200 / errors','100 / 0','100 / 0'],['p50 response','255.859 ms','183.369 ms'],['p95 response','333.876 ms','268.397 ms'],['Max response','371.54 ms','300.765 ms'],['Throughput','16.04 req/s','21.31 req/s']],[CW*.42,CW*.29,CW*.29])
sub('Backup verification')
table(['SQLite evidence','Local test records','User Windows'],[['Batches / successful / skipped','17 / 16 / 1','57 / 53 / 4'],['Stored observations','112','1,064'],['Distinct scoped IDs','105','639'],['Backup verification','Passed','Passed']],[CW*.42,CW*.29,CW*.29])
para('Windows server logs: 107 audited HTTP events, anonymous root 401 followed by successful planner reads. Real auto-fetch 73 PredictHQ event records and 7 demo-mode weather observations in latest Bengaluru batches. Forecasts unchanged and execution not authorized.')
para('Linux tests: 275 methods; authenticated actual plan creation, viewer rejection, request limits, verified backup and UI logic tested. No generated credentials in inspected benchmark audit. Windows Phase 12 pytest receipt not provided; Docker engine, remote CI, vulnerability scan, Prometheus scrape and full browser QA remain unverified.')
source('evidence/phase_12_socket_probe.json; phase_12_backup.txt; phase_12_tests.txt; phase_12_windows_reported.json.')
end()
# 22
begin('Production engineering','Deployment and tool choices','Engineering safeguards are implemented or configured; target deployment must prove them with evidence.')
table(['Tool / design','Use and alternative'],[['NumPy + gzip CSV','Seeded simulation; portable artifacts. Parquet/DuckDB/feature store later if measured need.'],['Pandas + scikit-learn/joblib','Tabular training and local bundles. Joblib is executable serialization, trusted artifacts only; registry and signed releases future.'],['SciPy/HiGHS + Decimal','Exact size choices under sparse constraints, independent monetary audit. Greedy fallback, no solver-optimality claim there.'],['SQLite + ReportLab','Atomic local live journal and engine-level backup; PDF decision artifacts. PostgreSQL/object storage only when multi-user scale justifies.'],['Docker/Compose','Nonroot UID 10001, read-only root/input, loopback port, dropped capabilities, bounded CPU/memory, distinct writable drafts, verifier-only mount. Not run here.'],['GitHub Actions + Ruff + pip-audit','CI configured for regression, static checks, dependency audit, build and secured HTTP smoke. Hosted run and vulnerability scan not executed here.'],['Linux runtime pins','26 exact versions match tested local environment and pip check passed. Not hash-pinned or cross-platform locked.'],['Prometheus-compatible endpoint','Bounded route/status counters, duration sum/count; scrape/alert examples supplied but not deployed.']],[149,CW-149],size=9.0)
sub('Testing strategy and recovery')
para('Use exact artifact validation and independent semantic recomputation, use corrupted input fixtures, risk-boundary golden tests, regression and real local socket probes. Preserve .git, .env, .private and data; backup live feed via SQLite engine and verify prior to operator-driven restore. Preserve immutable artifact files. Do not share provider credentials or records without rights.')
source('requirements-runtime-linux.lock; Dockerfile; docker-compose.yml; .github/workflows/ci.yml; docs/OPERATIONS_RUNBOOK.md; evidence/phase_12_runtime_lock.txt.')
end()
# 23
begin('Phase 13 + 14','Run, demonstrate and discuss','Documentation-only Phase 13 preserves Phase 12 runtime. The final rehearsal is an explicit next stage.')
sub('Run on Windows')
code('git clone https://github.com/PruthvirajBPatil11/ProcureIQ.git\ncd ProcureIQ\npy -3.12 -m venv .venv\nSet-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned\n.\\.venv\\Scripts\\Activate.ps1\npython -m pip install -e ".[dev]"\npython -m pytest -v')
para('For a fresh repo, generate world -> features -> train-forecasts -> rank-opportunities -> optimize-portfolio -> generate-playbook -> live-replay -> scout-events -> build-explanations with the explicit trust flag. Use exact step-by-step commands in README and the separate setup guide; copy trusted generated artifacts only to skip retraining.')
code('procure-iq init-access\nprocure-iq serve-live --secure --weather-mode demo')
para('Init only once. Open localhost:8000, use planner key from .private/credentials.json. Token optionally in ignored .env. Stop with Ctrl+C. /ready must succeed for planner operation.')
sub('Split the mentor demonstration')
table(['Person A: data + intelligence','Person B: decisions + operations'],[['Explain business example, synthetic data, sources, feature timing, HGB and interval validation. Show Opportunities and Live signals.','Generate $5k plan, inspect 6-position mixed sample, show playbook, $1M saturation, stress freeze and role/audit/backup controls.'],['Question: Can we acquire approved real booking/quote/search data and point-in-time event archives?','Question: Which contract policies, pilot acceptance metrics, security review and approval process are required?']],[CW/2,CW/2],size=9.1)
box('Both should say this','ProcureIQ is an end-to-end secured local decision-support prototype; it does not execute actual bookings or prove commercial ROI.')
source('README.md; docs/DEMO_SCRIPT.md; docs/OPERATIONS_RUNBOOK.md; docs/PHASE_13.md.')
end()
# 24
begin('Conclusion','What remains before production','All core workflow phases have evidence; real commercial deployment requires separate authorization and validation.')
table(['Gate','Acceptance evidence to obtain'],[['Actual data &amp; contracts','Approved TBO schema, licensed historical bookings, supplier quotes, inventory, search, cancellations/refunds, taxes, commissions and negotiated terms. Validate mapping and timestamp lineage.'],['Model validation','Independent time-based real-data backtest, calibration/coverage by city/lead, drift, leakage checks, business baseline, multiple stress worlds and prospective shadow pilot.'],['Decision safety','Business approval of risk caps, losses, cash/availability, contract exits; explicit human approvals and audited transaction boundary. No automated orders by default.'],['Runtime &amp; security','Target Docker/CI build, vulnerability scan, HTTPS/SSO/MFA, monitoring/restore drills, resource and concurrency load, accessibility and formal real-browser checks.'],['Commercial provider rights','Verify paid/authorized provider terms, retention, attribution, quota and actual coverage. No raw licensed records in Git.']],[145,CW-145],size=9.1)
sub('Evidence register')
para('Primary: repo docs/PHASE_00.md through PHASE_12.md (including 10.1); docs/ENGINEERING_REPORT_LEDGER.md; docs/adr/; docs/evidence/phase_*; configs/*.yaml; docs/OPERATIONS_RUNBOOK.md. The numerical tables in this report are tied to these saved receipts. Local cumulative test history: 25, 47, 67, 85, 100, 126, 154, 172, 188, 198, 214, 240, 249 (auto-fetch), 259, 275.')
para('Public source references already recorded by the project (not raw training data): Hotel Booking Demand, doi.org/10.1016/j.dib.2018.11.126; EaseMyTrip fare listing, kaggle.com/datasets/shubhambathwal/flight-price-prediction; provider docs at docs.predicthq.com/api/events/search-events and open-meteo.com/en/docs; security design references in PHASE_12.md.',size=9.0,leading=13,color=MUTED)
box('Final conclusion','The work solves the engineering challenge of turning timestamped travel observations into testable, explainable procurement drafts under model-based risk limits. It does not establish realized TBO returns, guarantee a maximum loss, or authorize a public/commercial rollout. Phase 14: mentor feedback and demonstration rehearsal.')
end()
assert pageno==TOTAL,pageno
c.save()
print(f'Saved {OUT}: {pageno} pages')
