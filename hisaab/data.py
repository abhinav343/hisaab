"""Load the reference data that ships with the engine (fund pairs, index NAVs)."""
from __future__ import annotations

import json
import os
from datetime import date
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(os.environ.get("HISAAB_DATA_DIR", Path(__file__).resolve().parents[1] / "data"))
NIFTY_CODE = "120716"


@lru_cache(maxsize=1)
def fund_pairs() -> dict:
    return json.loads((DATA_DIR / "fund_pairs.json").read_text())


@lru_cache(maxsize=1)
def nav_2018() -> dict:
    """ISIN or AMFI code -> NAV on 31 January 2018, for grandfathered equity units."""
    return json.loads((DATA_DIR / "nav_20180131.json").read_text())


def parse_nav(raw: dict) -> dict[date, float]:
    return {date.fromisoformat(d): float(v) for d, v in raw["nav"].items()}


@lru_cache(maxsize=4)
def nav_history(code: str = NIFTY_CODE) -> dict[date, float]:
    return parse_nav(json.loads((DATA_DIR / "nav" / f"{code}.json").read_text()))
