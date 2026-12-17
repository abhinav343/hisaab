"""The same rupees, on the same dates, put into a Nifty 50 index fund instead.

The index fund is UTI Nifty 50 Index Fund, Direct Plan, Growth (AMFI 120716),
whose NAV includes dividends and costs, so it is a fair "do nothing clever"
alternative. Only equity schemes are compared.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import date

from .model import BUY_KINDS, SELL_KINDS, Portfolio, Txn
from .xirr import xirr

NO_CASH = {"DIVIDEND_REINVEST", "BONUS", "SEGREGATION"}


def cash_flow(t: Txn) -> float:
    """Money the investor put in (negative) or took out (positive)."""
    amt = abs(t.amount) if t.amount else abs((t.units or 0) * (t.nav or 0))
    if t.kind in NO_CASH:
        return 0.0
    if t.kind in BUY_KINDS:
        return -amt
    if t.kind in SELL_KINDS or t.kind == "DIVIDEND_PAYOUT":
        return amt
    if t.kind in ("STT_TAX", "STAMP_DUTY_TAX"):
        return -amt
    return 0.0


@dataclass
class Bench:
    invested: float
    actual_value: float
    index_value: float
    actual_xirr: float | None
    index_xirr: float | None
    first_date: date | None

    @property
    def difference(self) -> float:
        return self.actual_value - self.index_value


class NavSeries:
    def __init__(self, nav: dict[date, float]):
        items = sorted(nav.items())
        self.dates = [d for d, _ in items]
        self.values = [v for _, v in items]

    def on(self, d: date) -> float | None:
        i = bisect_right(self.dates, d) - 1
        if i < 0:
            return self.values[0] if self.dates and (self.dates[0] - d).days <= 7 else None
        return self.values[i]


def nifty_counterfactual(p: Portfolio, nav: dict[date, float]) -> Bench | None:
    series = NavSeries(nav)
    flows, idx_flows = [], []
    index_units = 0.0
    invested = 0.0
    actual_value = 0.0
    first = None
    for h in p.all_schemes():
        if h.fund_type != "EQUITY":
            continue
        if h in p.holdings:
            actual_value += h.value
        for t in h.txns:
            cf = cash_flow(t)
            if not cf:
                continue
            px = series.on(t.date)
            if px is None:
                return None
            index_units -= cf / px
            flows.append((t.date, cf))
            if cf < 0:
                invested -= cf
            first = t.date if first is None or t.date < first else first
    if not flows:
        return None
    end_px = series.on(p.as_of)
    index_value = max(0.0, index_units) * end_px
    flows_actual = flows + [(p.as_of, actual_value)]
    flows_index = flows + [(p.as_of, index_value)]
    return Bench(invested=invested, actual_value=actual_value, index_value=index_value,
                 actual_xirr=xirr(flows_actual), index_xirr=xirr(flows_index), first_date=first)
