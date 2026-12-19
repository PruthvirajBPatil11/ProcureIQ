"""Readable, deterministic ReportLab layout for the review-only playbook."""
from datetime import datetime
from decimal import Decimal
from html import escape
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak,
)

from procure_iq.playbook.schema import PlaybookDocument, ReviewTrigger

NAVY = colors.HexColor("#123047")
TEAL = colors.HexColor("#087D78")
MUTED = colors.HexColor("#536979")
LIGHT = colors.HexColor("#EBF4F4")
RULE = colors.HexColor("#D7E2E8")
INK = colors.HexColor("#203040")
MARGIN = 42
WIDTH = A4[0] - 2*MARGIN
STYLES = {
    "title": ParagraphStyle("title",fontName="Helvetica-Bold",fontSize=25,leading=29,textColor=NAVY,spaceAfter=8),
    "heading": ParagraphStyle("heading",fontName="Helvetica-Bold",fontSize=14,leading=17,textColor=NAVY,spaceBefore=11,spaceAfter=6,keepWithNext=True),
    "body": ParagraphStyle("body",fontName="Helvetica",fontSize=10,leading=14,textColor=INK,spaceAfter=5),
    "small": ParagraphStyle("small",fontName="Helvetica",fontSize=8.5,leading=11,textColor=MUTED,spaceAfter=3),
    "cell": ParagraphStyle("cell",fontName="Helvetica",fontSize=8.8,leading=11.5,textColor=INK),
    "head": ParagraphStyle("head",fontName="Helvetica-Bold",fontSize=8.8,leading=11.5,textColor=colors.white),
    "kpi": ParagraphStyle("kpi",fontName="Helvetica-Bold",fontSize=17,leading=20,textColor=NAVY),
    "label": ParagraphStyle("label",fontName="Helvetica",fontSize=8.5,leading=11,textColor=MUTED),
}


def para(value, style="body") -> Paragraph:
    return Paragraph(escape(str(value)).replace("\n","<br/>"),STYLES[style])


def money(value: Decimal | None, currency: str) -> str:
    return "Not available" if value is None else f"{currency} {value:,.2f}"


def utc_text(value: datetime | None) -> str:
    return "No review window" if value is None else value.strftime("%d %b %Y %H:%M UTC")


def table(headers, rows, widths) -> Table:
    cells = [[para(v,"head") for v in headers]] + [[para(v,"cell") for v in row] for row in rows]
    t = Table(cells,colWidths=widths,repeatRows=1,hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),NAVY),("VALIGN",(0,0),(-1,-1),"TOP"),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#F1F5F7")]),
        ("LINEBELOW",(0,0),(-1,0),.8,TEAL),("LINEBELOW",(0,1),(-1,-1),.25,RULE),
        ("LEFTPADDING",(0,0),(-1,-1),7),("RIGHTPADDING",(0,0),(-1,-1),7),
        ("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5),
    ]))
    return t


def kpis(items) -> Table:
    t = Table([[para(label,"label") for label,_ in items],
               [para(value,"kpi") for _,value in items]],colWidths=[WIDTH/len(items)]*len(items))
    t.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,-1),LIGHT),("VALIGN",(0,0),(-1,-1),"TOP"),
        ("TOPPADDING",(0,0),(-1,0),10),("BOTTOMPADDING",(0,1),(-1,1),12),
        ("LEFTPADDING",(0,0),(-1,-1),10),("RIGHTPADDING",(0,0),(-1,-1),8),
    ]))
    return t


def trigger_condition(trigger: ReviewTrigger) -> str:
    value = trigger.threshold
    if isinstance(value,datetime):
        display = utc_text(value)
    elif trigger.unit == "fraction":
        display = f"{value:.1%}"
    elif trigger.unit == "units":
        display = f"{value:.0f} units"
    else:
        display = f"{value:,.2f}"
    text = f"{trigger.metric.replace('_',' ')} {trigger.operator} {display}"
    if trigger.evaluate_from:
        text += f"\nFrom {utc_text(trigger.evaluate_from)}"
    return text


