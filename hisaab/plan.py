"""Turn the analyses into a short list of things to do before 31 March, biggest rupee effect first.

The one shared resource is the tax-free long-term gain (Rs 1,25,000 a tax
year). It is spent first on moving regular-plan money to the same fund's
direct plan (that saving repeats every year), then on "harvesting": selling
and buying back a direct fund so the gain is booked tax-free and the
cost price resets higher.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import timedelta

from .costs import Leak, regular_leak
from .model import Portfolio
from .tax import EXEMPTION, LTCG_RATE, STCG_RATE, TaxView, harvest, units_for_gain


@dataclass
class Action:
    kind: str                    # switch | switch_later | switch_debt | harvest | loss
    fund: str
    units: float
    amount: float
    gain_used: float = 0.0
    tax_now: float = 0.0
    tax_if_all_now: float = 0.0
    gain_left: float = 0.0           # switch_later: gain still inside the units left to move
    tax_if_all_at_once: float = 0.0  # switch_later: tax if they all move in one tax year
    slab_gain: float = 0.0           # switch_debt: the part of the gain taxed at the income slab
    saves_per_year: float = 0.0
    saves_10y: float = 0.0
    future_tax_saved: float = 0.0
    tax_saved_now: float = 0.0
    target: str | None = None
    when: str | None = None
    monthly: float = 0.0             # redirect_sip: the SIP instalment
    relocks: bool = False            # ELSS: switched units start a new 3-year lock-in

    @property
    def score(self) -> float:
        return self.saves_10y + self.future_tax_saved + self.tax_saved_now

    def to_dict(self) -> dict:
        d = asdict(self)
        d["score"] = self.score
        return d


def _switch_actions(p: Portfolio, leaks: list[Leak], view: TaxView, headroom: float) -> tuple[list[Action], float]:
    out = []
    holdings = {h.name: h for h in p.holdings}

    def saving_per_rupee_of_gain(leak: Leak) -> float:
        # Spend the tax-free gain where each rupee of gain moves the most yearly cost out of regular plans.
        ft = view.by_fund[leak.name]
        lt_value = ft.lt_units * holdings[leak.name].nav
        return leak.gap_pp * lt_value / max(ft.lt_gain, 1.0)

    for leak in sorted(leaks, key=saving_per_rupee_of_gain, reverse=True):
        h = holdings[leak.name]
        ft = view.by_fund[h.name]
        target = leak.direct_name or "the direct plan of the same fund"
        if h.fund_type != "EQUITY":
            gain = max(0.0, ft.unrealised_gain)
            out.append(Action("switch_debt", h.name, h.units, h.value, gain_used=gain,
                              tax_now=max(0.0, ft.debt_lt_gain) * LTCG_RATE, slab_gain=max(0.0, ft.debt_slab_gain),
                              saves_per_year=leak.annual, saves_10y=leak.ten_year, target=target))
            continue
        if ft.lt_units > 1e-9 and (headroom > 1.0 or ft.lt_gain <= 0):
            units, gain = units_for_gain(ft, headroom) if ft.lt_gain > headroom else (ft.lt_units, ft.lt_gain)
            share = units / h.units if h.units else 0
            full_gain = max(0.0, ft.lt_gain)
            out.append(Action(
                "switch", h.name, units, units * h.nav, gain_used=max(0.0, gain), tax_now=0.0,
                tax_if_all_now=max(0.0, full_gain - headroom) * LTCG_RATE,
                saves_per_year=leak.annual * share, saves_10y=leak.ten_year * share, target=target,
                relocks=h.is_elss))
            headroom = max(0.0, headroom - max(0.0, gain))
        switched_now = out[-1].units if out and out[-1].fund == h.name and out[-1].kind == "switch" else 0.0
        rest = h.units - switched_now
        if rest > 1e-6:
            share = rest / h.units
            dates = []
            if ft.lt_units - switched_now > 1e-6:      # long-term units left over: next tax year's limit
                dates.append(view.end + timedelta(days=1))
            if ft.st_turns_lt_on:
                dates.append(ft.st_turns_lt_on)
            if not dates and ft.unlocks_on:            # everything left is locked ELSS
                dates.append(ft.unlocks_on)
            when = max(dates).isoformat() if dates else None
            booked = out[-1].gain_used if switched_now else 0.0
            gain_left = max(0.0, ft.unrealised_gain - booked)
            out.append(Action("switch_later", h.name, rest, rest * h.nav, gain_left=gain_left,
                              tax_if_all_at_once=max(0.0, gain_left - EXEMPTION) * LTCG_RATE,
                              saves_per_year=leak.annual * share, saves_10y=leak.ten_year * share,
                              target=target, when=when, relocks=h.is_elss))
    return out, headroom


def sip_future_value(monthly: float, annual_return: float, months: int = 120) -> float:
    r = (1 + annual_return) ** (1 / 12) - 1
    return monthly * (((1 + r) ** months - 1) / r) * (1 + r)


def active_sip(h, as_of) -> float:
    """Monthly SIP instalment if one ran in the last 45 days, else 0."""
    recent = [abs(t.amount or 0) for t in h.txns if t.kind == "PURCHASE_SIP" and 0 <= (as_of - t.date).days <= 45]
    stamp = [abs(t.amount or 0) for t in h.txns if t.kind == "STAMP_DUTY_TAX" and 0 <= (as_of - t.date).days <= 45]
    if not recent:
        return 0.0
    return round(max(recent) + (max(stamp) if stamp else 0.0), -1) or max(recent)


def _redirect_sip_actions(p: Portfolio, leaks: list[Leak]) -> list[Action]:
    from .costs import assumed_return
    holdings = {h.name: h for h in p.holdings}
    out = []
    for leak in leaks:
        h = holdings[leak.name]
        monthly = active_sip(h, p.as_of)
        if monthly <= 0:
            continue
        g, growth = leak.gap_pp / 100, assumed_return(h.fund_type)
        ten = sip_future_value(monthly, growth) - sip_future_value(monthly, growth - g)
        out.append(Action("redirect_sip", h.name, 0.0, monthly * 12, monthly=monthly,
                          saves_per_year=monthly * 12 * g, saves_10y=ten,
                          target=leak.direct_name or "the direct plan of the same fund", relocks=h.is_elss))
    return out


def _harvest_actions(p: Portfolio, view: TaxView, headroom: float, skip: set[str]) -> list[Action]:
    out = []
    candidates = sorted((view.by_fund[h.name] for h in p.holdings if h.name not in skip and h.plan == "direct"),
                        key=lambda f: -f.lt_gain)
    for ft in candidates:
        if headroom < 500:
            break
        if ft.lt_gain <= 0:
            continue
        units, gain = units_for_gain(ft, headroom)
        if gain <= 0:
            continue
        out.append(Action("harvest", ft.name, units, units * ft.nav, gain_used=gain,
                          future_tax_saved=gain * LTCG_RATE))
        headroom -= gain
    return out


def _loss_actions(p: Portfolio, view: TaxView) -> list[Action]:
    taxable_lt = max(0.0, view.realised_ltcg - EXEMPTION)
    taxable_st = max(0.0, view.realised_stcg)
    if taxable_lt + taxable_st <= 0:
        return []
    out = []
    for h in p.holdings:
        ft = view.by_fund[h.name]
        if h.fund_type != "EQUITY" or ft.unrealised_gain >= 0:
            continue
        loss = -ft.unrealised_gain
        use_st = min(loss, taxable_st)
        use_lt = min(loss - use_st, taxable_lt)
        saved = use_st * STCG_RATE + use_lt * LTCG_RATE
        if saved > 0:
            out.append(Action("loss", h.name, h.units, h.value, gain_used=-(use_st + use_lt), tax_saved_now=saved))
            taxable_st -= use_st
            taxable_lt -= use_lt
    return out


def actions(p: Portfolio, pairs: dict, view: TaxView | None = None) -> list[Action]:
    view = view or harvest(p)
    leaks = regular_leak(p, pairs)
    switches, headroom = _switch_actions(p, leaks, view, view.headroom)
    switched = {a.fund for a in switches}
    out = switches + _harvest_actions(p, view, headroom, switched) + _loss_actions(p, view)
    sips = _redirect_sip_actions(p, leaks)
    now = [a for a in out if a.kind != "switch_later"]
    later = [a for a in out if a.kind == "switch_later"]
    sips.sort(key=lambda a: -a.score)
    now.sort(key=lambda a: -a.score)
    later.sort(key=lambda a: -a.score)
    return sips + now + later
