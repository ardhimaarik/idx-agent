"""Legacy-profile broker tests (IDX mechanics). Env is set in conftest.py."""

import pytest

from idx_agent import broker, data  # noqa: E402
from idx_agent.config import get_settings  # noqa: E402
from idx_agent.idx_rules import lots_for_budget, price_limits, round_to_tick, tick_size  # noqa: E402


def test_tick_sizes():
    assert tick_size(150) == 1
    assert tick_size(200) == 2
    assert tick_size(1995) == 5
    assert tick_size(4990) == 10
    assert tick_size(9000) == 25


def test_round_to_tick():
    assert round_to_tick(9013, "down") == 9000
    assert round_to_tick(9013, "up") == 9025
    assert round_to_tick(1233) == 1235
    assert round_to_tick(10) == 50  # floor price


def test_price_limits():
    assert price_limits(1000, 15) == (850, 1250)  # ARA 25%
    assert price_limits(100, None) == (65, 135)  # symmetric 35%
    lo, hi = price_limits(9000, 15)
    assert hi == 10800 and lo == 7650


def test_lots_for_budget():
    assert lots_for_budget(1_000_000, 1000) == 10
    assert lots_for_budget(1_000_000, 1000, fee_pct=0.15) == 9


@pytest.fixture
def prices(monkeypatch):
    book = {"BBCA": (9000.0, 9000.0), "TLKM": (3000.0, 3000.0)}

    def fake_quote(t):
        p, prev = book[t.upper()]
        return data.Quote(t.upper(), p, prev, 0, 0, "2026-12-30")

    monkeypatch.setattr(data, "quote", fake_quote)
    monkeypatch.setattr(get_settings(), "strategy_profile", "legacy")
    broker.reset_account()
    return book


def test_buy_sell_roundtrip(prices):
    f = broker.buy("BBCA", 10)
    assert f.price == 9000 and f.lots == 10
    pf = broker.portfolio()
    assert pf["positions"][0]["shares"] == 1000
    assert pf["cash"] == pytest.approx(100_000_000 - 9_000_000 * 1.0015)

    prices["BBCA"] = (9900.0, 9000.0)
    s = broker.sell("BBCA")
    assert s.realized_pnl == pytest.approx(9_900_000 * (1 - 0.0025) - 9_000_000)
    assert broker.portfolio()["positions"] == []


def test_position_limit(prices):
    with pytest.raises(broker.OrderError, match="max"):
        broker.buy("BBCA", 20)  # 18M = 18% > 15%


def test_auto_rejection(prices):
    prices["TLKM"] = (3000.0, 2000.0)  # +50% vs prev close
    with pytest.raises(broker.OrderError, match="auto-rejection"):
        broker.buy("TLKM", 1)


def test_size_swing():
    # equity 100M, risk 1% = 1M; risk/share 200 -> 50 lots; cap 15% of 100M at 5000 = 29 lots
    assert broker.size_swing(100_000_000, 100_000_000, 5000, 4800) == 29
    assert broker.size_swing(100_000_000, 100_000_000, 5000, 4000) == 10
