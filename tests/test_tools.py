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


def test_switch_next_year_uses_a_fresh_limit(priya):
    r = tools.switch_cost(priya, "HDFC Mid Cap")
    h = tools.find_fund(priya, "HDFC Mid Cap")
    assert r["next_tax_year_starts_on"] == "2027-04-01"
    assert r["tax_if_switched_fully_in_next_tax_year"] == round((h["lt_gain"] + h["st_gain"] - 125_000) * 0.125)


def test_booking_advice_is_stated_in_words(priya):
    def report(name):
        data = json.loads((ROOT / "samples" / f"{name}.json").read_text())
        return build_report(Portfolio.from_casparser(data), fund_pairs(), nav_history())
    assert tools.harvest_note(priya).startswith("Yes")
    assert tools.harvest_note(report("ananya")).startswith("Not yet") and "February 2027" in tools.harvest_note(report("ananya"))
    assert tools.harvest_note(report("rakesh")).startswith("No.")


def test_action_list_names_say_what_each_tax_covers(priya):
    from hisaab.faithful import for_model
    rows = for_model(tools.action_list(priya))
    elss = next(r for r in rows if r["kind"] == "switch")
    assert elss["tax_on_this_step"] == "Rs 0"
    assert elss["tax_if_the_whole_fund_moved_today_instead"] == "Rs 6,219"
    assert elss["units_to_move"] == 2630
    # every figure except unit counts reaches the model as finished text
    assert not [k for r in rows for k, v in r.items()
                if isinstance(v, (int, float)) and not isinstance(v, bool) and k != "units_to_move"]


def test_debt_funds_use_a_lower_growth_rate():
    data = json.loads((ROOT / "samples" / "rakesh.json").read_text())
    r = build_report(Portfolio.from_casparser(data), fund_pairs(), nav_history())
    debt = tools.switch_cost(r, "HDFC Short Term")
    assert debt["assumption"].startswith("7%")
    action = next(a for a in r["actions"] if a["kind"] == "switch_debt")
    item = next(i for i in r["leak"]["items"] if "Short Term" in i["name"])
    assert round(action["saves_10y"]) == round(item["ten_year"]) < 18_000
    assert tools.action_list(r)[0]["note"].startswith("Optional")
