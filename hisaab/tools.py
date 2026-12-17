"""Calculations the assistant may call. Each takes a stored report and returns plain data.

The assistant never computes a number itself: every rupee figure it says
must come from one of these functions. That rule is checked in evals/.
"""
from __future__ import annotations

import difflib

from .costs import ASSUMED_RETURN, YEARS
from .plan import sip_future_value

GLOSSARY = {
    "xirr": "XIRR is your yearly return, counting when each rupee went in and came out. "
            "It is the fair way to measure SIPs, where money goes in every month.",
    "direct plan": "Every mutual fund has a direct plan and a regular plan holding the same shares. "
                   "The regular plan charges more each year to pay a distributor's commission.",
    "regular plan": "A regular plan holds the same shares as the direct plan but has a higher expense "
                    "ratio, because it pays a commission to whoever sold it to you.",
    "ltcg": "Long-term capital gain: profit on equity fund units held more than 12 months. "
            "The first Rs 1,25,000 of it each tax year is tax-free; above that it is taxed at 12.5%.",
    "stcg": "Short-term capital gain: profit on equity fund units held 12 months or less, taxed at 20%.",
    "harvesting": "Selling units with long-term gains and buying them back the same day, so the gain "
                  "is booked inside the yearly Rs 1,25,000 tax-free limit and your cost price resets higher.",
    "elss": "ELSS (tax saver) funds lock each instalment for three years. Switching an ELSS fund starts "
            "a new three-year lock-in on the new units.",
    "grandfathering": "For equity units bought before 1 February 2018, the cost used for tax is at least "
                      "their price on 31 January 2018, which can make the taxable gain smaller.",
    "exit load": "A fee some funds charge if you sell within a set period, often 1% within the first year. "
                 "Hisaab only suggests selling units older than a year, but check your fund's terms.",
    "fifo": "First in, first out: when you sell, the oldest units are counted as sold first. Tax rules use this.",
    "tax year": "The tax year runs from 1 April to 31 March. The current one ends on 31 March 2027.",
}


def _r(x: float | None, nd: int = 0):
    return None if x is None else round(float(x), nd)


def find_fund(report: dict, query: str) -> dict | None:
    names = [h["name"] for h in report["holdings"]]
    q = query.lower().strip()
    for h in report["holdings"]:
        if q and q in h["name"].lower():
            return h
    best = difflib.get_close_matches(query, names, n=1, cutoff=0.3)
    if best:
        return next(h for h in report["holdings"] if h["name"] == best[0])
    words = set(q.split())
    scored = sorted(report["holdings"], key=lambda h: -len(words & set(h["name"].lower().split())))
    return scored[0] if scored and words & set(scored[0]["name"].lower().split()) else None


def overview(report: dict) -> dict:
    s, b, t = report["summary"], report.get("benchmark"), report["tax"]
    out = {
        "statement_date": report["as_of"],
        "portfolio_value": _r(s["value"]), "money_put_in": _r(s["net_invested"]), "gain": _r(s["gain"]),
        "yearly_return_xirr_pct": _r((s["xirr"] or 0) * 100, 1) if s["xirr"] is not None else None,
        "number_of_funds": s["funds"], "regular_plan_funds": s["regular_funds"],
        "regular_plan_cost_per_year": _r(report["leak"]["annual"]),
        "regular_plan_cost_over_10_years": _r(report["leak"]["ten_year"]),
        "tax_free_long_term_gain_left_this_year": _r(t["headroom"]),
        "long_term_gain_already_booked_this_year": _r(t["realised_ltcg"]),
        "tax_on_gains_booked_so_far_this_year": _r(t["tax_due_so_far"]),
        "long_term_gain_you_could_book_now": _r(t["harvestable_gain"]),
        "first_units_turn_long_term_on": min((h["st_turns_lt_on"] for h in report["holdings"]
                                              if h.get("st_turns_lt_on")), default=None),
        "days_left_in_tax_year": report["tax_year"]["days_left"],
    }
    if b:
        out.update({"same_money_in_nifty_50_index_fund_would_be": _r(b["index_value"]),
                    "your_equity_funds_value": _r(b["actual_value"]),
                    "difference_vs_index": _r(b["difference"]),
                    "index_yearly_return_pct": _r((b["index_xirr"] or 0) * 100, 1)})
    return out


