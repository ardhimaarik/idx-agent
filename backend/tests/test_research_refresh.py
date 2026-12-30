"""Which holdings need their research refreshed, and the weekly refresh job (no network, no LLM)."""

from datetime import date, timedelta
from types import SimpleNamespace as NS

from idx_agent import research_refresh as rr

TODAY = date(2027, 3, 31)


def test_reasons():
    assert rr.reasons(None, None, 1000, None, TODAY) == ["no report yet"]
    d = date(2026, 12, 31)  # report saw Q3 (Sep 30); Q4 (Dec 31) appears in March
    assert any("new results" in x for x in rr.reasons(d, 1000, 1000, date(2026, 12, 31), TODAY))
    assert rr.reasons(d, 1000, 1000, date(2026, 9, 30), TODAY) == []  # Q3 was known when the report was written
    assert any("price" in x for x in rr.reasons(d, 1000, 1200, date(2026, 9, 30), TODAY))
    assert any("old" in x for x in rr.reasons(date(2026, 9, 1), 1000, 1000, None, TODAY))


def test_pick_orders_by_urgency_and_caps():
    stale = {"A": ["report 200 days old"], "B": ["no report yet"], "C": ["new results (period 2026-12-31)"],
             "D": ["price +20% since the report"], "E": []}
    assert rr.pick(stale, 3) == ["B", "C", "D"]


def test_run_refreshes_up_to_the_cap(monkeypatch):
    monkeypatch.setattr(rr, "stale", lambda: {"A": ["no report yet"], "B": ["no report yet"], "C": [], "D": ["no report yet"],
                                             "E": ["no report yet"]})
    calls = []
    monkeypatch.setattr(rr.agent, "enabled", lambda: True)
    monkeypatch.setattr(rr.agent, "research", lambda t, mode="plan": calls.append(t) or NS(
        verdict="HOLD", fair_low=100.0, fair_high=120.0, ticker=t))
    out = rr.run()
    assert calls == ["A", "B", "D"] and "E" in out and "next week" in out
    monkeypatch.setattr(rr.agent, "enabled", lambda: False)
    calls.clear()
    assert calls == [] and "no AI key" in rr.run()
