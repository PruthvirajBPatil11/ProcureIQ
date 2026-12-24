"""Run the H6 isolated procurement policy backtest using the full local H1 archive."""
import argparse
import json
from pathlib import Path

from procure_iq.manager.replay import BUDGET, run

ROOT=Path(__file__).resolve().parents[1]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history",type=Path,default=ROOT/"datasets/commercial_history/v1")
    parser.add_argument("--model",type=Path,default=ROOT/"datasets/manager_forecast/v2")
    parser.add_argument("--out",type=Path,default=ROOT/"data/replay/h6-report.json")
    parser.add_argument("--budget-paise",type=int,default=BUDGET)
    args=parser.parse_args()
    report=run(ROOT,args.history,args.model,budget=args.budget_paise)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    tmp=args.out.with_suffix(args.out.suffix+".tmp")
    tmp.write_text(json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+"\n",encoding="utf-8")
    tmp.replace(args.out)
    print(f"Report: {args.out}")

if __name__=="__main__":main()
