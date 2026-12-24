"""Run a real loopback Uvicorn process against isolated persistent state."""
import base64
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4
from procure_iq.manager.backups import snapshot_ledger, inspect_backup

ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    env=os.environ|{"PROCURE_IQ_ROOT":str(ROOT),"PROCURE_IQ_STATE_DIR":str(root/"state"),
                     "PROCURE_IQ_EVENTS_DB":str(root/"events.sqlite3"),
                     "PYTHONPATH":str(ROOT/"src"),"OPENBLAS_NUM_THREADS":"2","GROQ_API_KEY":"","PREDICTHQ_TOKEN":""}
    def start():
        return subprocess.Popen([sys.executable,"-m","uvicorn","procure_iq.api.main:create_app","--factory",
                                  "--host","127.0.0.1","--port",str(port),"--no-proxy-headers","--no-access-log"],
                                  cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    def stop(process):
        process.terminate()
        try:process.wait(timeout=8)
        except subprocess.TimeoutExpired:process.kill();process.wait()
    process=start()
    base=f"http://127.0.0.1:{port}"
    try:
        def req(path,body=None,auth=True,expected=200):
            headers={}
            if auth:headers["Authorization"]="Basic "+base64.b64encode(("planner:"+password).encode()).decode()
            if body is not None:
                headers["Content-Type"]="application/json"
                body=json.dumps(body).encode()
            try:
                with urlopen(Request(base+path,data=body,headers=headers),timeout=30) as r:
                    code=r.status;data=r.read()
            except HTTPError as e:code=e.code;data=e.read()
            assert code==expected,(path,code,data[:200])
            return data
        for _ in range(100):
            try:
                req("/health",auth=False);break
            except (URLError,OSError):time.sleep(.15)
        else:raise RuntimeError("Server did not start")
        password=json.loads((root/"state/access/credentials.json").read_text())["planner"]
        req("/ready",auth=False)
        req("/",auth=False,expected=401)
        page=req("/")
        assert b"Inventory &amp; Pricing" in page and b"Legacy" not in page
        for name in ("manager.css","manager.js","india-boundary.js"):req("/assets/"+name)
        req("/api/v1/status",expected=404)
        def post(path,body,expected=201):return json.loads(req("/api/v2"+path,body|{"request_id":uuid4().hex},expected=expected))
        post("/budget",{"budget":"100000"})
        context=json.loads(req("/api/v2/market-context?horizon=monthly"))
        assert len(context["markers"])==15
        events=json.loads(req("/api/v2/signals?horizon=monthly"))
        plan=post("/buying/plans",{"budget":"100000","horizon":"monthly","city":"all","profile":"balanced"})
        assert plan["positions"],plan["solver_status"]
        receipt=post("/buying/plans/"+plan["plan_id"]+"/approve",{"confirmed":True})
        inventory=json.loads(req("/api/v2/inventory?status=active"))["records"]
        assert len(inventory)==len(receipt["lot_ids"])
        lot=inventory[0]
        post("/inventory/"+lot["id"]+"/price",{"version":lot["version"],"ask":"5000","reason":"Smoke price review"},200)
        post("/inventory/"+lot["id"]+"/settlements",{"version":lot["version"]+1,"units":1,"unit_revenue":"5000","fees":"50","reason":"Smoke recorded sale"},200)
        perf=json.loads(req("/api/v2/performance"))
        summary=json.loads(req("/api/v2/summary"))
        verified=json.loads(req("/api/v2/verify"))
        audit=json.loads(req("/api/v2/audit?action=purchase"))
        assert perf["metrics"]["realized_net_paise"]==summary["realized_net_paise"]==verified["realized_net_paise"]
        assert audit["total"]==len(receipt["lot_ids"])
        ops=json.loads(req("/api/v2/operations"))
        assert ops["status"]=="ready" and not ops["execution_authorized"]
        assert b"procureiq_http_requests_total" in req("/metrics")
        reference=json.loads(req("/api/v2/validation"))
        assert reference["commercial_validated"] is False
        snap=root/"backup.sqlite3"
        backup=snapshot_ledger(root/"state/ledger.sqlite3",snap)
        assert inspect_backup(snap)==verified
        stop(process);process=start()
        for _ in range(100):
            try:
                req("/health",auth=False);break
            except (URLError,OSError):time.sleep(.15)
        else:raise RuntimeError("Server did not restart")
        req("/ready",auth=False)
        assert json.loads(req("/api/v2/verify"))==verified
        assert json.loads((root/"state/access/credentials.json").read_text())["planner"]==password
        print(json.dumps({"status":"passed","restart_verified":True,"backup_verified":True,
                          "backup_sha256":backup["sha256"],"operations_status":ops["status"],"metrics_verified":True,
                          "historical_reference_verified":True,"http_server":"uvicorn","markets":len(context["markers"]),
                          "upcoming_signals":events["total"],"approved_lots":len(receipt["lot_ids"]),
                          "capital_paise":receipt["capital_paise"],"remaining_cash_paise":summary["available_cash_paise"],
                          "realized_paise":summary["realized_net_paise"],"verified_entries":verified["journal_entries"],
                          "legacy_route":"404","provider_calls":False,"execution_authorized":False},indent=2))
    finally:
        stop(process)
