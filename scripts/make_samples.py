"""Build the three sample investors in samples/*.json.

They are made-up people, but every purchase and redemption uses the real
NAV of a real fund on that date (mfapi.in), so the numbers behave exactly
like a real CAS. The output has the same shape casparser produces for a
detailed CAMS/KFintech statement.

    python scripts/make_samples.py
"""
from __future__ import annotations

import json
from bisect import bisect_left
from datetime import date, timedelta
from pathlib import Path

from fetch_nav import fetch_history

ROOT = Path(__file__).resolve().parents[1]
STATEMENT_END = date(2026, 12, 16)
STAMP = 0.00005  # stamp duty on purchases


def month_starts(first: date, last: date, day: int = 5):
    y, m = first.year, first.month
    while True:
        d = date(y, m, day)
        if d > last:
            return
        if d >= first:
            yield d
        m += 1
        if m == 13:
            y, m = y + 1, 1


class Fund:
    cache: dict[str, dict] = {}

    def __init__(self, code: str, amc: str, ftype: str):
        if code not in Fund.cache:
            path = ROOT / "data" / "nav" / f"{code}.json"
            Fund.cache[code] = json.loads(path.read_text()) if path.exists() else fetch_history(code)
        h = Fund.cache[code]
        self.code, self.amc, self.type, self.name = code, amc, ftype, h["name"]
        self.dates = [date.fromisoformat(d) for d in h["nav"]]
        self.navs = list(h["nav"].values())
        self.txns: list[dict] = []
        self.units = 0.0

    def nav_on(self, d: date) -> tuple[date, float]:
        i = bisect_left(self.dates, d)            # first NAV on or after d (next business day)
        i = min(i, len(self.dates) - 1)
        return self.dates[i], self.navs[i]

    def last_nav(self, d: date) -> tuple[date, float]:
        i = bisect_left(self.dates, d + timedelta(days=1)) - 1
        return self.dates[i], self.navs[i]

    def buy(self, d: date, amount: float, sip: bool = False):
        day, nav = self.nav_on(d)
        stamp = round(amount * STAMP, 2)
        net = round(amount - stamp, 2)
        units = round(net / nav, 3)
        self.units = round(self.units + units, 3)
        kind = "PURCHASE_SIP" if sip else "PURCHASE"
        desc = "SIP Purchase - Instalment" if sip else "Purchase"
        self.txns.append(_txn(day, desc, net, units, nav, self.units, kind))
        self.txns.append(_txn(day, "*** Stamp Duty ***", stamp, None, None, None, "STAMP_DUTY_TAX"))

    def sell_units(self, d: date, units: float):
        day, nav = self.nav_on(d)
        units = round(min(units, self.units), 3)
        self.units = round(self.units - units, 3)
        self.txns.append(_txn(day, "Redemption", -round(units * nav, 2), -units, nav, self.units, "REDEMPTION"))

    def scheme(self, advisor: str) -> dict:
        vd, vnav = self.last_nav(STATEMENT_END)
        return {
            "scheme": self.name, "advisor": advisor, "rta_code": f"X{self.code}", "rta": "CAMS",
            "type": self.type, "isin": None, "amfi": self.code, "nominees": [],
            "open": "0.000", "close": f"{self.units:.3f}", "close_calculated": f"{self.units:.3f}",
            "valuation": {"date": vd.isoformat(), "nav": f"{vnav:.4f}", "value": f"{self.units * vnav:.2f}"},
            "transactions": self.txns,
        }


def _txn(d, desc, amount, units, nav, balance, kind):
    return {"date": d.isoformat(), "description": desc,
            "amount": None if amount is None else f"{amount:.2f}",
            "units": None if units is None else f"{units:.3f}",
            "nav": None if nav is None else f"{nav:.4f}",
            "balance": None if balance is None else f"{balance:.3f}", "type": kind}


