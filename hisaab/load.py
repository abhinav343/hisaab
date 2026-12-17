"""Turn casparser's output (a CAMS or KFintech detailed CAS) into a Portfolio."""
from __future__ import annotations

from datetime import date

from .model import Holding, Portfolio, Txn, is_elss, plan_of, to_date, to_float


def portfolio_from_casparser(data: dict, as_of: date | None = None) -> Portfolio:
    if "folios" not in data:
        raise ValueError(
            "This looks like a depository (NSDL/CDSL) statement. Please upload the detailed CAS "
            "from CAMS or KFintech, which lists every transaction.")
    if str(data.get("cas_type", "")).upper() != "DETAILED":
        raise ValueError(
            "This is a summary statement. Please request the detailed CAS (with transactions) "
            "from CAMS or KFintech.")

    period_end = to_date(data["statement_period"]["to"])
    as_of = as_of or period_end
    holdings: list[Holding] = []
    closed: list[Holding] = []
    warnings = [str(w) for w in data.get("parse_warnings") or []]

    for folio in data["folios"]:
        amc = folio.get("amc") or ""
        for s in folio.get("schemes", []):
            name = " ".join(str(s["scheme"]).split())
            txns = []
            for t in s.get("transactions", []):
                kind = str(t.get("type", "UNKNOWN")).upper()
                txns.append(Txn(date=to_date(t["date"]), kind=kind, amount=to_float(t.get("amount")),
                                units=to_float(t.get("units")), nav=to_float(t.get("nav"))))
            txns.sort(key=lambda t: t.date)
            val = s["valuation"]
            units = to_float(s.get("close")) or 0.0
            h = Holding(
                name=name, amfi=str(s["amfi"]) if s.get("amfi") else None, isin=s.get("isin"), amc=amc,
                fund_type=str(s.get("type") or "UNKNOWN").upper(), plan=plan_of(name), is_elss=is_elss(name),
                units=units, nav=to_float(val["nav"]) or 0.0, value=to_float(val["value"]) or 0.0,
                nav_date=to_date(val["date"]), txns=txns)
            if units > 1e-6:
                holdings.append(h)
            elif txns:
                closed.append(h)

    if not holdings and not closed:
        raise ValueError("No mutual fund schemes were found in this statement.")
    holdings.sort(key=lambda h: -h.value)
    return Portfolio(as_of=as_of, holdings=holdings, closed=closed,
                     source=str(data.get("file_type", "")).upper(), warnings=warnings)
