"""First-in, first-out unit lots, the way Indian tax law matches mutual fund sales."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .model import BUY_KINDS, SELL_KINDS, Txn


@dataclass
class Lot:
    date: date
    units: float
    cost_per_unit: float


@dataclass(frozen=True)
class Realised:
    buy_date: date
    sell_date: date
    units: float
    cost_per_unit: float
    sale_per_unit: float

    @property
    def gain(self) -> float:
        return self.units * (self.sale_per_unit - self.cost_per_unit)


GRANDFATHER_BEFORE = date(2018, 2, 1)


def tax_cost(bought: date, cost: float, price: float, nav_2018: float | None) -> float:
    """Cost per unit for long-term equity tax when a unit is sold at `price`.

    Units bought before 1 February 2018 are grandfathered: the cost is the higher of the actual
    cost and the 31 January 2018 price, with that price capped at the sale price.
    """
    if nav_2018 is None or bought >= GRANDFATHER_BEFORE:
        return cost
    return max(cost, min(nav_2018, price))


def _price(t: Txn) -> float:
    if t.nav:
        return abs(t.nav)
    if t.amount and t.units:
        return abs(t.amount / t.units)
    return 0.0


def fifo_lots(txns: list[Txn]) -> tuple[list[Lot], list[Realised]]:
    """Replay transactions oldest first. Returns open lots and realised sales."""
    lots: list[Lot] = []
    realised: list[Realised] = []
    for t in sorted(txns, key=lambda t: t.date):
        if not t.units:
            continue
        if t.kind == "REVERSAL":
            # A cancelled purchase: remove units from the newest lot.
            remaining = -t.units if t.units < 0 else 0.0
            while remaining > 1e-9 and lots:
                take = min(remaining, lots[-1].units)
                lots[-1].units -= take
                remaining -= take
                if lots[-1].units <= 1e-9:
                    lots.pop()
            continue
        if t.units > 0 and (t.kind in BUY_KINDS or t.kind not in SELL_KINDS):
            cost = 0.0 if t.kind == "BONUS" else _price(t)
            lots.append(Lot(date=t.date, units=t.units, cost_per_unit=cost))
        elif t.units < 0:
            remaining = -t.units
            sale = _price(t)
            while remaining > 1e-9 and lots:
                lot = lots[0]
                take = min(remaining, lot.units)
                realised.append(Realised(lot.date, t.date, take, lot.cost_per_unit, sale))
                lot.units -= take
                remaining -= take
                if lot.units <= 1e-9:
                    lots.pop(0)
    return lots, realised
