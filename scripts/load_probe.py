"""Bounded loopback-only HTTP read benchmark; no external services or mutations."""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import json
import math
from pathlib import Path
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def run(port, requests, concurrency, path, credentials=None):
    if not (1 <= port <= 65535 and 1 <= requests <= 200 and 1 <= concurrency <= 8):
        raise ValueError("bounded loopback load only: 1..200 requests, 1..8 workers")
    if path not in ("/health","/ready","/api/v1/status"):
        raise ValueError("only fixed read endpoints are supported")
    auth = {}
    if credentials:
        key=json.loads(credentials.read_text(encoding="utf-8"))["planner"]
        auth={"Authorization":"Basic "+base64.b64encode(("planner:"+key).encode()).decode()}
    url=f"http://127.0.0.1:{port}{path}"
    def measure(_):
        start=perf_counter()
        try:
            with build_opener(ProxyHandler({}),NoRedirect()).open(Request(url,headers=auth),timeout=15) as response:
                response.read()
                status=response.status
        except HTTPError as exc:
            status=exc.code
        except (URLError,OSError):
            status="connection_error"
        return (status,(perf_counter()-start)*1000)
    warm=measure(None)
    start=perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        results=list(pool.map(measure,range(requests)))
    elapsed=perf_counter()-start
    lats=sorted(v for _,v in results)
    percentile=lambda q: round(lats[max(0,math.ceil(q*len(lats))-1)],3)
    statuses=Counter(str(s) for s,_ in results)
    return {"endpoint":path,"warmup_status":warm[0],"warmup_ms":round(warm[1],3),
            "requests":requests,"concurrency":concurrency,"status_counts":dict(statuses),
            "errors":requests-statuses.get("200",0),"p50_ms":percentile(.5),
            "p95_ms":percentile(.95),"max_ms":round(lats[-1],3),
            "requests_per_second":round(requests/elapsed,2)}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8000)
    parser.add_argument("--requests",type=int,default=100)
    parser.add_argument("--concurrency",type=int,default=4)
    parser.add_argument("--path",choices=("/health","/ready","/api/v1/status"),default="/api/v1/status")
    parser.add_argument("--credentials",type=Path)
    args=parser.parse_args()
    result=run(args.port,args.requests,args.concurrency,args.path,args.credentials)
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result["errors"]==0 and result["warmup_status"]==200 else 1)