def header_footer(canvas, doc):
    canvas.saveState()
    width,height = A4
    canvas.setStrokeColor(TEAL)
    canvas.setLineWidth(2)
    canvas.line(MARGIN,height-32,width-MARGIN,height-32)
    canvas.setFont("Helvetica-Bold",9)
    canvas.setFillColor(NAVY)
    canvas.drawString(MARGIN,height-23,"PROCUREIQ  /  PROCUREMENT REVIEW")
    canvas.setFont("Helvetica",8)
    canvas.setFillColor(MUTED)
    canvas.drawRightString(width-MARGIN,height-23,"SYNTHETIC - NOT AUTHORIZED")
    canvas.setStrokeColor(RULE)
    canvas.line(MARGIN,37,width-MARGIN,37)
    canvas.setFont("Helvetica",8)
    canvas.drawString(MARGIN,23,"Historical scenario draft | no purchase or live risk monitoring")
    canvas.drawRightString(width-MARGIN,23,f"Page {doc.page}")
    canvas.restoreState()


def render_playbook(document: PlaybookDocument, output: Path) -> None:
    """Render summary, review controls, per-position detail, and assumptions."""
    cur = document.currency
    def fmt(value):
        return money(value,cur)
    story = [
        para("Procurement playbook","title"),
        para(f"Decision snapshot: {utc_text(document.observed_at)} | Profile: {document.risk_profile.title()}","body"),
        para(f"Generated {utc_text(document.generated_at)}. Historical synthetic plan. "
             "All proposals require fresh inputs and human approval; execution is not authorized.","small"),
        Spacer(1,7),
        kpis([("Budget",fmt(document.budget)),("Capital committed",fmt(document.capital_used)),
              ("Mean incremental profit",fmt(document.expected_incremental_profit))]),
        Spacer(1,7),
        kpis([("Unused capital",fmt(document.unspent_capital)),("Modeled CVaR loss",fmt(document.risk.modeled_cvar_loss)),
              ("Modeled stop-loss cap",fmt(document.risk.stop_loss_target))]),
        para("Allocation summary","heading"),
        para(f"{len(document.positions)} positions / {sum(p.proposed_units for p in document.positions)} units. "
             f"Hotels: {fmt(document.capital_by_type['hotel'])}; flights: {fmt(document.capital_by_type['flight'])}. "
             f"Worst modeled regime contribution: {fmt(document.risk.worst_regime_profit)}."),
    ]
    rows = [(p.product_id,p.route or f"{p.city} / {p.rate_plan}",str(p.service_date),str(p.proposed_units),
             f"{p.unit_acquisition_cost:,.2f}",f"{p.committed_capital:,.2f}")
            for p in document.positions]
    if rows:
        story.append(table(["Product","Route / city & plan","Service date","Units",
                            f"Unit ({cur})",f"Capital ({cur})"],rows,[81,123,78,39,78,WIDTH-399]))
    else:
        story.append(para("No pre-buy positions selected. Do not commit capital."))
    story += [
        para("Alternative portfolios","heading"),
        table(["Alternative","Positions / units",f"Capital ({cur})",f"Mean contribution ({cur})"],
              [(a.kind.replace("_"," "),f"{a.positions} / {a.units}",f"{a.capital_used:,.2f}",
                f"{a.expected_incremental_profit:,.2f}") for a in document.alternative_portfolios],
              [155,90,122,WIDTH-367]),
        para("Alternatives are mutually exclusive. Profit is incremental to ordinary commission revenue. "
             "Displayed amounts are rounded; exact Decimal values are in JSON.","small"),
        PageBreak(),para("Review and approval controls","title"),
        para(f"Solver: {document.solver_status.replace('_',' ')}. "
             f"Reported gap: {document.solver_gap:.3%}." if document.solver_gap is not None
             else f"Solver: {document.solver_status.replace('_',' ')}. Gap not reported."),
        para(f"Modeled CVaR at {document.risk.cvar_alpha:.0%}: {fmt(document.risk.modeled_cvar_loss)}; "
             f"headroom {fmt(document.risk.modeled_headroom)}. "
             f"{document.risk.unique_regimes} illustrative regimes represent "
             f"{document.risk.weighted_scenarios:,} weighted instances. "
             "Zero modeled loss is not a guarantee of zero real loss."),
        para("Capital and concentration","heading"),
        para(f"Active positions: {len(document.positions)}/{document.max_active_positions}. "
             + "; ".join(f"{k.title()} cap {fmt(v)}" for k,v in document.exposure_limits.items())
             + ". All caps are relative to the full budget.","small"),
        para("Largest modeled capital exposures: "
             + ("; ".join(f"{k.replace(':', ' / ')} {fmt(v)}" for k,v in
                         sorted(document.exposures.items(), key=lambda x:(-x[1],x[0]))[:3])
                or "none") + ". Complete exposure list in JSON.","small"),
        para("Portfolio risk triggers (not monitored)","heading"),
        table(["Condition","Proposed action"],[(trigger_condition(t),t.explanation)
              for t in document.risk.portfolio_triggers],[WIDTH*.43,WIDTH*.57]),
        para("Human approval checklist","heading"),
    ]
    for idx,check in enumerate(document.approval_checklist,1):
        story.append(para(f"{idx}. {check}","small"))
    story.append(para("Hotel inquiries (unconfirmed terms)","heading"))
    if document.hotel_alternatives:
        story.append(table(["Hotel / city","Stay / rate","Indicative units","Modes to ask about"],
                           [(f"{a.product_id}\n{a.city}",f"{a.service_date} / {a.rate_plan}",
                             a.indicative_request_units,", ".join(a.modes_to_inquire_about))
                            for a in document.hotel_alternatives],[150,134,80,WIDTH-364]))
    else:
        story.append(para("No hotel inquiries meet the configured indicative screening rules."))
    story.append(para("Non-binding requests only. Neither availability nor payment/release terms are verified; "
                      "do not add these quantities to the optimized allocation.","small"))
    for i,p in enumerate(document.positions,1):
        story += [
            PageBreak(),para(f"Position {i} | {p.product_id}","title"),
            para(f"{p.product_type.title()}  /  {p.city}  /  Supplier: {p.supplier}"),
            para(f"Service {p.service_date} | {p.route or p.rate_plan}"+
                 (f" | departure hour {p.departure_hour:02d} (synthetic)" if p.departure_hour is not None else "")),
            kpis([("Proposed units",str(p.proposed_units)),("Effective capital",fmt(p.committed_capital)),
                  ("Mean contribution",fmt(p.expected_incremental_profit))]),
            para("Purchase review terms","heading"),
            table(["Item","Value"],[
                ("Acquisition / financed unit cost",f"{fmt(p.unit_acquisition_cost)} / {fmt(p.financed_unit_cost)}"),
                ("Standalone acquisition ceiling",fmt(p.acquisition_price_ceiling)),
                ("Review deadline (buy-by policy)",utc_text(p.buy_by)),
                ("Expected scenario sale quote",fmt(p.expected_sale_quote)),
                ("Expected sell-through / full-sale weight",f"{p.expected_sell_through:.1%} / {p.full_sell_through_scenario_weight:.1%}"),
                ("Worst modeled profit / loss weight",f"{fmt(p.worst_regime_profit)} / {p.modeled_loss_scenario_weight:.1%}"),
            ],[232,WIDTH-232]),
            para("Why this position was selected","heading"),
        ]
        for driver in p.reason_top_drivers:
            story.append(para(driver,"small"))
        story += [
            para("Review / proposed exit triggers","heading"),
            table(["Condition","Action"],[(trigger_condition(t),t.explanation) for t in p.exit_triggers],
                  [WIDTH*.43,WIDTH*.57]),
            para("Scenario weights are not calibrated probabilities. The ceiling is a standalone hurdle, "
                 "not a portfolio-safe offer. Every change requires re-optimization; no automatic action.","small"),
        ]
    story += [PageBreak(),para("Assumptions and traceability","title"),para("Model and policy assumptions","heading")]
    for item in document.assumptions:
        story.append(para(item,"small"))
    story.append(para("Data sources","heading"))
    for item in document.data_sources:
        story.append(para(item,"small"))
    story.append(para("Source identities (SHA-256)","heading"))
    story.append(table(["Identity","Fingerprint"],[(k.replace("_"," "),v) for k,v in document.lineage.model_dump().items()],
                       [126,WIDTH-126]))
    doc = SimpleDocTemplate(str(output),pagesize=A4,leftMargin=MARGIN,rightMargin=MARGIN,
                            topMargin=48,bottomMargin=49,title="ProcureIQ procurement playbook",
                            author="ProcureIQ",invariant=1)
    doc.build(story,onFirstPage=header_footer,onLaterPages=header_footer)
