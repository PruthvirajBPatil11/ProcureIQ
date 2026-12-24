"""CLI: build, verify, and expand synthetic commercial history to individual events."""
import argparse
from datetime import date
import json
from pathlib import Path

from procure_iq.manager.commercial_history import START,END,generate,verify,export_events

ROOT=Path(__file__).resolve().parents[1]
DEFAULT=ROOT/"datasets/commercial_history/v1"

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    b=sub.add_parser("build");b.add_argument("--out",type=Path,default=DEFAULT);b.add_argument("--start",type=date.fromisoformat,default=START);b.add_argument("--end",type=date.fromisoformat,default=END)
    v=sub.add_parser("verify");v.add_argument("--dataset",type=Path,default=DEFAULT)
    e=sub.add_parser("events");e.add_argument("--dataset",type=Path,default=DEFAULT);e.add_argument("--out",type=Path,required=True);e.add_argument("--start",type=date.fromisoformat);e.add_argument("--end",type=date.fromisoformat)
    a=p.parse_args()
    result=generate(ROOT,a.out,a.start,a.end) if a.command=="build" else verify(a.dataset) if a.command=="verify" else export_events(a.dataset,a.out,a.start,a.end)
    print(json.dumps(result,indent=2,sort_keys=True))

if __name__=="__main__":main()
