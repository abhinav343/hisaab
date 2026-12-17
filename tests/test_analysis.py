from datetime import date

import pytest

from hisaab.benchmark import nifty_counterfactual
from hisaab.costs import regular_leak
from hisaab.model import Holding, Portfolio, Txn
from hisaab.plan import actions
from hisaab.report import build_report
from hisaab.tax import EXEMPTION, harvest, tax_year

AS_OF = date(2026, 12, 17)


def buy(d, units, nav, kind="PURCHASE"):
    return Txn(date=d, kind=kind, amount=units * nav, units=units, nav=nav)


def sell(d, units, nav):
    return Txn(date=d, kind="REDEMPTION", amount=-units * nav, units=-units, nav=nav)


def holding(name, txns, nav, plan="direct", fund_type="EQUITY", amfi="1", elss=False):
    units = sum(t.units or 0 for t in txns)
    return Holding(name=name, amfi=amfi, isin=None, amc="Demo", fund_type=fund_type, plan=plan, is_elss=elss,
                   units=units, nav=nav, value=units * nav, nav_date=AS_OF, txns=txns)


def pf(*hs, closed=()):
    return Portfolio(as_of=AS_OF, holdings=list(hs), closed=list(closed), source="CAMS")


def test_tax_year_bounds():
    assert tax_year(date(2026, 12, 17)) == (date(2026, 4, 1), date(2027, 3, 31))
    assert tax_year(date(2027, 2, 1)) == (date(2026, 4, 1), date(2027, 3, 31))
    assert tax_year(date(2027, 4, 1)) == (date(2027, 4, 1), date(2028, 3, 31))


def test_headroom_reduced_by_this_years_realised_ltcg_only():
    old_sale = holding("Old", [buy(date(2020, 1, 1), 100, 100), sell(date(2025, 6, 1), 100, 300)], 300)
    this_year = holding("Sold", [buy(date(2021, 1, 1), 100, 100), sell(date(2026, 6, 1), 100, 500)], 500, amfi="2")
    view = harvest(pf(closed=[old_sale, this_year]))
    assert view.realised_ltcg == pytest.approx(40_000)
    assert view.headroom == pytest.approx(EXEMPTION - 40_000)


def test_harvest_respects_fifo_short_term_lot_blocks_later_lots():
    # Oldest lot long-term, then a short-term lot, then nothing older: only the first lot is harvestable.
    h = holding("F", [buy(date(2024, 1, 1), 100, 100), buy(date(2026, 6, 1), 100, 150)], 200)
    view = harvest(pf(h))
    hv = view.by_fund["F"]
    assert hv.lt_units == pytest.approx(100)
    assert hv.lt_gain == pytest.approx(100 * 100)
    assert hv.st_units == pytest.approx(100)
    assert hv.st_turns_lt_on == date(2027, 6, 2)


def test_elss_units_younger_than_three_years_are_locked():
    h = holding("E", [buy(date(2022, 1, 1), 10, 100), buy(date(2024, 6, 1), 10, 100)], 300, elss=True)
    hv = harvest(pf(h)).by_fund["E"]
    assert hv.lt_units == pytest.approx(10)        # 2022 lot is past lock-in, 2024 lot is not
    assert hv.locked_units == pytest.approx(10)


def test_debt_funds_never_harvested():
    h = holding("D", [buy(date(2020, 1, 1), 10, 1000)], 2000, fund_type="DEBT")
    assert harvest(pf(h)).by_fund["D"].lt_gain == 0


def test_regular_leak_uses_pair_gap():
    h = holding("Reg", [buy(date(2020, 1, 1), 1000, 100)], 200, plan="regular", amfi="111")
    pairs = {"111": {"direct_amfi": "222", "direct_name": "Reg - Direct", "gap_pp": 1.0}}
    leaks = regular_leak(pf(h), pairs)
    assert len(leaks) == 1
    assert leaks[0].annual == pytest.approx(2000)
    # 2,00,000 for ten years at 12% vs 11%
    assert leaks[0].ten_year == pytest.approx(200_000 * (1.12 ** 10 - 1.11 ** 10), rel=1e-9)


