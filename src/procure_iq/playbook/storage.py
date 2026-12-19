"""Atomic publication and deep source reconciliation for playbook artifacts."""
import csv
from datetime import datetime
from decimal import Decimal
import json
from pathlib import Path
import shutil
import tempfile

import reportlab

from procure_iq.data.simulator.storage import json_digest
from procure_iq.data.sources.priors import hash_file
from procure_iq.pipelines.plan import write_json
from procure_iq.playbook.builder import build_document
from procure_iq.playbook.render_pdf import render_playbook
from procure_iq.playbook.schema import PlaybookDocument
from procure_iq.playbook.settings import PlaybookSettings

ARTIFACTS = ("playbook.json","positions.csv","playbook.pdf")
FIELDS = ("row_id","product_id","product_type","city","supplier","route","rate_plan","departure_hour",
          "service_date","proposed_units","minimum_lot","remaining_capacity","unit_acquisition_cost",
          "financed_unit_cost","committed_capital","acquisition_price_ceiling","buy_by","timing_status",
          "expected_sale_quote","expected_incremental_profit","expected_sell_through",
          "full_sell_through_scenario_weight","modeled_loss_scenario_weight","worst_regime_profit",
          "approval_required")


def csv_rows(document: PlaybookDocument) -> list[dict]:
    return [{k:"" if value is None else str(value)
             for k,value in p.model_dump(mode="json").items() if k in FIELDS}
            for p in document.positions]


def publish_playbook(plan_dir: Path, output: Path, settings: PlaybookSettings, *,
                     budget: Decimal | None = None, generated_at: datetime | None = None) -> dict:
    if output.exists():
        raise FileExistsError(f"output already exists: {output}; choose a new directory")
    document = build_document(plan_dir,settings,budget=budget,generated_at=generated_at)
    output.parent.mkdir(parents=True,exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".playbook-",dir=output.parent))
    try:
        write_json(temp/"playbook.json",document.model_dump(mode="json"))
        with (temp/"positions.csv").open("w",encoding="utf-8",newline="") as handle:
            writer = csv.DictWriter(handle,fieldnames=FIELDS,lineterminator="\n")
            writer.writeheader()
            writer.writerows(csv_rows(document))
        render_playbook(document,temp/"playbook.pdf")
        manifest = {
            "status":"completed","schema_version":1,"provenance":"synthetic_not_tbo",
            "plan_id":document.lineage.plan_id,"config_hash":document.lineage.config_hash,
            "review_policy":settings.model_dump(mode="json"),"review_policy_hash":settings.fingerprint,
            "budget":str(document.budget),"currency":document.currency,"observed_at":document.observed_at.isoformat(),
            "generated_at":document.generated_at.isoformat(),"positions":len(document.positions),
            "hotel_alternatives":len(document.hotel_alternatives),"execution_authorized":False,
            "renderer":f"reportlab-{reportlab.Version}",
            "files":{n:{"bytes":(temp/n).stat().st_size,"sha256":hash_file(temp/n)} for n in ARTIFACTS},
        }
        manifest["playbook_id"] = json_digest(manifest)
        write_json(temp/"playbook_manifest.json",manifest)
        verify_playbook(temp,plan_dir)
        # Recheck before rename to avoid overwrite of an existing destination.
        if output.exists():
            raise FileExistsError(f"output already exists: {output}")
        temp.rename(output)
        return manifest
    except BaseException:
        shutil.rmtree(temp,ignore_errors=True)
        raise


def verify_playbook(output: Path, plan_dir: Path) -> dict:
    """Verify hashes and regenerate semantic JSON/CSV from the original deep-verified plan."""
    m = json.loads((output/"playbook_manifest.json").read_text(encoding="utf-8"))
    ident = m.pop("playbook_id")
    if (json_digest(m)!=ident or m["schema_version"]!=1 or m["provenance"]!="synthetic_not_tbo"
            or m["status"]!="completed" or m["execution_authorized"] is not False
            or set(m["files"])!=set(ARTIFACTS)):
        raise ValueError("playbook manifest fingerprint or schema mismatch")
    for name,info in m["files"].items():
        path = output/name
        if path.stat().st_size!=info["bytes"] or hash_file(path)!=info["sha256"]:
            raise ValueError(f"playbook artifact integrity mismatch: {name}")
    settings = PlaybookSettings.model_validate(m["review_policy"])
    if settings.fingerprint != m["review_policy_hash"]:
        raise ValueError("playbook review policy fingerprint mismatch")
    document = PlaybookDocument.model_validate_json((output/"playbook.json").read_text(encoding="utf-8"))
    regenerated = build_document(plan_dir,settings,budget=Decimal(m["budget"]),
                                 generated_at=datetime.fromisoformat(m["generated_at"]))
    if (regenerated != document or document.lineage.plan_id != m["plan_id"]
            or document.lineage.config_hash != m["config_hash"]
            or document.currency != m["currency"] or document.observed_at.isoformat()!=m["observed_at"]
            or document.generated_at.isoformat()!=m["generated_at"]
            or len(document.positions)!=m["positions"] or len(document.hotel_alternatives)!=m["hotel_alternatives"]):
        raise ValueError("playbook source/position reconciliation mismatch")
    with (output/"positions.csv").open(encoding="utf-8",newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != list(FIELDS) or list(reader)!=csv_rows(document):
            raise ValueError("playbook position CSV reconciliation mismatch")
    # Inspect PDF signature and EOF in addition to byte identity. This is not independent
    # semantic PDF attestation; render/layout is checked in release evidence.
    pdf = output/"playbook.pdf"
    with pdf.open("rb") as handle:
        if handle.read(5)!=b"%PDF-":
            raise ValueError("playbook PDF invalid header")
        handle.seek(max(0,pdf.stat().st_size-1024))
        if not handle.read().rstrip().endswith(b"%%EOF"):
            raise ValueError("playbook PDF invalid trailer")
    return {"status":"verified","playbook_id":ident,"plan_id":m["plan_id"],"files":len(ARTIFACTS),
            "positions":len(document.positions),"hotel_alternatives":len(document.hotel_alternatives),
            "source_deep_verified":True,"json_csv_reconciled":True,
            "pdf_hash_verified":True,"execution_authorized":False}
