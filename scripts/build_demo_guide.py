"""Render the fixed Phase 14 demo and viva guide. No pipeline side effects."""
from pathlib import Path
import sys
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor, white
from reportlab.platypus import Paragraph, Table, TableStyle
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from xml.sax.saxutils import escape

ROOT=Path(__file__).resolve().parents[1]
OUT=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'docs/ProcureIQ_Demo_and_Viva_Guide.pdf'
OUT.parent.mkdir(parents=True,exist_ok=True)
fontdir=Path('/usr/share/fonts/truetype/dejavu')
if (fontdir/'DejaVuSans.ttf').exists():
    for k,n in [('Regular','DejaVuSans.ttf'),('Bold','DejaVuSans-Bold.ttf'),('Mono','DejaVuSansMono.ttf')]:
        pdfmetrics.registerFont(TTFont(k,str(fontdir/n)))
    F,B,C='Regular','Bold','Mono'
else:
    F,B,C='Helvetica','Helvetica-Bold','Courier'
pdfmetrics.registerFontFamily(F,normal=F,bold=B,italic=F,boldItalic=B)
W,H=A4; M=43; CW=W-2*M
NAVY=HexColor('#102942'); INK=HexColor('#182A40'); TEAL=HexColor('#087B78')
MUTED=HexColor('#52677B'); PALE=HexColor('#EAF5F4'); GREY=HexColor('#F0F4F7'); LINE=HexColor('#D7E2E9')
c=canvas.Canvas(str(OUT),pagesize=A4)
c.setTitle('ProcureIQ - Demo and viva guide')
c.setAuthor('ProcureIQ project team')
page=0
y=0
def para(s,size=11.2,lead=16.2,after=8,color=INK,font=F):
    global y
    p=Paragraph(s,ParagraphStyle('x',fontName=font,fontSize=size,leading=lead,textColor=color))
    _,h=p.wrap(CW,1000); p.drawOn(c,M,y-h); y-=h+after
def sub(s):
    para(s,size=12.2,lead=17,after=4,color=TEAL,font=B)
def box(title,s):
    global y
    p=Paragraph(s,ParagraphStyle('box',fontName=F,fontSize=11,leading=15.8,textColor=INK))
    _,h=p.wrap(CW-24,1000); hh=h+37
    c.setFillColor(PALE);c.roundRect(M,y-hh,CW,hh,6,stroke=0,fill=1)
    c.setFont(B,10.6);c.setFillColor(TEAL);c.drawString(M+12,y-17,title)
    p.drawOn(c,M+12,y-25-h); y-=hh+10
def tab(headers,rows,widths):
    global y
    def cell(s,b=False):return Paragraph(s,ParagraphStyle('cell',fontName=B if b else F,fontSize=10.2,leading=14.3,textColor=white if b else INK))
    t=Table([[cell(h,True) for h in headers]]+[[cell(s) for s in r] for r in rows],colWidths=widths)
    t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),NAVY),('ROWBACKGROUNDS',(0,1),(-1,-1),[white,GREY]),('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6),('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8)]))
    _,h=t.wrap(CW,1000); t.drawOn(c,M,y-h); y-=h+9
def code(lines):
    global y
    h=14*len(lines)+20
    c.setFillColor(GREY);c.roundRect(M,y-h,CW,h,5,fill=1,stroke=0);c.setFont(C,8.3);c.setFillColor(INK)
    for i,l in enumerate(lines):
        assert pdfmetrics.stringWidth(l,C,8.3)<CW-20,l
        c.drawString(M+10,y-15-i*14,l)
    y-=h+9
def begin(k,t,desc):
    global page,y
    page+=1;c.setFillColor(NAVY);c.rect(0,H-89,W,89,fill=1,stroke=0)
    c.setFont(B,9.5);c.setFillColor(HexColor('#9CE3D7'));c.drawString(M,H-29,'PROCUREIQ   /   '+k.upper())
    c.setFillColor(white);c.setFont(B,21);assert pdfmetrics.stringWidth(t,B,21)<CW
    c.drawString(M,H-61,t);y=H-109
    para(desc,10.5,15,11,MUTED)
