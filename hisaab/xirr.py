"""Annualised return for irregular cash flows (XIRR)."""
from __future__ import annotations

from datetime import date


def _npv(rate: float, flows: list[tuple[float, float]]) -> float:
    return sum(cf / (1.0 + rate) ** t for t, cf in flows)


def xirr(flows: list[tuple[date, float]]) -> float | None:
    """Rate r with sum(cf / (1+r)^(days/365)) = 0. Outflows negative, inflows positive.

    Returns None when there is no answer (all flows one sign, or no flows).
    Uses bisection on a bracket, so it never diverges.
    """
    flows = [(d, float(cf)) for d, cf in flows if cf]
    if not flows or all(cf > 0 for _, cf in flows) or all(cf < 0 for _, cf in flows):
        return None
    t0 = min(d for d, _ in flows)
    yf = [((d - t0).days / 365.0, cf) for d, cf in flows]
    if max(t for t, _ in yf) == 0:
        return None

    lo, hi = -0.9999, 1.0
    f_lo = _npv(lo, yf)
    f_hi = _npv(hi, yf)
    while f_lo * f_hi > 0 and hi < 1e6:
        hi *= 4
        f_hi = _npv(hi, yf)
    if f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        f_mid = _npv(mid, yf)
        if abs(f_mid) < 1e-9 or hi - lo < 1e-10:
            return mid
        if f_lo * f_mid < 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2
