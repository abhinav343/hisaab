"""Rules that are easy to get wrong by hand: 2018 grandfathering, debt funds, moves left for later."""
from datetime import date

import pytest

from hisaab.data import nav_2018
from hisaab.lots import tax_cost
from hisaab.plan import actions
from hisaab.tax import EXEMPTION, harvest
from hisaab.tools import days_left
from test_analysis import buy, holding, pf, sell

OLD, NEW = date(2016, 5, 2), date(2018, 2, 1)


@pytest.mark.parametrize("bought, cost, price, nav_2018_, expected", [
    (OLD, 100, 500, 250, 250),    # 2018 price is higher than cost: use it
    (OLD, 300, 500, 250, 300),    # cost is higher: keep it
    (OLD, 100, 200, 250, 200),    # sold below the 2018 price: no gain, and no invented loss
    (OLD, 300, 200, 250, 300),    # a real loss stays a loss
    (NEW, 100, 500, 250, 100),    # bought on 1 Feb 2018: rule does not apply
    (OLD, 100, 500, None, 100),   # no 2018 price known
])
def test_grandfathered_cost(bought, cost, price, nav_2018_, expected):
    assert tax_cost(bought, cost, price, nav_2018_) == expected


def test_grandfathering_lowers_both_open_and_booked_gains():
    h = holding("Old", [buy(OLD, 100, 100), sell(date(2026, 6, 1), 40, 500)], 500)
    h.nav_2018 = 250
    view = harvest(pf(h))
    assert view.realised_ltcg == pytest.approx(40 * 250)
    assert view.by_fund["Old"].lt_gain == pytest.approx(60 * 250)


def test_2018_prices_are_found_by_isin_and_by_code():
    assert nav_2018()["INF179K01CR2"] == nav_2018()["105758"] == pytest.approx(58.633)


def test_debt_units_before_april_2023_are_taxed_flat_and_newer_ones_at_slab():
    h = holding("Debt", [buy(date(2022, 4, 18), 100, 100), buy(date(2023, 4, 1), 100, 100)], 150,
                plan="regular", fund_type="DEBT")
    ft = harvest(pf(h)).by_fund["Debt"]
    assert (ft.debt_lt_gain, ft.debt_slab_gain) == (pytest.approx(5000), pytest.approx(5000))
    a = actions(pf(h), {})[0]
    assert a.kind == "switch_debt"
    assert a.tax_now == pytest.approx(625) and a.slab_gain == pytest.approx(5000)


def test_later_move_says_what_moving_it_all_at_once_would_cost():
    reg = holding("Reg", [buy(date(2021, 1, 1), 1000, 100)], 700, plan="regular")
    later = [a for a in actions(pf(reg), {}) if a.kind == "switch_later"][0]
    assert later.gain_left == pytest.approx(600_000 - EXEMPTION)
    assert later.tax_if_all_at_once == pytest.approx((600_000 - 2 * EXEMPTION) * 0.125)


def test_fully_locked_elss_gets_its_unlock_date():
    e = holding("E", [buy(date(2025, 6, 2), 10, 100)], 120, plan="regular", elss=True)
    later = [a for a in actions(pf(e), {}) if a.kind == "switch_later"][0]
    assert later.when == "2028-06-03"


def test_days_left_counts_from_today_not_the_statement():
    report = {"tax_year": {"end": "2027-03-31", "days_left": 105}}
    assert days_left(report, date(2026, 12, 20)) == 101
    assert days_left(report, date(2027, 4, 2)) == 0
