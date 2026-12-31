"""Screener failures: buying stops at once; selling is staged, late and only at or above fair value."""

import json
from datetime import timedelta

import pytest
from sqlmodel import select

from idx_agent import bibit, broker, dca, exits, guards, picker, proposals, screener, shariah, valuation
from idx_agent.db import (DcaPause, ExitWatch, JournalEntry, Order, Position, Proposal, aware, now_wib, session)


@pytest.fixture
def world(monkeypatch):
    """9 lots of UNTR held; everything in the model passes except what `screen()` says."""
    bibit.clear()
    with session() as s:
        for m in (ExitWatch, DcaPause, Proposal, Order, JournalEntry, Position):
            for r in s.exec(select(m)).all():
                s.delete(r)
        s.add(Position(ticker="UNTR", bucket="cyclical", shares=900, avg_price=25_000))
        s.commit()
    state = {"price": 24_000.0, "fair": 25_000.0}
    monkeypatch.setattr(valuation, "value", lambda t: {"fair": state["fair"], "zone": "fair"})
    monkeypatch.setattr(broker, "portfolio", lambda: {
        "equity": 100_000_000, "cash": 0, "reserve": 0,
        "positions": [{"ticker": p.ticker, "bucket": p.bucket, "shares": p.shares, "lots": p.shares // 100,
                       "price": state["price"], "avg_price": p.avg_price, "market_value": p.shares * state["price"]}
                      for p in _positions()]})
    return state


def _positions():
    with session() as s:
        return list(s.exec(select(Position)).all())


def screen(days_ago=0, failing=("UNTR",)):
    screener.RESULT.write_text(json.dumps({
        "criteria": list(picker.SCALES), "ran_at": (now_wib() - timedelta(days=days_ago)).isoformat(),
        "rows": [{"ticker": t, "fails": ["ROE 7% < 10%"] if t in failing else []}
                 for t in {*shariah.targets(), "UNTR"}]}))


def age(model, days):
    """Shift every row of a table into the past."""
    with session() as s:
        for r in s.exec(select(model)).all():
            r.created_at = aware(r.created_at) - timedelta(days=days)
            s.add(r)
        s.commit()


def test_no_screen_changes_nothing(world):
    assert exits.run() == [] and exits.watched() == {}


def test_first_failure_stops_buying_but_never_sells(world):
    world["price"] = 30_000.0  # well above fair value
    screen()
    exits.run()
    assert set(exits.watched()) == {"UNTR"}
    assert proposals.pending() == [] and guards.latest_sell_intent("UNTR") is None


def test_repeating_the_screen_soon_does_not_confirm(world):
    world["price"] = 30_000.0
    screen(days_ago=20)
    exits.run()
    screen()
    exits.run()
    assert guards.latest_sell_intent("UNTR") is None


def test_passing_again_clears_it(world):
    screen(days_ago=170)
    exits.run()
    screen(failing=())
    assert any("no exit reason any more" in x for x in exits.run())
    assert exits.watched() == {}


def test_confirmed_failure_waits_below_fair_value(world):
    screen(days_ago=170)
    exits.run()
    screen()
    exits.run()
    assert guards.latest_sell_intent("UNTR") is None and proposals.pending() == []


def test_confirmed_failure_sells_a_third_after_cooling_off_once_a_month(world):
    screen(days_ago=170)
    exits.run()
    screen()
    world["price"] = 25_000.0
    exits.run()
    assert guards.latest_sell_intent("UNTR") and proposals.pending() == []  # 7-day cooling-off first
    exits.run()
    assert proposals.pending() == []
    age(JournalEntry, 8)
    exits.run()
    (p,) = proposals.pending()
    assert (p.kind, p.side, p.lots, p.trigger) == ("EXIT", "SELL", 3, "ROTATION")
    exits.run()
    assert len(proposals.pending()) == 1  # not proposed twice
    with session() as s:  # pretend it filled: 6 of 9 lots left
        s.get(Proposal, p.id).status = "EXECUTED"
        s.exec(select(Position)).one().shares = 600
        s.commit()
    exits.run()
    assert proposals.pending() == []
    age(Proposal, 31)
    exits.run()
    assert [x.lots for x in proposals.pending()] == [3]  # a third of the original 9, not of the remaining 6


def test_only_one_stock_is_rotated_per_quarter(world):
    screen(days_ago=170)
    exits.run()
    screen()
    world["price"] = 25_000.0
    exits.run()
    age(JournalEntry, 8)
    with session() as s:
        s.add(Order(ticker="INCO", side="SELL", lots=1, price=1000, trigger="ROTATION", bucket="cyclical"))
        s.commit()
    exits.run()
    assert proposals.pending() == []


def test_a_year_of_failure_asks_for_a_review(world):
    screen(days_ago=370)
    exits.run()
    screen()
    assert any("over a year" in x for x in exits.run())
    assert not any("over a year" in x for x in exits.run())  # not every day


def test_above_fair_is_skipped_six_months_then_bought_again(world):
    months = [f"2027-{m:02d}" for m in range(1, 9)]
    got = [dca.above_fair_gate({"ICBP": "above fair", "TLKM": "buy", "MDKA": None}, m) for m in months]
    assert [skip for skip, _ in got] == [{"ICBP"}] * 6 + [set()] * 2
    assert [res for _, res in got] == [set()] * 6 + [{"ICBP"}] * 2
    dca.above_fair_gate({"ICBP": None}, "2027-09")  # valuation unavailable: count kept
    assert dca.above_fair_gate({"ICBP": "above fair"}, "2027-10")[1] == {"ICBP"}
    dca.above_fair_gate({"ICBP": "fair"}, "2027-11")
    assert dca.above_fair_gate({"ICBP": "above fair"}, "2027-12")[0] == {"ICBP"}  # starts over


def test_a_finished_screen_updates_the_watch_list_at_once(world, monkeypatch):
    monkeypatch.setattr(screener, "des_codes", lambda: [])
    monkeypatch.setattr(screener.data, "history_many", lambda *a, **k: {})
    screener.run()  # nothing is liquid, so every model stock fails
    assert set(shariah.targets()) <= set(exits.watched())
    screen(failing=())
    exits.sync()


def test_the_bibit_page_works_with_a_failing_stock_and_no_usable_screen(world, monkeypatch):
    """Right after an update the last screen can be in an old format, while earlier failures are still on record."""
    import pandas as pd
    from datetime import date

    from idx_agent import data
    screen()
    exits.sync()
    assert "UNTR" in exits.watched()
    screener.RESULT.write_text(json.dumps({"ran_at": now_wib().isoformat(), "rows": []}))  # no criteria: old format
    days = pd.date_range("2026-01-01", periods=40)
    prices = pd.DataFrame({"close": 24_000.0}, index=days)
    monkeypatch.setattr(data, "history_many", lambda ts, period: {t: prices for t in ts})
    monkeypatch.setattr(data, "history", lambda t, period: prices)
    monkeypatch.setattr(screener, "des_codes", lambda: ["UNTR"])
    bibit.store([{"date": date(2026, 1, 5), "ticker": "UNTR", "kind": "BUY", "shares": 100, "price": 24_000.0, "value": 2_400_000.0}])
    try:
        assert bibit.summary()["positions"][0]["screen"] == "unknown"
    finally:
        bibit.clear()