def holdings(report: dict) -> list[dict]:
    cost = {i["name"]: _r(i["annual"]) for i in report["leak"]["items"]}
    return [{"fund": h["name"], "plan": h["plan"], "type": h["type"], "value": _r(h["value"]),
             "gain": _r(h["gain"]),
             "yearly_return_xirr_pct": None if h["xirr"] is None else _r(h["xirr"] * 100, 1),
             "monthly_sip": _r(h.get("sip_monthly")) or None,
             "regular_plan_cost_per_year": cost.get(h["name"])}
            for h in report["holdings"]]


def action_list(report: dict) -> list[dict]:
    out = []
    for a in report["actions"]:
        out.append({k: (_r(v) if isinstance(v, float) else v) for k, v in a.items()
                    if k in ("kind", "fund", "target", "monthly", "units", "amount", "gain_used",
                             "saves_per_year", "saves_10y", "future_tax_saved", "tax_saved_now",
                             "tax_if_all_now", "when", "relocks") and v not in (None, 0, 0.0, False)})
    return out


def switch_cost(report: dict, fund: str) -> dict:
    """What moving ALL of one fund to its direct plan today would cost in tax, and save in fees."""
    h = find_fund(report, fund)
    if h is None:
        return {"error": f"No fund matching '{fund}' in this portfolio."}
    if h["plan"] == "direct":
        return {"fund": h["name"], "note": "This is already a direct plan. Nothing to switch."}
    t = report["tax"]
    headroom = t["headroom"]
    lt_gain = max(0.0, h["lt_gain"] or 0)
    st_gain = max(0.0, h["st_gain"] or 0)
    gap = (h.get("gap_pp") or report["leak"]["median_gap_pp"]) / 100
    value = h["value"]
    if h["type"] == "EQUITY":
        tax_lt = max(0.0, lt_gain - headroom) * t["ltcg_rate"]
        tax_st = st_gain * t["stcg_rate"]
        tax_note = "Equity fund: long-term gain above the tax-free limit at 12.5%, short-term gain at 20%."
    else:
        tax_lt = tax_st = None
        tax_note = "Debt fund: the gain is added to your income and taxed at your slab rate."
    ten = value * ((1 + ASSUMED_RETURN) ** YEARS - (1 + ASSUMED_RETURN - gap) ** YEARS)
    return {
        "fund": h["name"], "value": _r(value), "extra_cost_pct_per_year": round(gap * 100, 2),
        "fee_saved_per_year": _r(value * gap), "fee_saved_over_10_years": _r(ten),
        "long_term_gain": _r(lt_gain), "short_term_gain": _r(st_gain),
        "locked_elss_units": h.get("locked_units") or 0,
        "tax_free_limit_left": _r(headroom),
        "tax_if_switched_fully_today": None if tax_lt is None else _r(tax_lt + tax_st),
        "tax_note": tax_note,
        "units_turn_long_term_on": h.get("st_turns_lt_on"),
        "assumption": f"{int(ASSUMED_RETURN * 100)}% yearly return before costs, for the 10-year figure.",
    }


def sip_redirect(report: dict, fund: str) -> dict:
    """Savings from sending future SIP instalments of one fund to its direct plan instead."""
    h = find_fund(report, fund)
    if h is None:
        return {"error": f"No fund matching '{fund}' in this portfolio."}
    monthly = h.get("sip_monthly") or 0
    if not monthly:
        return {"fund": h["name"], "note": "No SIP instalment in the last 45 days for this fund."}
    if h["plan"] == "direct":
        return {"fund": h["name"], "note": "This SIP already goes into a direct plan."}
    gap = (h.get("gap_pp") or report["leak"]["median_gap_pp"]) / 100
    ten = sip_future_value(monthly, ASSUMED_RETURN) - sip_future_value(monthly, ASSUMED_RETURN - gap)
    return {"fund": h["name"], "monthly_sip": _r(monthly), "saved_in_first_year": _r(monthly * 12 * gap),
            "extra_wealth_after_10_years": _r(ten), "tax_cost": 0,
            "how": "Start a new SIP in the direct plan and stop the regular one. No units are sold, so no tax."}


def explain(term: str) -> dict:
    t = term.lower().strip()
    for key, text in GLOSSARY.items():
        if key in t or t in key:
            return {"term": key, "meaning": text}
    best = difflib.get_close_matches(t, list(GLOSSARY), n=1, cutoff=0.4)
    return {"term": best[0], "meaning": GLOSSARY[best[0]]} if best else {"error": f"No explanation for '{term}'."}
