"""Build data/nav_20180131.json: every scheme's NAV on 31 January 2018, from AMFI's own history file.

Equity units bought before 1 February 2018 are "grandfathered": their cost for tax is the higher of
what was paid and the 31 January 2018 price (capped at the sale price).

    python scripts/build_nav_2018.py [already-downloaded.txt]
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URL = "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt=31-Jan-2018"


def parse(text: str) -> dict[str, float]:
    """NAV by ISIN, and by AMFI code (some schemes have changed code since, but kept their ISIN)."""
    out = {}
    for line in text.splitlines():
        cols = line.strip().split(";")
        if len(cols) < 8 or not cols[0].isdigit():
            continue
        try:
            nav = float(cols[6].replace(",", ""))
        except ValueError:
            continue
        if nav > 0:
            for key in (cols[0], cols[4].strip(), cols[5].strip()):
                if key:
                    out[key] = nav
    return out


def main() -> None:
    if len(sys.argv) > 1:
        text = Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace")
    else:
        with urllib.request.urlopen(URL, timeout=120) as r:
            text = r.read().decode("utf-8", errors="replace")
    navs = parse(text)
    if len(navs) < 5000:
        sys.exit(f"Only {len(navs)} schemes found; AMFI's file looks wrong.")
    (ROOT / "data" / "nav_20180131.json").write_text(json.dumps(navs, separators=(",", ":")))
    print(len(navs), "codes and ISINs")


if __name__ == "__main__":
    main()
