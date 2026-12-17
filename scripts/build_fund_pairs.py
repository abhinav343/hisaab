"""Build data/fund_pairs.json: for each regular growth plan, its direct twin and the yearly gap.

Inputs (downloaded):
  * AMFI NAVAll.txt - every open-ended scheme with plan and option columns.
  * funds.json from the Direct vs Regular study
    (https://abhinav343.github.io/direct-vs-regular/) - the measured yearly
    return gap between each scheme's direct and regular growth plans.

Output keys are both the regular plan's AMFI code and its growth ISIN, so a
CAS row can be matched by either.

    python scripts/build_fund_pairs.py
"""
from __future__ import annotations

import json
import re
import urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAVALL_URL = "https://portal.amfiindia.com/spages/NAVAll.txt"
FUNDS_URL = "https://abhinav343.github.io/direct-vs-regular/data/funds.json"
GROWTH = re.compile(r"^\(?(direct |regular )?growth( option| plan)*\)?$", re.I)
CATEGORY = re.compile(r"^(Open|Close|Interval)[ -]?Ended Schemes\s*\((.*)\)\s*$", re.I)


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "hisaab-data-build"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def clean(s: str) -> str:
    return " ".join(s.replace("’", "'").split())


def parse_navall(text: str) -> list[dict]:
    rows, amc, open_ended = [], None, False
    for raw in text.splitlines()[1:]:
        line = raw.strip()
        if not line:
            continue
        m = CATEGORY.match(line)
        if m:
            open_ended = m.group(1).lower() == "open"
            amc = None
            continue
        parts = line.split(";")
        if len(parts) < 8:
            amc = clean(line)
            continue
        if not open_ended or not parts[0].strip().isdigit():
            continue
        rows.append({"code": parts[0].strip(), "isin": parts[1].strip(), "amc": amc,
                     "name": clean(parts[3]), "plan": clean(parts[4]), "option": clean(parts[5])})
    return rows


def main() -> None:
    schemes = parse_navall(fetch(NAVALL_URL).decode("utf-8", "replace"))
    gaps = {(f["amc"], f["name"]): f["gap"] for f in json.loads(fetch(FUNDS_URL)) if f.get("gap") is not None}

    groups: dict[tuple, dict[str, list]] = defaultdict(lambda: {"Direct Plan": [], "Regular Plan": []})
    for s in schemes:
        if GROWTH.match(s["option"].strip()) and s["plan"] in ("Direct Plan", "Regular Plan"):
            groups[(s["amc"], s["name"])][s["plan"]].append(s)

    out = {}
    for key, g in groups.items():
        if len(g["Direct Plan"]) != 1 or len(g["Regular Plan"]) != 1 or key not in gaps:
            continue
        d, r = g["Direct Plan"][0], g["Regular Plan"][0]
        entry = {"direct_amfi": d["code"], "direct_name": f"{key[1].rstrip(' -')} - Direct Plan - Growth",
                 "gap_pp": round(float(gaps[key]), 3)}
        out[r["code"]] = entry
        if r["isin"].startswith("INF"):
            out[r["isin"]] = entry

    path = ROOT / "data" / "fund_pairs.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(out, separators=(",", ":"), sort_keys=True))
    print(f"{len(out)} keys for {sum(1 for k in out if k.isdigit())} regular plans -> {path}")


if __name__ == "__main__":
    main()
