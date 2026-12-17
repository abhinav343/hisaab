import json
from pathlib import Path

import pytest

from hisaab import tools
from hisaab.data import fund_pairs, nav_history
from hisaab.model import Portfolio
from hisaab.report import build_report

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def priya():
    data = json.loads((ROOT / "samples" / "priya.json").read_text())
    return build_report(Portfolio.from_casparser(data), fund_pairs(), nav_history())


def test_find_fund_by_loose_name(priya):
    assert "Parag Parikh" in tools.find_fund(priya, "parag parikh")["name"]
    assert "Mid Cap" in tools.find_fund(priya, "hdfc midcap")["name"]
    assert tools.find_fund(priya, "zzzz qqq") is None


def test_switch_cost_has_tax_and_saving(priya):
    out = tools.switch_cost(priya, "Parag Parikh")
    assert out["fee_saved_per_year"] > 0
    assert out["tax_if_switched_fully_today"] > 0      # gain is far above the tax-free limit
    assert tools.switch_cost(priya, "UTI Nifty")["note"].startswith("This is already")


def test_sip_redirect_costs_no_tax(priya):
    out = tools.sip_redirect(priya, "HDFC Mid Cap")
    assert out["monthly_sip"] == 7500 and out["tax_cost"] == 0
    assert out["extra_wealth_after_10_years"] > out["saved_in_first_year"] > 0


def test_overview_numbers_match_report(priya):
    o = tools.overview(priya)
    assert o["portfolio_value"] == round(priya["summary"]["value"])
    assert o["tax_free_long_term_gain_left_this_year"] == 125000


def test_explain_known_and_unknown():
    assert "12.5%" in tools.explain("LTCG")["meaning"]
    assert "error" in tools.explain("quantum entanglement")