def test_regular_without_known_twin_uses_median_gap_and_says_so():
    h = holding("Reg", [buy(date(2020, 1, 1), 1000, 100)], 200, plan="regular", amfi="999")
    leaks = regular_leak(pf(h), {})
    assert leaks[0].gap_pp == pytest.approx(1.32) and leaks[0].estimated


def test_switch_action_fits_inside_headroom_tax_free():
    reg = holding("Reg", [buy(date(2021, 1, 1), 1000, 100)], 150, plan="regular", amfi="111")
    pairs = {"111": {"direct_amfi": "222", "direct_name": "Reg - Direct", "gap_pp": 1.0}}
    acts = actions(pf(reg), pairs)
    sw = acts[0]
    assert sw.kind == "switch"
    assert sw.units == pytest.approx(1000)
    assert sw.gain_used == pytest.approx(50_000)
    assert sw.tax_now == 0


def test_switch_larger_than_headroom_is_split():
    reg = holding("Reg", [buy(date(2021, 1, 1), 1000, 100)], 400, plan="regular", amfi="111")
    pairs = {"111": {"direct_amfi": "222", "direct_name": "Reg - Direct", "gap_pp": 1.0}}
    sw = actions(pf(reg), pairs)[0]
    assert sw.gain_used == pytest.approx(EXEMPTION)
    assert sw.units == pytest.approx(EXEMPTION / 300)
    assert sw.tax_now == 0
    assert sw.tax_if_all_now == pytest.approx((300_000 - EXEMPTION) * 0.125)
    later = [a for a in actions(pf(reg), pairs) if a.kind == "switch_later"][0]
    assert later.units == pytest.approx(1000 - EXEMPTION / 300)
    assert later.when == "2027-04-01"


def test_running_sip_in_regular_plan_comes_first():
    sips = [buy(date(2026, m, 5), 99.995, 100, kind="PURCHASE_SIP") for m in range(1, 13)]
    sips += [Txn(date=date(2026, m, 5), kind="STAMP_DUTY_TAX", amount=0.5, units=None, nav=None) for m in range(1, 13)]
    reg = holding("Reg", sips, 100, plan="regular", amfi="111")
    pairs = {"111": {"direct_amfi": "222", "direct_name": "Reg - Direct", "gap_pp": 1.0}}
    first = actions(pf(reg), pairs)[0]
    assert first.kind == "redirect_sip"
    assert first.monthly == pytest.approx(10_000)
    assert first.saves_per_year == pytest.approx(1_200)


def test_no_zero_unit_switches_once_headroom_is_spent():
    a = holding("A", [buy(date(2021, 1, 1), 1000, 100)], 400, plan="regular", amfi="1")
    b = holding("B", [buy(date(2021, 1, 1), 1000, 100)], 400, plan="regular", amfi="2")
    acts = actions(pf(a, b), {})
    assert all(x.units > 0 or x.kind == "redirect_sip" for x in acts)


def test_harvest_action_uses_leftover_headroom_on_direct_fund():
    d = holding("Dir", [buy(date(2021, 1, 1), 1000, 100)], 160)
    acts = actions(pf(d), {})
    hv = [a for a in acts if a.kind == "harvest"][0]
    assert hv.gain_used == pytest.approx(60_000)
    assert hv.future_tax_saved == pytest.approx(60_000 * 0.125)


def test_counterfactual_same_cash_into_index():
    nav = {date(2025, 1, 1): 100.0, date(2026, 12, 16): 120.0}
    h = holding("F", [buy(date(2025, 1, 1), 100, 50)], 60)  # invested 5000, now 6000
    b = nifty_counterfactual(pf(h), nav)
    assert b.invested == pytest.approx(5000)
    assert b.actual_value == pytest.approx(6000)
    assert b.index_value == pytest.approx(6000)  # 50 index units x 120


def test_report_is_json_safe_and_has_no_pii():
    import json
    reg = holding("Reg", [buy(date(2021, 1, 1), 1000, 100)], 150, plan="regular", amfi="111")
    rep = build_report(pf(reg), pairs={}, nifty_nav={date(2021, 1, 1): 10.0, date(2026, 12, 16): 20.0})
    s = json.dumps(rep)
    assert rep["summary"]["value"] == pytest.approx(150_000)
    assert rep["actions"] and rep["tax"]["headroom"] == pytest.approx(EXEMPTION)
    assert "folio" not in s.lower()
