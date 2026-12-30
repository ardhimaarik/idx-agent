"""Dividends and splits on the paper portfolio (no network)."""

from datetime import date, timedelta

import pytest
from sqlmodel import select

from idx_agent import corporate_actions as ca, data
from idx_agent.db import Account, Order, Position, now_wib, session


@pytest.fixture
def holding(monkeypatch):
    """1,000 TLKM shares opened 20 days ago; 200 more bought 2 days ago (after the ex-date below)."""
    today = now_wib().date()
    with session() as s:
        for m in (Position, Order):
            for r in s.exec(select(m)).all():
                s.delete(r)
        s.add(Position(ticker="TLKM", bucket="core", shares=1200, avg_price=3000.0,
                       opened_at=now_wib() - timedelta(days=20)))
        s.add(Order(ticker="TLKM", side="BUY", lots=2, price=3000.0, bucket="core",
                    created_at=now_wib() - timedelta(days=2)))
        s.commit()
        cash = s.get(Account, 1).cash
    ex = str(today - timedelta(days=5))
    acts = {"dividends": [(ex, 150.0), (str(today - timedelta(days=400)), 99.0)], "splits": []}
    monkeypatch.setattr(data, "corporate_actions", lambda t: acts)
    return today, ex, cash, acts


def test_dividend_paid_on_shares_held_at_ex_date_once(holding):
    today, ex, cash0, _ = holding
    out = ca.run(today)
    assert "Rp150,000" in out  # 150 × 1,000 (the 200 bought after the ex-date don't qualify)
    assert ca.run(today) == ""  # never twice
    with session() as s:
        assert s.get(Account, 1).cash == pytest.approx(cash0 + 150_000)
    assert ca.dividends_received() == pytest.approx(150_000)


def test_split_keeps_total_cost(holding, monkeypatch):
    today, ex, _, acts = holding
    acts["dividends"].clear()
    acts["splits"].append((ex, 5.0))
    ca.run(today)
    with session() as s:
        p = s.exec(select(Position)).first()
    assert p.shares == 1000 * 5 + 200 and p.avg_price * p.shares == pytest.approx(3000.0 * 1200)


def test_nothing_before_the_position_was_opened(holding):
    today, *_ = holding
    assert ca.run(today - timedelta(days=30)) == ""  # the ex-date was after "today" → not yet