def end():
    assert y>=44,(page,y)
    c.setStrokeColor(LINE);c.line(M,35,W-M,35)
    c.setFillColor(MUTED);c.setFont(F,8);c.drawString(M,21,'Demo and viva guide  |  Phase 14  |  19 Dec 2026')
    c.drawRightString(W-M,21,f'{page:02d} / 7');c.showPage()

begin('Meeting plan','Final mentor demonstration','A simple, three-person speaking script and hands-on walkthrough. Aim for 12–15 minutes of demonstration plus five minutes of feedback.')
sub('Opening — speak this in 30 seconds')
para('“We built ProcureIQ, a decision-support platform for B2B travel inventory procurement. It estimates future flight-seat and hotel-room demand, identifies opportunities, and recommends how much inventory could be reserved within a budget and modeled risk limits. It also explains why and lets us replay a stressful market.”')
box('Be honest about scope','This is a verified local pilot using synthetic booking history, not TBO transactions. Live provider observations support advisory review only. The system proposes human-review drafts; it never places a supplier order.')
sub('Who explains what?')
tab(['Presenter / time','Primary responsibility','Show'],[
['Person 1 / 4 min','Problem, data, features and forecasting','Data &amp; evidence; forecast results'],
['Person 2 / 5 min','Ranking, optimization and playbook','Opportunities; Portfolio planner; PDF'],
['Person 3 / 4 min','Risk replay, events, security and limits','Market replay; Event intelligence; Live signals'],
['All / 5 min','Ask for concrete improvements and agree next steps','Feedback template']], [111,234,CW-345])
sub('The whole workflow, in one sentence')
para('Synthetic history → clean, time-aware features → probabilistic forecasts → opportunity screening → constrained quantity allocation → review playbook → risk replay → dashboard and advisory signals.')
sub('Handoff')
para('Each person should understand the complete workflow. Use the engineering report for detailed Phase 0–13 decisions and the setup guide for a fresh clone. This guide assumes three team members, not assigned names.')
end()

begin('Preparation','Before the meeting','Rehearse on the existing laptop and verified generated artifacts. Do not train the model or rebuild the full dataset while the mentor is waiting.')
sub('Preflight in PowerShell')
code(['cd E:\\ProcureIQ','.\\.venv\\Scripts\\Activate.ps1','python -m pytest -v','procure-iq verify-ranking data/processed/opportunities/ranking-v1','procure-iq verify-playbook data/processed/playbooks/playbook-v1','procure-iq verify-replay data/processed/replays/stress-v1','procure-iq verify-event-scout','procure-iq verify-live-feed','procure-iq serve-live --secure --weather-mode demo'])
para('The live-feed check requires an existing journal. If access keys do not exist yet, run <b>procure-iq init-access</b> once. Stop any old server first. Open http://127.0.0.1:8000 and sign in as planner with the generated local key. Do not display credentials or .env.')
sub('Manual browser rehearsal')
para('Check /ready, then navigate all six tabs. Generate the $5,000 plan and open its PDF. Inspect a screened-out opportunity, move the stress day slider, and compare historical event dates. Try viewer in a separate browser profile: plan generation must be disabled. Check layout at the actual presentation resolution.')
sub('If the provider network fails')
para('Keep stored provider observations, disclose timestamps and skipped/stale status. If needed start the secured offline API instead (stop the other server first):')
code(['$env:PROCURE_IQ_AUTH_MODE = "required"','python -m uvicorn procure_iq.api.main:app --host 127.0.0.1 `','  --port 8000 --no-access-log --no-proxy-headers'])
para('The backtick continues the Uvicorn command on the next line. Keep the report, saved playbook and replay receipt open as backup. Press Ctrl+C after finishing; it stops the server or supervised launcher. Do not weaken security to make the demo pass.',size=9.6,lead=13.4)
end()

