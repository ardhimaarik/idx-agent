"""Backtest of the monthly DCA plan on historical prices (synthetic data, no network)."""

import pandas as pd
import pytest

from idx_agent import dca_backtest as bt

DAYS = pd.bdate_range("2020-01-01", "2021-12-31")


def _flat(px, start=None):
    idx = DAYS if start is None else DAYS[DAYS >= start]
    return pd.DataFrame({"close": [float(px)] * len(idx)}, index=idx)


def test_flat_prices_keep_the_money_minus_fees():
    out = bt.run({"A": 45.0, "B": 45.0}, {"A": _flat(1000), "B": _flat(1000)}, _flat(7000), {},
                 monthly=10_000_000, fee_pct=0.15, reserve_yield_pct=0.0)
    s = out["summary"]
    assert s["months"] == 24 and s["contributed"] == pytest.approx(240_000_000)
    assert s["final_nav"] == pytest.approx(240_000_000, rel=0.003)  # only buy fees lost
    assert s["final_nav"] < 240_000_000 and abs(s["irr_pct"]) < 0.5
    assert s["reserve"] == pytest.approx(0.10 * s["final_nav"], rel=0.02)  # reserve kept near 10% of NAV
    assert s["ihsg_final"] == pytest.approx(240_000_000)


def test_dividends_are_credited_and_rising_prices_give_positive_irr():
    a = pd.DataFrame({"close": [1000.0 * (1 + i / len(DAYS)) for i in range(len(DAYS))]}, index=DAYS)
    divs = {"A": [("2021-06-01", 50.0)]}
    out = bt.run({"A": 90.0}, {"A": a}, _flat(7000), divs, monthly=10_000_000, fee_pct=0.0, reserve_yield_pct=0.0)
    assert out["summary"]["dividends"] > 0 and out["summary"]["irr_pct"] > 20


def test_stock_listed_later_is_bought_only_once_it_trades():
    out = bt.run({"A": 45.0, "B": 45.0}, {"A": _flat(1000), "B": _flat(1000, start="2021-01-01")}, _flat(7000), {},
                 monthly=10_000_000, fee_pct=0.0, reserve_yield_pct=0.0)
    first = out["months"][0]
    assert first["holdings"].get("B", 0) == 0 and first["holdings"]["A"] > 0
    assert out["months"][-1]["holdings"]["B"] > 0
