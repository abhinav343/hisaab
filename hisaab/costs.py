"""What regular plans cost compared with the same fund's direct plan.

gap_pp comes from data/fund_pairs.json: for each scheme, the yearly return
difference between its regular and direct growth plans, measured from AMFI
NAVs. When a scheme has no known twin, the median equity gap (1.32 points a
year, from the same data) is used and the result is marked as an estimate.
"""
from __future__ import annotations

from dataclasses import dataclass

from .model import Portfolio

MEDIAN_GAP_PP = 1.32
ASSUMED_RETURN = 0.12
YEARS = 10


@dataclass
class Leak:
    name: str
    value: float
    gap_pp: float
    direct_name: str | None
    direct_amfi: str | None
    estimated: bool

    @property
    def annual(self) -> float:
        return self.value * self.gap_pp / 100

    @property
    def ten_year(self) -> float:
        g = self.gap_pp / 100
        return self.value * ((1 + ASSUMED_RETURN) ** YEARS - (1 + ASSUMED_RETURN - g) ** YEARS)


def regular_leak(p: Portfolio, pairs: dict) -> list[Leak]:
    out = []
    for h in p.holdings:
        if h.plan != "regular":
            continue
        pair = (pairs.get(str(h.amfi)) if h.amfi else None) or (pairs.get(str(h.isin)) if h.isin else None)
        if pair:
            out.append(Leak(h.name, h.value, float(pair["gap_pp"]), pair.get("direct_name"),
                            str(pair.get("direct_amfi")), False))
        else:
            out.append(Leak(h.name, h.value, MEDIAN_GAP_PP, None, None, True))
    out.sort(key=lambda l: -l.annual)
    return out
