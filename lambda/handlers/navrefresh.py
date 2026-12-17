"""Nightly job: fetch the Nifty 50 index fund's NAV history and store it for the comparisons."""
from __future__ import annotations

import json
import os
import urllib.request
from datetime import datetime

import boto3

CODE = "120716"


def handler(_event, _context):
    req = urllib.request.Request(f"https://api.mfapi.in/mf/{CODE}", headers={"User-Agent": "hisaab"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = json.loads(r.read())
    nav = {}
    for row in raw["data"]:
        try:
            v = float(row["nav"])
        except ValueError:
            continue
        if v > 0:
            nav[datetime.strptime(row["date"], "%d-%m-%Y").date().isoformat()] = v
    if len(nav) < 1000:
        raise RuntimeError(f"Only {len(nav)} NAVs returned; keeping the previous copy.")
    body = json.dumps({"code": CODE, "name": raw["meta"]["scheme_name"], "nav": dict(sorted(nav.items()))})
    boto3.client("s3").put_object(Bucket=os.environ["DATA_BUCKET"], Key=f"nav/{CODE}.json", Body=body,
                                  ContentType="application/json")
    latest = max(nav)
    print(json.dumps({"event": "nav_refreshed", "days": len(nav), "latest": latest}))
    return {"days": len(nav), "latest": latest}
