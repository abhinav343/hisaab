"""Check the capital-gains engine against an independent implementation.

casparser ships its own FIFO capital-gains calculator. This script builds random
equity portfolios (SIPs, lump sums, partial and full redemptions over 2018-2026),
runs both calculators, and compares long- and short-term gains for every fund and
every tax year. It also checks the three sample investors.

    python evals/run_engine.py [--n 300] [--seed 7]
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from casparser.analysis.gains import CapitalGainsReport  # noqa: E402
from casparser.types import CASData  # noqa: E402

from hisaab.dates import long_term_from  # noqa: E402
from hisaab.lots import fifo_lots  # noqa: E402
from hisaab.model import Portfolio  # noqa: E402
from hisaab.tax import tax_year  # noqa: E402

TOL_ABS = 1.0          # rupees
TOL_REL = 1e-4         # 0.01 %


def ours(data: dict) -> dict[tuple[str, str], list[float]]:
    out: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0.0])
    p = Portfolio.from_casparser(data)
    for h in p.all_schemes():
        if h.fund_type != "EQUITY":
            continue
        for r in fifo_lots(h.txns)[1]:
            start, _ = tax_year(r.sell_date)
            fy = f"FY{start.year}-{(start.year + 1) % 100:02d}"
            out[(fy, h.name)][0 if r.sell_date >= long_term_from(r.buy_date) else 1] += r.gain
    return out


def theirs(data: dict) -> dict[tuple[str, str], list[float]]:
    out: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0.0])
    for g in CapitalGainsReport(CASData(**data)).gains:
        out[(g.fy, g.fund.scheme)][0] += float(g.ltcg)
        out[(g.fy, g.fund.scheme)][1] += float(g.stcg)
    return out


def close(a: float, b: float) -> bool:
    return abs(a - b) <= max(TOL_ABS, TOL_REL * max(abs(a), abs(b)))


def random_portfolio(rng: random.Random, i: int) -> dict:
    """One folio, one equity fund, a random NAV walk and random buys and sells."""
    nav, d, units, txns = 10.0 + rng.random() * 90, date(2018, 2, 5), 0.0, []
    end = date(2026, 12, 15)
    sip = rng.choice([0, 1000, 5000, 10000])
    while d < end:
        nav *= 1 + rng.gauss(0.009, 0.05)
        nav = max(nav, 1.0)
        n = round(nav, 4)
        buy = sip if sip else (rng.choice([0, 0, 0, 25000, 100000]))
        if buy:
            u = round(buy / n, 3)
            units = round(units + u, 3)
            txns.append(dict(date=d.isoformat(), description="Purchase", amount=f"{u * n:.2f}", units=f"{u:.3f}",
                             nav=f"{n:.4f}", balance=f"{units:.3f}", type="PURCHASE_SIP" if sip else "PURCHASE"))
        if units > 1 and rng.random() < 0.06:
            u = round(units * rng.choice([0.1, 0.3, 0.5, 1.0]), 3)
            units = round(units - u, 3)
            txns.append(dict(date=(d + timedelta(days=9)).isoformat(), description="Redemption", amount=f"{-u * n:.2f}",
                             units=f"{-u:.3f}", nav=f"{n:.4f}", balance=f"{units:.3f}", type="REDEMPTION"))
        d = d + timedelta(days=30 + rng.randint(0, 3))
    name = f"Random Equity Fund {i} - Direct Plan - Growth"
    scheme = dict(scheme=name, advisor="", rta_code="X", rta="CAMS", type="EQUITY", isin=None, amfi=str(900000 + i),
                  nominees=[], open="0.000", close=f"{units:.3f}", close_calculated=f"{units:.3f}",
                  valuation=dict(date=end.isoformat(), nav=f"{nav:.4f}", value=f"{units * nav:.2f}"), transactions=txns)
    return dict(statement_period={"from": "01-Jan-2018", "to": "15-Dec-2026"}, file_type="CAMS", cas_type="DETAILED",
                investor_info=dict(name="", email="", address="", mobile=""),
                folios=[dict(folio=f"R/{i}", amc="Random AMC", PAN=None, KYC="OK", PANKYC="OK", schemes=[scheme])])


def compare(data: dict) -> tuple[int, int, float, list[str]]:
    a, b = ours(data), theirs(data)
    checks = fails = 0
    worst = 0.0
    notes = []
    for key in sorted(set(a) | set(b)):
        for j, kind in enumerate(("LTCG", "STCG")):
            x, y = a.get(key, [0, 0])[j], b.get(key, [0, 0])[j]
            checks += 1
            worst = max(worst, abs(x - y))
            if not close(x, y):
                fails += 1
                notes.append(f"{key[0]} {key[1][:40]} {kind}: ours {x:,.2f} vs casparser {y:,.2f}")
    return checks, fails, worst, notes


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    rows = []
    for s in ("priya", "rakesh", "ananya"):
        c, f, w, notes = compare(json.loads((ROOT / "samples" / f"{s}.json").read_text()))
        rows.append((f"sample: {s}", c, f, w))
        for n in notes:
            print("  MISMATCH", n)

    rng = random.Random(args.seed)
    tc = tf = sells = 0
    tw = 0.0
    for i in range(args.n):
        data = random_portfolio(rng, i)
        sells += sum(t["type"] == "REDEMPTION" for t in data["folios"][0]["schemes"][0]["transactions"])
        c, f, w, notes = compare(data)
        tc, tf, tw = tc + c, tf + f, max(tw, w)
        for n in notes[:3]:
            print("  MISMATCH", n)
    rows.append((f"random portfolios: {args.n} ({sells} redemptions)", tc, tf, tw))

    print(f"\n{'case':<48}{'checks':>8}{'fails':>7}{'max diff (Rs)':>15}")
    for name, c, f, w in rows:
        print(f"{name:<48}{c:>8}{f:>7}{w:>15,.2f}")
    sys.exit(1 if any(r[2] for r in rows) else 0)


if __name__ == "__main__":
    main()