begin('Presenter 1','Data and machine learning','Explain the business in plain language before talking about algorithms.')
sub('What comes into the system?')
tab(['Input','How and why'],[
['Bookings, searches, prices, cancellations, inventory','Seeded synthetic market. No actual TBO history; permits controlled experiments and known provenance.'],
['Event history','Synthetic historical events with known-at timestamps. Prevents using an announcement before it was known.'],
['Live event / weather','PredictHQ and Open-Meteo snapshots are separate advisory inputs; not a replacement for historical data.']], [180,CW-180])
para('<b>Scale:</b> 730 simulated days, 126 travel products, 1,373,235 booking cohort records and 551,880 market observations. The feature pipeline creates 459,900 rows with 56 inputs.')
sub('Why these models and parameters?')
para('Features cover booking pace, quote, occupancy, searches, capacity, calendar, prior-year data and known events. Check lead times 45, 30, 14, 7 and 3 days to service. Time-based splits with a purge gap prevent future label leakage.')
para('HistGradientBoosting handles nonlinear tabular patterns and missing numeric values efficiently. P10/P50/P90 quantify low, median and high forecasts; calibration uses validation rather than test labels. The seasonal baseline gives a fair simple comparator.')
tab(['Synthetic held-out metric','Baseline','Model'],[['Demand MAE (units)','4.410','2.996'],['Price MAE (USD)','5.335','2.480'],['Price interval coverage','80.92%','88.07%']], [CW-160,80,80])
box('What to say about improvement','“On our synthetic holdout, average demand and price errors fell. That shows the pipeline behaves as intended, but independent actual business data is required to establish commercial accuracy.”')
para('Evidence: docs/PHASE_01.md, PHASE_03.md, PHASE_04.md and phase_04_metrics.json.',size=8.8,lead=12,color=MUTED)
end()

begin('Presenter 2','From forecasts to a plan','Show the decision logic rather than only the dashboard numbers. All cutoffs shown here are historical simulations.')
sub('1. Opportunities')
para('Choose 2026-09-20, All inventory, Qualified. Select the first row f-08-07:2026-10-20:30. Show the forecast quantiles, recorded gates, minimum-lot scenarios and exact grouped attribution for this selected row. Change Screen to Screened out to show why a candidate failed. Ranking is not allocation.')
sub('2. Portfolio planner')
para('Enter budget USD 5,000, Balanced, cutoff 2026-09-20. Click Generate plan. The locally reproduced draft returned:')
tab(['Budget used','Unspent','Positions','Modeled contribution'],[['$4,990.98','$9.02','6','$4,617.392']], [127,94,80,CW-301])
para('The MILP chooses whole-number lots while respecting capital, capacity, concentration and scenario CVaR. It can leave money unused rather than buying weak inventory. Balanced stop-loss target = 10% ($500); conservative 5% and aggressive 20% are illustrative policy inputs, not optimized business thresholds.')
sub('3. Show a position and its PDF')
para('Open the draft playbook and review the hotel example: Bhubaneswar, 10 room-nights for 2026-11-04; $42.60 acquisition cost, $43.13 financed cost, $71.19 standalone acquisition ceiling and about $85.80 expected scenario sale quote. Explain Buy by and exit/review checkpoints.')
box('The decision is a draft','“The optimizer recommends a quantity and maximum review price. A human still has to verify the real supplier price, contract, availability and risk. No supplier transaction is authorized.”')
para('Evidence: docs/OPTIMIZER_SPEC.md, PLAYBOOK_SPEC.md, EXPLAINABILITY_SPEC.md and phase_14_rehearsal.json. Values may differ across solver/runtime builds.',size=8.8,lead=12,color=MUTED)
end()

