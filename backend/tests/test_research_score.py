"""Research scorecard: how verdicts and fair values held up after 3/6/12 months (no network)."""

from datetime import timedelta

import pandas as pd
import pytest
from sqlmodel import select

from idx_agent import data, research_score as rs
from idx_agent.db import Research, now_wib, session


@pytest.fixture
def reports(monkeypatch):
    today = now_wib()
    days = pd.date_range(end=today.date(), periods=400, freq="D")
    # stock doubles linearly over the window; IHSG flat
    stock = pd.DataFrame({"close": [1000 + i * 1000 / 399 for i in range(400)]}, index=days)
    ihsg = pd.DataFrame({"close": [7000.0] * 400}, index=days)
    monkeypatch.setattr(data, "history", lambda t, period="1y": ihsg if t == "^JKSE" else stock)
    with session() as s:
        for r in s.exec(select(Research)).all():
            s.delete(r)
        old = today - timedelta(days=399)
        s.add(Research(ticker="AAAA", kind="deep", content="x", verdict="BUY", price_at=1000.0,
                       fair_low=1800.0, fair_high=2200.0, created_at=old))
        s.add(Research(ticker="BBBB", kind="deep", content="x", verdict="SELL", price_at=1000.0, created_at=old))
        s.add(Research(ticker="CCCC", kind="deep", content="x", verdict="BUY", price_at=1000.0,
                       created_at=today - timedelta(days=10)))  # too recent to score
        s.add(Research(ticker="MARKET", kind="brief", content="x", created_at=old))  # briefs are ignored
        s.commit()


def test_scorecard(reports):
    out = rs.scorecard()
    assert len(out["reports"]) == 3
    a = next(r for r in out["reports"] if r["ticker"] == "AAAA")
    h12 = a["horizons"]["12m"]
    assert h12["excess_pct"] == pytest.approx(h12["return_pct"]) and h12["return_pct"] > 80
    assert h12["right"] is True and h12["toward_fair"] is True
    b = next(r for r in out["reports"] if r["ticker"] == "BBBB")
    assert b["horizons"]["3m"]["right"] is False  # SELL, but the stock outperformed
    c = next(r for r in out["reports"] if r["ticker"] == "CCCC")
    assert c["horizons"]["3m"] is None
    s3 = out["summary"]["3m"]
    assert s3["scored"] == 2 and s3["right"] == 1 and s3["pending"] == 1 and s3["toward_fair"] == 1
