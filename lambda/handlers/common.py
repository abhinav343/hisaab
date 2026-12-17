"""Shared helpers for the Lambda handlers: JSON responses, report storage, logging."""
from __future__ import annotations

import json
import logging
import os
import secrets
import time
from decimal import Decimal

import boto3

log = logging.getLogger("hisaab")
log.setLevel(logging.INFO)

_ddb = boto3.resource("dynamodb")
TABLE = _ddb.Table(os.environ["REPORTS_TABLE"]) if os.environ.get("REPORTS_TABLE") else None
REPORT_DAYS = 30


def response(status: int, body: dict) -> dict:
    return {"statusCode": status,
            "headers": {"content-type": "application/json", "cache-control": "no-store"},
            "body": json.dumps(body, ensure_ascii=False)}


def body_of(event: dict) -> dict:
    raw = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        import base64
        raw = base64.b64decode(raw).decode()
    try:
        out = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return out if isinstance(out, dict) else {}


def new_id() -> str:
    return secrets.token_urlsafe(9)


def save_report(report: dict, rid: str | None = None, sample: str | None = None) -> str:
    rid = rid or new_id()
    TABLE.put_item(Item={
        "id": rid, "report": json.dumps(report, ensure_ascii=False), "created_at": int(time.time()),
        "expires_at": int(time.time()) + REPORT_DAYS * 86400, "asks": 0, "sample": sample or "",
    })
    return rid


def load_report(rid: str) -> dict | None:
    item = TABLE.get_item(Key={"id": rid}).get("Item")
    return None if item is None else {"report": json.loads(item["report"]), "asks": int(item.get("asks", 0)),
                                      "sample": item.get("sample") or None}


def count_ask(rid: str, limit: int) -> bool:
    """Atomically add one question to the report's counter. False once the limit is reached."""
    try:
        TABLE.update_item(Key={"id": rid}, UpdateExpression="ADD asks :one",
                          ConditionExpression="attribute_exists(id) AND (attribute_not_exists(asks) OR asks < :lim)",
                          ExpressionAttributeValues={":one": Decimal(1), ":lim": Decimal(limit)})
        return True
    except _ddb.meta.client.exceptions.ConditionalCheckFailedException:
        return False


def metric(name: str, value: float, unit: str = "Count", **dims) -> None:
    """CloudWatch embedded-metric-format line: becomes a metric without extra API calls."""
    print(json.dumps({"_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [
        {"Namespace": "Hisaab", "Dimensions": [list(dims)] if dims else [[]],
         "Metrics": [{"Name": name, "Unit": unit}]}]}, name: value, **dims}))
