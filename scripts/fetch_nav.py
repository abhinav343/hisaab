"""Download a scheme's full NAV history from mfapi.in into data/nav/<code>.json.

    python scripts/fetch_nav.py 120716            # UTI Nifty 50 Index Fund - Direct - Growth
    python scripts/fetch_nav.py 120716 118989 ...  # several

Output: {"code": "...", "name": "...", "nav": {"YYYY-MM-DD": float, ...}}
"""
from __future__ import annotations

import json
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def fetch_history(code: str) -> dict:
    req = urllib.request.Request(f"https://api.mfapi.in/mf/{code}", headers={"User-Agent": "hisaab-data-build"})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = json.loads(r.read())
    nav = {}
    for row in raw["data"]:
        try:
            v = float(row["nav"])
        except ValueError:
            continue
        if v > 0:
            nav[datetime.strptime(row["date"], "%d-%m-%Y").date().isoformat()] = v
    return {"code": str(code), "name": raw["meta"]["scheme_name"], "nav": dict(sorted(nav.items()))}


def main(codes: list[str]) -> None:
    out_dir = ROOT / "data" / "nav"
    out_dir.mkdir(parents=True, exist_ok=True)
    for code in codes:
        h = fetch_history(code)
        (out_dir / f"{code}.json").write_text(json.dumps(h, separators=(",", ":")))
        print(code, h["name"], len(h["nav"]), "days", min(h["nav"]), "to", max(h["nav"]))


if __name__ == "__main__":
    main(sys.argv[1:] or ["120716"])