begin('Presenter 3','Risk, events and operations','A successful demo includes the failure case and limitations, not just a profitable simulated run.')
sub('1. Market replay — stress')
para('Select Stress, wait for verification and move the day slider to 2026-09-21. Projected CVaR is $4,423.112, exceeding the $500 target. New commitments freeze on that date. All subsequent buys are zero; existing contracts still settle. Local final incremental contribution is -$4,324.42.')
box('Risk control does not guarantee a maximum loss','CVaR measures modeled average tail loss, not certain losses. Freezing new buying cannot undo previously committed inventory. This is exactly why the replay demonstrates the stress behavior.')
sub('2. Event intelligence and live signals')
para('Choose 2026-09-29 / Disruption review / Mumbai, then compare 2026-09-28. The event was not yet known the previous day. The historical event is synthetic, not actual news. Live signals: choose Bengaluru and all providers. Show provider status, UTC fetch time and freshness. User Windows logs recorded 73 real PredictHQ events and seven demo-weather records in the latest batches; the local rehearsal had stored weather only.')
para('Live signals do not modify the forecast or optimizer, and a missing token never creates fabricated events.')
sub('3. Operations and safety')
para('FastAPI serves the dashboard; planner/viewer roles protect writes. SQLite stores the live journal with verified backups. The user reported 100/100 successful localhost read requests at concurrency 4, p95 268.397 ms. 275 local tests passed. Docker and CI files are supplied; actual target deployment, scan and browser QA are not yet verified.')
para('Evidence: phase_12_windows_reported.json, phase_14_rehearsal.json and OPERATIONS_RUNBOOK.md.',size=8.8,lead=12,color=MUTED)
end()

begin('Viva','Likely technical questions','All three presenters should be able to answer these without reading code line by line.')
tab(['Question','Short answer'],[
['Why synthetic data?','Real supplier transactions were unavailable. We use controlled market simulation and prove lineage, not actual TBO accuracy.'],
['Why quantiles instead of one prediction?','Procurement involves uncertain sales and prices. A range supports downside scenarios rather than a single number.'],
['Why use 56 inputs?','They cover useful known-at-decision signals. They are design choices, not a claim that all 56 are optimal.'],
['How avoid leakage?','Chronological splits, purged boundary rows and mature prior observations; labels are not decision-time inputs.'],
['Rank vs optimize?','Ranking evaluates feasible minimum lots individually. MILP selects integer quantities jointly under shared limits.'],
['Why CVaR?','It penalizes the average modeled worst-tail loss, not just a profit point estimate. It is not a guaranteed loss cap.'],
['Why does the $1m plan spend little?','Capacity, lot, exposure and risk constraints prevent forced spending. Local example uses $22,373.'],
['Why Shapley groups?','Explain the selected model prediction through grouped input contributions; not causality or global importance.'],
['Does live data retrain the model?','No. Live feeds support separate advisory review; no automatic forecast change or execution.'],
['Is it deployed?','A secured local pilot is verified. Internet deployment, real-data validation, licensing and production security gates remain.']], [165,CW-165])
end()

begin('Feedback and handoff','Ask the mentor','Invite critique and record actionable decisions. No mentor feedback has been collected yet.')
sub('Questions to ask')
para('1. Is this the business decision worth solving, and how do actual procurement managers make it today?')
para('2. Which anonymized historical data and negotiated supplier contract fields can we legally obtain?')
para('3. How should we estimate addressable demand, commissions, financing, cancellations and salvage?')
para('4. Which loss limits, business baselines, profit KPIs and pilot acceptance criteria should we use?')
para('5. How should we incorporate live events, and what commercial provider licenses and approvals are required?')
para('6. Which product, interface, model or deployment improvements should we prioritize?')
sub('Record concrete feedback')
tab(['Recommendation','Owner / due date','Acceptance check'],[['__________________','________________','__________________'],['__________________','________________','__________________'],['__________________','________________','__________________']], [CW*.38,CW*.30,CW*.32])
box('Final validation status','275 local tests and five Node dashboard logic checks passed with actual API payloads. Real-browser QA could not run locally because the Chromium executable was missing. Rehearse visually on the laptop. The complete Phase 12 runtime is retained; Phases 13–14 are documentation/rehearsal.')
para('Remaining gates: real independent business data and pilot validation; legal/provider permissions; target deployment, CI/scans, identity, load and recovery acceptance. Actual mentor review is still pending.',size=9.7,lead=14)
para('Editable record: docs/MENTOR_FEEDBACK_TEMPLATE.md. Detailed report and setup guide remain bundled.',size=8.8,lead=12,color=MUTED)
end()
assert page==7
c.save()
print(OUT)
