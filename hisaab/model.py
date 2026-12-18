"""Plain data types for a portfolio read from a CAS statement.

Only what the analysis needs is kept: no name, PAN, email, phone,
address or folio number ever enters these objects.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

# Transaction kinds that move units in or out of a scheme.
BUY_KINDS = {"PURCHASE", "PURCHASE_SIP", "SWITCH_IN", "SWITCH_IN_MERGER", "DIVIDEND_REINVEST",
             "GIFT_IN", "TRANSMISSION_IN", "BONUS", "SEGREGATION"}
SELL_KINDS = {"REDEMPTION", "SWITCH_OUT", "SWITCH_OUT_MERGER", "GIFT_OUT", "TRANSMISSION_OUT"}
TAX_KINDS = {"STT_TAX", "STAMP_DUTY_TAX", "TDS_TAX"}


@dataclass(frozen=True)
class Txn:
    date: date
    kind: str
    amount: float | None
    units: float | None
    nav: float | None


@dataclass
class Holding:
    name: str
    amfi: str | None
    isin: str | None
    amc: str
    fund_type: str          # EQUITY, DEBT or UNKNOWN
    plan: str               # direct or regular
    is_elss: bool
    units: float
    nav: float
    value: float
    nav_date: date
    txns: list[Txn] = field(default_factory=list)
    nav_2018: float | None = None   # price on 31 January 2018, for grandfathered units


@dataclass
class Portfolio:
    as_of: date
    holdings: list[Holding]
    closed: list[Holding]
    source: str             # CAMS or KFINTECH
    warnings: list[str] = field(default_factory=list)

    @property
    def value(self) -> float:
        return sum(h.value for h in self.holdings)

    def all_schemes(self) -> list[Holding]:
        return self.holdings + self.closed

    @classmethod
    def from_casparser(cls, data: dict, as_of: date | None = None) -> "Portfolio":
        from .load import portfolio_from_casparser
        return portfolio_from_casparser(data, as_of)


def to_float(x) -> float | None:
    if x is None or x == "":
        return None
    if isinstance(x, (int, float)):
        return float(x)
    if isinstance(x, Decimal):
        return float(x)
    return float(str(x).replace(",", ""))


_DATE_FORMATS = ("%Y-%m-%d", "%d-%b-%Y", "%d-%m-%Y", "%d/%m/%Y", "%d-%B-%Y")


def to_date(x) -> date:
    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    s = str(x).strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"unrecognised date: {s!r}")


_DIRECT = re.compile(r"\bdirect\b", re.I)
_ELSS = re.compile(r"\b(elss|tax ?saver|long term equity|tax ?plan|taxshield|tax advantage)\b", re.I)


def plan_of(name: str) -> str:
    return "direct" if _DIRECT.search(name) else "regular"


def is_elss(name: str) -> bool:
    return bool(_ELSS.search(name))
