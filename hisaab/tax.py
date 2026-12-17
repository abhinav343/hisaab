"""Capital gains this tax year and how much tax-free long-term gain is still unused.

Rules used (equity funds, tax year 2026-27):
  * long-term = units held more than 12 months; long-term gains above
    Rs 1,25,000 in a tax year are taxed at 12.5%;
  * short-term equity gains are taxed at 20%;
  * ELSS units cannot be redeemed for three years;
  * sales are matched first-in, first-out.
Debt funds are taxed at the investor's slab rate and are left out of harvesting.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .dates import long_term_from, unlocked_from
from .lots import Lot, fifo_lots
from .model import Portfolio

EXEMPTION = 125_000.0
LTCG_RATE = 0.125
STCG_RATE = 0.20


def tax_year(d: date) -> tuple[date, date]:
    start_year = d.year if d.month >= 4 else d.year - 1
    return date(start_year, 4, 1), date(start_year + 1, 3, 31)


@dataclass
class FundTax:
    name: str
    lt_units: float = 0.0          # oldest units that can be sold now as long-term (FIFO prefix)
    lt_gain: float = 0.0           # gain on those units at today's NAV
    lt_lots: list[Lot] = field(default_factory=list)
    st_units: float = 0.0
    st_turns_lt_on: date | None = None
    locked_units: float = 0.0      # ELSS units still in lock-in
    st_gain: float = 0.0
    locked_gain: float = 0.0
    unrealised_gain: float = 0.0
    nav: float = 0.0


@dataclass
class TaxView:
    start: date
    end: date
    realised_ltcg: float
    realised_stcg: float
    headroom: float
    by_fund: dict[str, FundTax]

    @property
    def tax_due_so_far(self) -> float:
        return max(0.0, self.realised_ltcg - EXEMPTION) * LTCG_RATE + max(0.0, self.realised_stcg) * STCG_RATE


def realised_this_year(p: Portfolio) -> tuple[float, float]:
    start, end = tax_year(p.as_of)
    ltcg = stcg = 0.0
    for h in p.all_schemes():
        if h.fund_type != "EQUITY":
            continue
        _, realised = fifo_lots(h.txns)
        for r in realised:
            if not (start <= r.sell_date <= end):
                continue
            if r.sell_date >= long_term_from(r.buy_date):
                ltcg += r.gain
            else:
                stcg += r.gain
    return ltcg, stcg


def fund_tax(h, as_of: date) -> FundTax:
    lots, _ = fifo_lots(h.txns)
    ft = FundTax(name=h.name, nav=h.nav)
    ft.unrealised_gain = sum(l.units * (h.nav - l.cost_per_unit) for l in lots)
    if h.fund_type != "EQUITY":
        return ft
    prefix_open = True
    for lot in lots:
        long_term = as_of >= long_term_from(lot.date)
        unlocked = (not h.is_elss) or as_of >= unlocked_from(lot.date)
        lot_gain = lot.units * (h.nav - lot.cost_per_unit)
        if not unlocked:
            ft.locked_units += lot.units
            ft.locked_gain += lot_gain
        elif not long_term:
            ft.st_units += lot.units
            ft.st_gain += lot_gain
            if ft.st_turns_lt_on is None:
                ft.st_turns_lt_on = long_term_from(lot.date)
        if prefix_open and long_term and unlocked:
            ft.lt_units += lot.units
            ft.lt_gain += lot.units * (h.nav - lot.cost_per_unit)
            ft.lt_lots.append(Lot(lot.date, lot.units, lot.cost_per_unit))
        else:
            prefix_open = False
    return ft


def harvest(p: Portfolio) -> TaxView:
    start, end = tax_year(p.as_of)
    ltcg, stcg = realised_this_year(p)
    by_fund = {h.name: fund_tax(h, p.as_of) for h in p.holdings}
    return TaxView(start=start, end=end, realised_ltcg=ltcg, realised_stcg=stcg,
                   headroom=max(0.0, EXEMPTION - ltcg), by_fund=by_fund)


def units_for_gain(ft: FundTax, target_gain: float) -> tuple[float, float]:
    """Sell oldest long-term units until the booked gain reaches target. Returns (units, gain)."""
    units = gain = 0.0
    for lot in ft.lt_lots:
        per_unit = ft.nav - lot.cost_per_unit
        lot_gain = lot.units * per_unit
        if per_unit <= 0 or gain + lot_gain <= target_gain + 1e-9:
            units += lot.units
            gain += lot_gain
            continue
        take = (target_gain - gain) / per_unit
        units += take
        gain += take * per_unit
        break
    return units, gain
