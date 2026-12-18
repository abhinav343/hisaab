"""Assemble every analysis into one JSON-safe report. No personal details go in."""
from __future__ import annotations

from datetime import date

from .benchmark import cash_flow, nifty_counterfactual
from .costs import ASSUMED_RETURN, MEDIAN_GAP_PP, regular_leak
from .lots import GRANDFATHER_BEFORE, fifo_lots
from .model import Portfolio
from .plan import actions, active_sip
from .tax import EXEMPTION, LTCG_RATE, STCG_RATE, harvest
from .xirr import xirr

VERSION = 1


def _r(x, nd=2):
    return None if x is None else round(float(x), nd)


def gap_for(h, pairs: dict) -> float:
    pair = pairs.get(str(h.amfi)) or pairs.get(str(h.isin))
    return float(pair["gap_pp"]) if pair else MEDIAN_GAP_PP


def _holding_rows(p: Portfolio, view, pairs: dict) -> list[dict]:
    rows = []
    total = p.value or 1.0
    for h in p.holdings:
        lots, _ = fifo_lots(h.txns)
        invested = sum(l.units * l.cost_per_unit for l in lots)
        flows = [(t.date, cash_flow(t)) for t in h.txns if cash_flow(t)] + [(p.as_of, h.value)]
        ft = view.by_fund[h.name]
        rows.append({
            "name": h.name, "amc": h.amc, "plan": h.plan, "type": h.fund_type, "elss": h.is_elss,
            "units": _r(h.units, 3), "nav": _r(h.nav, 4), "value": _r(h.value), "share": _r(h.value / total, 4),
            "cost": _r(invested), "gain": _r(h.value - invested), "xirr": _r(xirr(flows), 4),
            "lt_units": _r(ft.lt_units, 3), "lt_gain": _r(ft.lt_gain), "st_units": _r(ft.st_units, 3),
            "st_gain": _r(ft.st_gain), "locked_units": _r(ft.locked_units, 3), "locked_gain": _r(ft.locked_gain),
            "debt_lt_gain": _r(ft.debt_lt_gain), "debt_slab_gain": _r(ft.debt_slab_gain),
            "sip_monthly": _r(active_sip(h, p.as_of)),
            "gap_pp": _r(gap_for(h, pairs), 3) if h.plan == "regular" else None,
            "st_turns_lt_on": ft.st_turns_lt_on.isoformat() if ft.st_turns_lt_on else None,
            "since": min(t.date for t in h.txns).isoformat() if h.txns else None,
        })
    return rows


def _calendar_year(p: Portfolio) -> dict:
    """What happened in the statement's calendar year: money in, money out and months with a SIP."""
    put_in = taken_out = 0.0
    months = set()
    for h in p.all_schemes():
        for t in h.txns:
            if t.date.year != p.as_of.year:
                continue
            cf = cash_flow(t)
            put_in += max(0.0, -cf)
            taken_out += max(0.0, cf)
            if t.kind == "PURCHASE_SIP":
                months.add(t.date.month)
    return {"year": p.as_of.year, "put_in": _r(put_in), "taken_out": _r(taken_out), "sip_months": sorted(months)}


def _overall(p: Portfolio) -> dict:
    flows = []
    invested_total = 0.0
    for h in p.all_schemes():
        for t in h.txns:
            cf = cash_flow(t)
            if cf:
                flows.append((t.date, cf))
                if cf < 0:
                    invested_total -= cf
    net_in = -sum(cf for _, cf in flows)
    return {
        "value": _r(p.value), "net_invested": _r(net_in), "gross_invested": _r(invested_total),
        "gain": _r(p.value - net_in), "xirr": _r(xirr(flows + [(p.as_of, p.value)]), 4),
        "funds": len(p.holdings), "regular_funds": sum(1 for h in p.holdings if h.plan == "regular"),
        "equity_share": _r(sum(h.value for h in p.holdings if h.fund_type == "EQUITY") / (p.value or 1), 4),
        "first_investment": min((d for d, _ in flows), default=p.as_of).isoformat(),
        "calendar_year": _calendar_year(p),
        "sip_months_this_year": len({(t.date.year, t.date.month) for h in p.all_schemes() for t in h.txns
                                     if t.kind == "PURCHASE_SIP" and (p.as_of - t.date).days <= 365}),
    }


def _grandfather_notes(p: Portfolio) -> list[str]:
    old = [h for h in p.holdings if h.fund_type == "EQUITY"
           and any(l.date < GRANDFATHER_BEFORE for l in fifo_lots(h.txns)[0])]
    notes = []
    if any(h.nav_2018 for h in old):
        notes.append("Units bought before 1 February 2018 are taxed on the gain since their 31 January 2018 price, "
                     "so their taxable gain is smaller than the gain you see.")
    missing = [h.name for h in old if not h.nav_2018]
    if missing:
        notes.append("No 31 January 2018 price was found for " + ", ".join(missing) +
                     ", so the taxable gain on its oldest units may be overstated.")
    return notes


def build_report(p: Portfolio, pairs: dict, nifty_nav: dict[date, float] | None) -> dict:
    view = harvest(p)
    leaks = regular_leak(p, pairs)
    acts = actions(p, pairs, view)
    bench = nifty_counterfactual(p, nifty_nav) if nifty_nav else None
    days_left = (view.end - p.as_of).days
    return {
        "version": VERSION,
        "as_of": p.as_of.isoformat(),
        "source": p.source,
        "tax_year": {"start": view.start.isoformat(), "end": view.end.isoformat(), "days_left": days_left},
        "summary": _overall(p),
        "benchmark": None if bench is None else {
            "invested": _r(bench.invested), "actual_value": _r(bench.actual_value),
            "index_value": _r(bench.index_value), "difference": _r(bench.difference),
            "actual_xirr": _r(bench.actual_xirr, 4), "index_xirr": _r(bench.index_xirr, 4),
            "since": bench.first_date.isoformat() if bench.first_date else None,
            "index": "UTI Nifty 50 Index Fund - Direct Plan - Growth",
        },
        "leak": {
            "annual": _r(sum(l.annual for l in leaks)), "ten_year": _r(sum(l.ten_year for l in leaks)),
            "assumed_return": ASSUMED_RETURN, "median_gap_pp": MEDIAN_GAP_PP,
            "items": [{"name": l.name, "value": _r(l.value), "gap_pp": _r(l.gap_pp, 3), "annual": _r(l.annual),
                       "ten_year": _r(l.ten_year), "direct_name": l.direct_name, "estimated": l.estimated}
                      for l in leaks],
        },
        "tax": {
            "exemption": EXEMPTION, "ltcg_rate": LTCG_RATE, "stcg_rate": STCG_RATE,
            "realised_ltcg": _r(view.realised_ltcg), "realised_stcg": _r(view.realised_stcg),
            "headroom": _r(view.headroom), "tax_due_so_far": _r(view.tax_due_so_far),
            "harvestable_gain": _r(sum(max(0.0, f.lt_gain) for f in view.by_fund.values())),
        },
        "actions": [{k: (_r(v) if isinstance(v, float) else v) for k, v in a.to_dict().items()} for a in acts],
        "holdings": _holding_rows(p, view, pairs),
        "warnings": p.warnings + _grandfather_notes(p),
    }
