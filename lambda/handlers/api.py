"""HTTP API: upload links, statement analysis, sample investors and saved reports.

Privacy: the uploaded PDF is deleted from S3 the moment it has been read,
the password is used once in memory and never logged or stored, and the
saved report holds no name, PAN, email, phone, address or folio number.
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

from handlers.common import body_of, load_report, log, metric, response, save_report
from hisaab.data import fund_pairs, nav_history, parse_nav
from hisaab.model import Portfolio
from hisaab.report import build_report

s3 = boto3.client("s3")
UPLOAD_BUCKET = os.environ.get("UPLOAD_BUCKET", "")
DATA_BUCKET = os.environ.get("DATA_BUCKET", "")
SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples"
SAMPLES = {"priya", "rakesh", "ananya"}
KEY_RE = re.compile(r"^uploads/[A-Za-z0-9-]{36}\.pdf$")
MAX_BYTES = 10 * 1024 * 1024

_nav_cache: dict = {"at": 0.0, "nav": None}


def index_nav():
    """Nifty 50 index fund NAVs: the nightly refreshed copy in S3 if there is one, else the bundled file."""
    if _nav_cache["nav"] is not None and time.time() - _nav_cache["at"] < 3600:
        return _nav_cache["nav"]
    nav = None
    if DATA_BUCKET:
        try:
            raw = s3.get_object(Bucket=DATA_BUCKET, Key="nav/120716.json")["Body"].read()
            nav = parse_nav(json.loads(raw))
        except Exception:  # noqa: BLE001 - fall back to the bundled copy
            nav = None
    _nav_cache.update(at=time.time(), nav=nav or nav_history())
    return _nav_cache["nav"]


def upload(_body: dict) -> dict:
    key = f"uploads/{uuid.uuid4()}.pdf"
    post = s3.generate_presigned_post(
        UPLOAD_BUCKET, key,
        Fields={"Content-Type": "application/pdf"},
        Conditions=[{"Content-Type": "application/pdf"}, ["content-length-range", 1024, MAX_BYTES]],
        ExpiresIn=300)
    return response(200, {"key": key, "url": post["url"], "fields": post["fields"]})


def _read_pdf(key: str, password: str) -> dict:
    import casparser
    from casparser.exceptions import CASParseError, IncorrectPasswordError

    path = f"/tmp/{uuid.uuid4()}.pdf"
    try:
        s3.download_file(UPLOAD_BUCKET, key, path)
    finally:
        s3.delete_object(Bucket=UPLOAD_BUCKET, Key=key)
    try:
        data = casparser.read_cas_pdf(path, password, output="dict")
    except IncorrectPasswordError:
        raise ValueError("That password did not open the PDF. A CAMS/KFintech CAS password is usually "
                         "the one you chose when requesting it.")
    except CASParseError as e:
        raise ValueError("This PDF could not be read as a CAMS or KFintech statement. "
                         "Please upload the detailed CAS (with transactions).") from e
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    return json.loads(json.dumps(data, default=str))


def analyse(body: dict) -> dict:
    t0 = time.perf_counter()
    sample = body.get("sample")
    try:
        if sample:
            if sample not in SAMPLES:
                return response(404, {"error": "Unknown sample."})
            data = json.loads((SAMPLES_DIR / f"{sample}.json").read_text())
        else:
            key = str(body.get("key", ""))
            if not KEY_RE.match(key):
                return response(400, {"error": "Upload the PDF first."})
            data = _read_pdf(key, str(body.get("password", "")))
        report = build_report(Portfolio.from_casparser(data), fund_pairs(), index_nav())
    except ValueError as e:
        metric("AnalyseRejected", 1)
        return response(422, {"error": str(e)})
    except ClientError:
        return response(400, {"error": "The upload expired. Please choose the file again."})
    rid = save_report(report, rid=f"sample-{sample}" if sample else None, sample=sample)
    ms = (time.perf_counter() - t0) * 1000
    metric("AnalyseMs", ms, "Milliseconds", Kind="sample" if sample else "upload")
    log.info(json.dumps({"event": "analysed", "id": rid, "funds": report["summary"]["funds"], "ms": round(ms)}))
    return response(200, {"id": rid, "report": report})


def get_report(rid: str) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,40}", rid or ""):
        return response(400, {"error": "Bad report id."})
    item = load_report(rid)
    if item is None:
        return response(404, {"error": "This report has expired or never existed. Reports are kept for 30 days."})
    return response(200, {"id": rid, "report": item["report"], "asks": item["asks"]})


def handler(event, _context):
    route = event.get("routeKey", "")
    try:
        if route == "POST /api/upload":
            return upload(body_of(event))
        if route == "POST /api/analyse":
            return analyse(body_of(event))
        if route == "GET /api/report/{id}":
            return get_report((event.get("pathParameters") or {}).get("id", ""))
        if route == "GET /api/health":
            return response(200, {"ok": True})
        return response(404, {"error": "Not found."})
    except Exception:  # noqa: BLE001
        log.exception("unhandled")
        return response(500, {"error": "Something went wrong on our side. Please try again."})
