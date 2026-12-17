from datetime import date

import pytest

from hisaab.lots import fifo_lots
from hisaab.model import Portfolio, Txn
from hisaab.xirr import xirr


def test_xirr_one_year_ten_percent():
    flows = [(date(2025, 1, 1), -1000.0), (date(2026, 1, 1), 1100.0)]
    assert xirr(flows) == pytest.approx(0.10, abs=1e-4)


def test_xirr_monthly_sip_flat_market_is_zero():
    flows = [(date(2025, m, 1), -100.0) for m in range(1, 13)]
    flows.append((date(2026, 1, 1), 1200.0))
    assert xirr(flows) == pytest.approx(0.0, abs=1e-6)


def test_xirr_needs_both_signs():
    assert xirr([(date(2025, 1, 1), -100.0)]) is None
    assert xirr([]) is None


def test_xirr_total_loss_is_minus_one_hundred_percent():
    flows = [(date(2025, 1, 1), -100.0), (date(2026, 1, 1), 0.0)]
    assert xirr(flows) is None or xirr(flows) == pytest.approx(-1.0, abs=1e-3)


def _buy(d, units, nav):
    return Txn(date=d, kind="PURCHASE", amount=units * nav, units=units, nav=nav)


def _sell(d, units, nav):
    return Txn(date=d, kind="REDEMPTION", amount=-units * nav, units=-units, nav=nav)


def test_fifo_sells_oldest_lot_first():
    txns = [_buy(date(2022, 1, 1), 10, 100), _buy(date(2024, 1, 1), 10, 150), _sell(date(2025, 6, 1), 15, 200)]
    open_lots, realised = fifo_lots(txns)
    assert len(open_lots) == 1
    assert open_lots[0].units == pytest.approx(5)
    assert open_lots[0].cost_per_unit == pytest.approx(150)
    assert [r.units for r in realised] == pytest.approx([10, 5])
    assert realised[0].gain == pytest.approx(10 * 100)
    assert realised[1].gain == pytest.approx(5 * 50)


def test_bonus_units_have_zero_cost():
    txns = [_buy(date(2022, 1, 1), 10, 100), Txn(date=date(2023, 1, 1), kind="BONUS", amount=None, units=10, nav=None)]
    open_lots, _ = fifo_lots(txns)
    assert sum(l.units for l in open_lots) == pytest.approx(20)
    assert open_lots[1].cost_per_unit == 0


def _cas(schemes, to="17-Dec-2026"):
    return {
        "statement_period": {"from": "01-Jan-2015", "to": to},
        "file_type": "CAMS",
        "cas_type": "DETAILED",
        "investor_info": {"name": "X", "email": "x@y.z", "address": "a", "mobile": "1"},
        "folios": [{"folio": "123/45", "amc": "Demo Mutual Fund", "PAN": "ABCDE1234F", "schemes": schemes}],
    }


def _scheme(name, txns, units, nav, type_="EQUITY", amfi="100"):
    return {
        "scheme": name, "advisor": "ARN-1", "rta_code": "X", "rta": "CAMS", "type": type_,
        "isin": "INF000000000", "amfi": amfi, "open": "0", "close": str(units), "close_calculated": str(units),
        "valuation": {"date": "2026-12-16", "nav": str(nav), "value": str(units * nav)},
        "transactions": txns,
    }


def _t(d, desc, amount, units, nav, kind):
    return {"date": d, "description": desc, "amount": amount, "units": units, "nav": nav, "balance": None, "type": kind}


def test_loader_reads_plan_type_and_drops_pii():
    d = _cas([
        _scheme("Demo Flexi Cap Fund - Regular Plan - Growth",
                [_t("2023-01-02", "SIP", "1000.00", "10.000", "100", "PURCHASE_SIP")], 10, 130),
        _scheme("Demo Liquid Fund - Direct Plan - Growth",
                [_t("2024-01-02", "Purchase", "5000", "5", "1000", "PURCHASE")], 5, 1100, type_="DEBT", amfi="200"),
        _scheme("Demo ELSS Tax Saver Fund - Direct Growth",
                [_t("2024-01-02", "Purchase", "5000", "50", "100", "PURCHASE")], 50, 120, amfi="300"),
    ])
    p = Portfolio.from_casparser(d)
    assert p.as_of == date(2026, 12, 17)
    names = {h.name: h for h in p.holdings}
    flexi = names["Demo Flexi Cap Fund - Regular Plan - Growth"]
    assert flexi.plan == "regular" and flexi.fund_type == "EQUITY" and flexi.value == pytest.approx(1300)
    assert names["Demo Liquid Fund - Direct Plan - Growth"].plan == "direct"
    assert names["Demo ELSS Tax Saver Fund - Direct Growth"].is_elss
    assert "ABCDE1234F" not in repr(p) and "x@y.z" not in repr(p)


def test_loader_keeps_fully_redeemed_scheme_out_of_holdings_but_in_history():
    d = _cas([
        _scheme("Gone Fund - Direct Growth",
                [_t("2022-01-03", "Purchase", "1000", "10", "100", "PURCHASE"),
                 _t("2026-06-01", "Redemption", "-2000", "-10", "200", "REDEMPTION")], 0, 210),
        _scheme("Kept Fund - Direct Growth",
                [_t("2022-01-03", "Purchase", "1000", "10", "100", "PURCHASE")], 10, 150, amfi="101"),
    ])
    p = Portfolio.from_casparser(d)
    assert [h.name for h in p.holdings] == ["Kept Fund - Direct Growth"]
    assert [h.name for h in p.closed] == ["Gone Fund - Direct Growth"]


def test_loader_rejects_summary_cas_without_transactions():
    d = _cas([_scheme("A Fund - Direct Growth", [], 10, 100)])
    d["cas_type"] = "SUMMARY"
    with pytest.raises(ValueError, match="detailed"):
        Portfolio.from_casparser(d)