def cas(funds: list[tuple[Fund, str]]) -> dict:
    folios = {}
    for i, (f, advisor) in enumerate(funds):
        folio = folios.setdefault(f.amc, {"folio": f"SAMPLE/{len(folios) + 1}", "amc": f.amc, "PAN": None,
                                          "KYC": "OK", "PANKYC": "OK", "schemes": []})
        folio["schemes"].append(f.scheme(advisor))
    return {
        "statement_period": {"from": "01-Jan-2010", "to": STATEMENT_END.strftime("%d-%b-%Y")},
        "file_type": "CAMS", "cas_type": "DETAILED",
        "investor_info": {"name": "Sample investor", "email": "", "address": "", "mobile": ""},
        "folios": list(folios.values()),
    }


REG = "ARN-SAMPLE"     # regular plans are sold through a distributor
DIR = "INA-DIRECT"     # direct plans are bought straight from the fund house


def priya() -> dict:
    """29, Bengaluru. Her bank set up three SIPs in regular plans in 2020; she added an index fund herself."""
    ppfas = Fund("122640", "PPFAS Mutual Fund", "EQUITY")
    mid = Fund("105758", "HDFC Mutual Fund", "EQUITY")
    elss = Fund("112323", "Axis Mutual Fund", "EQUITY")
    idx = Fund("120716", "UTI Mutual Fund", "EQUITY")
    for d in month_starts(date(2020, 1, 1), STATEMENT_END):
        ppfas.buy(d, 10_000, sip=True)
        mid.buy(d, 7_500, sip=True)
        if d < date(2025, 4, 1):
            elss.buy(d, 5_000, sip=True)   # stopped when she moved to the new tax regime
    for d in month_starts(date(2024, 3, 1), STATEMENT_END, day=10):
        idx.buy(d, 5_000, sip=True)
    return cas([(ppfas, REG), (mid, REG), (elss, REG), (idx, DIR)])


def rakesh() -> dict:
    """52, Lucknow. Lump sums through his agent since 2015; sold part of a small-cap fund in June 2026."""
    large = Fund("108466", "ICICI Prudential Mutual Fund", "EQUITY")
    baf = Fund("100119", "HDFC Mutual Fund", "EQUITY")
    small = Fund("113177", "Nippon India Mutual Fund", "EQUITY")
    debt = Fund("113047", "HDFC Mutual Fund", "DEBT")
    large.buy(date(2015, 6, 15), 2_00_000)
    large.buy(date(2017, 3, 20), 1_50_000)
    large.buy(date(2019, 9, 10), 1_00_000)
    baf.buy(date(2016, 11, 21), 3_00_000)
    small.buy(date(2021, 2, 8), 2_00_000)
    small.buy(date(2023, 10, 16), 1_00_000)
    small.sell_units(date(2026, 6, 15), small.units * 0.30)
    debt.buy(date(2022, 4, 18), 2_50_000)
    return cas([(large, REG), (baf, REG), (small, REG), (debt, REG)])


def ananya() -> dict:
    """24, Pune. First job; started direct-plan SIPs in an app in February 2026."""
    ppfas = Fund("122639", "PPFAS Mutual Fund", "EQUITY")
    mid = Fund("118989", "HDFC Mutual Fund", "EQUITY")
    idx = Fund("120716", "UTI Mutual Fund", "EQUITY")
    for d in month_starts(date(2026, 2, 1), STATEMENT_END):
        ppfas.buy(d, 5_000, sip=True)
        mid.buy(d, 3_000, sip=True)
        idx.buy(d, 2_000, sip=True)
    return cas([(ppfas, DIR), (mid, DIR), (idx, DIR)])


def main() -> None:
    out = ROOT / "samples"
    out.mkdir(exist_ok=True)
    for name, fn in [("priya", priya), ("rakesh", rakesh), ("ananya", ananya)]:
        (out / f"{name}.json").write_text(json.dumps(fn(), indent=1))
        print("wrote", name)


if __name__ == "__main__":
    main()
