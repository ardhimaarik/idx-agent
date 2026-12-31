"""DCA vs a 'shadow IHSG' bought with the same money on the same dates, and the buy-zone scorecard."""

from datetime import datetime

import pandas as pd
import pytest

from idx_agent import performance as pf


def ihsg(points):
    return pd.Series({pd.Timestamp(d): v for d, v in points}).sort_index()


IHSG = ihsg([("2026-01-05", 1000), ("2026-02-02", 800), ("2026-03-02", 1000), ("2027-01-04", 1100)])


def test_shadow_ihsg_buys_with_each_contribution():
    flows = [(datetime(2026, 1, 5, 16), 1_000_000), (datetime(2026, 2, 2, 16), 1_000_000)]
    out = pf.compare(flows, IHSG, plan_value=2_300_000, now=pd.Timestamp("2026-03-02"))
    # 1,000 units at 1000 + 1,250 units at 800 = 2,250 units × 1000 now
    assert out["ihsg_value"] == pytest.approx(2_250_000)
    assert out["contributed"] == 2_000_000
    assert out["plan_return_pct"] == pytest.approx(15.0) and out["ihsg_return_pct"] == pytest.approx(12.5)
    assert out["plan_irr_pct"] is None  # under a year: annualising would mislead
    assert [m["month"] for m in out["months"]] == ["2026-01", "2026-02"]
    assert out["months"][1]["ihsg_at"] == 800 and out["months"][1]["ihsg_value_now"] == pytest.approx(1_250_000)


def test_irr_after_a_year_and_snapshot_series():
    flows = [(datetime(2026, 1, 5), 1_000_000)]
    snaps = [(datetime(2026, 2, 2, 16, 20), 900_000, 800.0)]
    out = pf.compare(flows, IHSG, plan_value=1_200_000, now=pd.Timestamp("2027-01-05"), snapshots=snaps)
    assert out["days"] == 365
    assert out["plan_irr_pct"] == pytest.approx(20.0, rel=0.01)
    assert out["ihsg_irr_pct"] == pytest.approx(10.0, rel=0.01)
    assert out["series"][0] == {"date": "2026-02-02", "contributed": 1_000_000, "plan": 900_000, "ihsg": 800_000}
    assert out["series"][-1]["date"] == "2027-01-05" and out["series"][-1]["ihsg"] == pytest.approx(1_100_000)


def test_no_contributions():
    assert pf.compare([], IHSG, plan_value=0, now=pd.Timestamp("2026-03-02"))["contributed"] == 0


def test_buy_zone_scorecard_groups_by_zone_at_purchase():
    orders = [
        {"ticker": "AAAA", "price": 100, "zone": "buy", "date": datetime(2026, 2, 2)},     # +50%, IHSG +25%
        {"ticker": "BBBB", "price": 100, "zone": "buy", "date": datetime(2026, 2, 2)},     # -10%
        {"ticker": "CCCC", "price": 100, "zone": "above fair", "date": datetime(2026, 1, 5)},  # +0%, IHSG +0%
        {"ticker": "DDDD", "price": 100, "zone": "", "date": datetime(2026, 1, 5)},          # not recorded
    ]
    last = {"AAAA": 150, "BBBB": 90, "CCCC": 100, "DDDD": 120}
    out = pf.score_zones(orders, last, IHSG, now=pd.Timestamp("2026-03-02"))
    buy = out["zones"]["buy"]
    assert buy["n"] == 2 and buy["avg_return_pct"] == pytest.approx(20.0)
    assert buy["avg_vs_ihsg_pct"] == pytest.approx(-5.0) and buy["beat_ihsg_pct"] == pytest.approx(50.0)
    assert out["zones"]["above fair"]["n"] == 1 and out["zones"]["fair"]["n"] == 0
    assert out["unrecorded"] == 1


def test_buys_record_the_zone(monkeypatch):
    from sqlmodel import select
    from idx_agent import broker
    from idx_agent.db import Order, session
    monkeypatch.setattr(broker, "_zone", lambda t: "buy")
    monkeypatch.setattr(broker, "_price", lambda t: (3000.0, 3000.0))
    broker.buy("TLKM", 1, bucket="core", source="test")
    with session() as s:
        o = s.exec(select(Order).where(Order.source == "test")).all()[-1]
    assert o.zone == "buy"


def test_deposits_are_dated_and_old_undated_money_counts_once():
    from sqlmodel import select
    from idx_agent import broker, dca
    from idx_agent.db import Account, Contribution, session
    broker.reset_account()
    with session() as s:  # an account from before contributions were dated
        a = s.get(Account, 1)
        a.contributed = 5_000_000
        s.add(a)
        s.commit()
    amount, _ = dca._deposit("2027-01")
    with session() as s:
        rows = s.exec(select(Contribution)).all()
        start = s.get(Account, 1).starting_cash
    assert [(r.month, r.amount) for r in rows] == [("2027-01", amount)]
    assert sum(a for _, a in pf._flows()) == pytest.approx(start + 5_000_000 + amount)
