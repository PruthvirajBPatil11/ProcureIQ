"""Static UI contract checks; not a real-browser visual test."""
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

STATIC=Path(__file__).resolve().parents[2]/"src/procure_iq/ui/static"


class Markup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids=[]
        self.pages=[]
        self.panels=[]
        self.inline=[]
        self.tags_by_id={}
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if "id" in a:
            self.ids.append(a["id"])
            self.tags_by_id[a["id"]]=tag
        if "data-page" in a:self.pages.append(a["data-page"])
        if a.get("class")=="page":self.panels.append(a["id"])
        self.inline.extend(k for k in a if k=="style" or k.startswith("on"))
        if tag=="script" and not a.get("src"):self.inline.append("script")


class ManagerUIContractTests(unittest.TestCase):
    def test_navigation_and_static_references(self):
        parser=Markup();parser.feed((STATIC/"manager.html").read_text())
        self.assertEqual(len(parser.ids),len(set(parser.ids)))
        self.assertEqual(set(parser.pages),{"home","buying","inventory","audit","performance"})
        self.assertEqual(set(parser.panels),{"page-"+p for p in parser.pages})
        self.assertEqual(parser.inline,[])
        js=(STATIC/"manager.js").read_text()
        references=set(re.findall(r'\$\("([\w-]+)"\)|\btext\("([\w-]+)"',js))
        self.assertFalse({x or y for x,y in references}-set(parser.ids))
        self.assertNotIn(".innerHTML",js)
        self.assertNotIn("/api/v1",js)
        self.assertNotIn("Legacy", (STATIC/"manager.html").read_text())
        self.assertNotIn("purchase-form",(STATIC/"manager.html").read_text())
        self.assertNotIn("saved-buying",(STATIC/"manager.html").read_text())
        self.assertIn("/assets/manager.js",(STATIC/"manager.html").read_text())
        self.assertIn("/assets/manager.css",(STATIC/"manager.html").read_text())

    def test_purchase_card_layout_contract(self):
        parser=Markup();parser.feed((STATIC/"manager.html").read_text())
        self.assertEqual(parser.tags_by_id["plan-rows"],"div")
        self.assertEqual(parser.tags_by_id["toggle-reasons"],"button")
        self.assertIn("plan-count",parser.ids)
        self.assertIn("confirm-buying",parser.ids)
        self.assertIn("approve-buying",parser.ids)
        js=(STATIC/"manager.js").read_text()
        self.assertIn('renderPurchases(p);',js)
        self.assertIn('el("details",undefined,"purchase-reason")',js)
        self.assertIn('r.worst_position_loss_paise',js)
        self.assertIn('querySelector(".why")',js)
        self.assertIn('renderReasons(reasons,r,r.explanation)',js)
        self.assertIn('renderPortfolio(p);',js)
        self.assertIn('renderSupplier(p);',js)

    def test_manager_buying_uses_one_automatic_workflow(self):
        html=(STATIC/"manager.html").read_text()
        parser=Markup();parser.feed(html)
        for obsolete in ("forecast-mode","supplier-strategy","event-sensitivity","event-sensitivity-note"):
            self.assertNotIn(obsolete,parser.ids)
        self.assertIn("plan-budget",parser.ids)
        self.assertIn("calendar-city",parser.ids)
        self.assertIn("plan-profile",parser.ids)
        self.assertIn("confirm-buying",parser.ids)  # explicit approval is mandatory
        self.assertIn("History-based ML",html)
        js=(STATIC/"manager.js").read_text()
        self.assertIn('forecast_mode:"advanced",event_sensitivity:true,supplier_strategy:true',js)
        self.assertIn('managerPlanPayload(f,state.horizon',js)
        self.assertNotIn('f.get("forecast_mode")',js)
