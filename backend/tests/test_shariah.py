"""Shariah DCA profile: allocator, reserve ladder, guards, proposals, DCA and DES exit."""

from datetime import timedelta

import pytest
from sqlmodel import select

from idx_agent import broker, data, dca, plan, proposals, reserve, shariah
from idx_agent.config import get_settings
from idx_agent.db import Account, JournalEntry, Order, Position, WatchItem, now_wib, session

BOOK = {"TLKM": 3000.0, "ICBP": 10000.0, "KLBF": 1500.0, "MIKA": 2500.0, "SIDO": 600.0, "UNVR": 2000.0,
        "INDF": 7000.0, "SMGR": 4000.0, "BSDE": 1000.0, "PGAS": 1600.0, "UNTR": 25000.0, "INCO": 4000.0,
        "ANTM": 1500.0, "PTBA": 2700.0, "MDKA": 2000.0, "ASII": 5000.0, "AKRA": 1200.0, "BBCA": 9000.0, "TOWR": 700.0}


@pytest.fixture
def market(monkeypatch):
    book = dict(BOOK)

    def fake_quote(t):
        p = book[t.upper()]
        return data.Quote(t.upper(), p, p, 0, 0, "2026-12-30")

    monkeypatch.setattr(data, "quote", fake_quote)
    monkeypatch.setattr(data, "history", lambda *a, **k: None)
    monkeypatch.setattr(data, "history_many", lambda *a, **k: {})
    monkeypatch.setattr(data, "financials", lambda t: {})  # no network in tests
    monkeypatch.setattr(dca, "prices_for", lambda ts: {t: book[t] for t in ts if t in book})
    cfg = get_settings()
    monkeypatch.setattr(cfg, "strategy_profile", "shariah_dca")
    monkeypatch.setattr(cfg, "autopilot", False)
    broker.reset_account()
    with session() as s:
        for row in s.exec(__import__("sqlmodel").select(JournalEntry)).all():
            s.delete(row)
        for row in s.exec(__import__("sqlmodel").select(WatchItem)).all():
            s.delete(row)
        s.commit()
    return book


# ---------------------------------------------------------------- pure functions

def test_allocate_underweight_first_whole_lots():
    out = dca.allocate(2_000_000, {"A": 10, "B": 10}, {"A": 900_000}, {"A": 1000, "B": 1000}, 10_000_000, 0)
    # B is far more underweight, so it gets the money first.
    assert out["B"] > out.get("A", 0)
    spent = sum(n * 1000 * 100 for n in out.values())
    assert spent <= 2_000_000


def test_allocate_expensive_lot_waits_for_gap():
    # 1 lot = Rp3,000,000; target 5% of Rp20M = Rp1M -> gap below half a lot, not bought yet (cadence).
    assert dca.allocate(10_000_000, {"X": 5}, {}, {"X": 30000}, 20_000_000, 0) == {}
    # Once the portfolio is bigger the gap covers a lot.
    assert dca.allocate(10_000_000, {"X": 5}, {}, {"X": 30000}, 60_000_000, 0) == {"X": 1}


def test_split_by_weight():
    out = dca.split_by_weight(10_000_000, {"A": 3, "B": 1}, {"A": 1000, "B": 1000}, 0)
    assert out == {"A": 75, "B": 25}


def test_reserve_levels():
    assert reserve.target_level(close=8000, sma200=7500, ath=8200) == 0
    assert reserve.target_level(close=6300, sma200=7500, ath=7600) == 1  # 16% below 200-DMA
    assert reserve.target_level(close=6000, sma200=6500, ath=8000) == 2  # 25% below ATH
    assert reserve.target_level(close=5000, sma200=6500, ath=8000) == 3
    assert reserve.target_level(close=4300, sma200=6500, ath=8000) == 4
    assert reserve.target_level(close=9500, sma200=7500, ath=9600) == 0  # >20% above 200-DMA: suspended


def test_reserve_weekly_cap():
    # L2 allows 50% of 10M, but the weekly cap is 25%.
    assert reserve.deployable(2, 10_000_000, 0, 0, 10_000_000) == 2_500_000
    assert reserve.deployable(2, 10_000_000, 2_500_000, 2_500_000, 7_500_000) == 0
    assert reserve.deployable(2, 10_000_000, 2_500_000, 0, 7_500_000) == 2_500_000
    assert reserve.deployable(2, 10_000_000, 5_000_000, 0, 5_000_000) == 0  # level fraction used up


# ---------------------------------------------------------------- guards

def test_blocklist_and_universe(market):
    with pytest.raises(broker.OrderError, match="conventional bank"):
        broker.buy("BBCA", 1)
    assert shariah.is_eligible("TLKM")[0]
    f = broker.buy("TLKM", 10)
    assert f.lots == 10
    assert broker.portfolio()["positions"][0]["bucket"] == "core"


def test_quarantine_for_names_outside_model(market):
    with pytest.raises(broker.OrderError, match="quarantine|watchlist"):
        broker.buy("AKRA", 1)
    with session() as s:
        s.add(WatchItem(ticker="AKRA", added_at=now_wib() - timedelta(days=91)))
        s.commit()
    assert broker.buy("AKRA", 1).lots == 1


def test_cost_cap_12pct(market):
    # 13M of TLKM on 100M equity = 13% > 12% at cost (below the 15% market-value cap)
    with pytest.raises(broker.OrderError, match="stock_cost_cap"):
        broker.buy("TLKM", 43)


def test_sell_cooldown(market):
    broker.buy("TLKM", 10)
    with pytest.raises(broker.OrderError, match="cooling-off"):
        broker.sell("TLKM", trigger="THESIS_BROKEN")
    with session() as s:
        s.add(JournalEntry(ticker="TLKM", kind="sell_intent", text="thesis broken?",
                           created_at=now_wib() - timedelta(days=2)))
        s.commit()
    with pytest.raises(broker.OrderError, match="wait"):
        broker.sell("TLKM", trigger="THESIS_BROKEN")
    with session() as s:
        for e in s.exec(__import__("sqlmodel").select(JournalEntry).where(JournalEntry.kind == "sell_intent")).all():
            s.delete(e)
        s.add(JournalEntry(ticker="TLKM", kind="sell_intent", text="still convinced after a week",
                           created_at=now_wib() - timedelta(days=8)))
        s.commit()
    assert broker.sell("TLKM", trigger="THESIS_BROKEN").side == "SELL"


def test_mechanical_trigger_skips_cooldown(market):
    broker.buy("TLKM", 10)
    f = broker.sell("TLKM", trigger="DES_EXIT", reason="left DES")
    assert f.side == "SELL"


# ---------------------------------------------------------------- proposals / DCA / DES

def test_proposal_lifecycle(market):
    p = proposals.create(kind="MANUAL", side="BUY", ticker="KLBF", lots=5, est_price=1500, bucket="core")
    assert p.status == "PENDING"
    done = proposals.approve(p.id)
    assert done.status == "EXECUTED"
    bad = proposals.create(kind="MANUAL", side="BUY", ticker="BBCA", lots=1, est_price=9000)
    assert proposals.approve(bad.id).status == "FAILED"
    r = proposals.create(kind="MANUAL", side="BUY", ticker="SIDO", lots=1, est_price=600)
    assert proposals.reject(r.id).status == "REJECTED"


def test_dca_skips_failing_and_above_fair_stocks(market, monkeypatch):
    import json

    from idx_agent import picker, screener, valuation
    from idx_agent.db import DcaPause, ExitWatch
    screener.RESULT.write_text(json.dumps({"criteria": list(picker.SCALES), "ran_at": now_wib().isoformat(), "rows": [
        {"ticker": t, "fails": ["ROE 1% < 10%"] if t == "SMGR" else []} for t in shariah.targets()]}))
    monkeypatch.setattr(valuation, "value", lambda t: {"zone": "above fair" if t == "PGAS" else "buy"})
    report = dca.run_monthly(force=True)
    bought = {p.ticker for p in proposals.pending(kind="DCA")}
    assert bought and not bought & {"SMGR", "PGAS"}
    assert "fails the screener (no new buys): SMGR" in report and "above fair value (skipped this month): PGAS" in report
    why = {h["ticker"]: h["buy_pause"] for h in plan.summary()["holdings"]}
    assert "ROE" in why["SMGR"] and "above fair" in why["PGAS"] and why["TLKM"] == ""
    with session() as s:
        for m in (DcaPause, ExitWatch):
            for r in s.exec(select(m)).all():
                s.delete(r)
        s.commit()


def test_dca_month(market):
    report = dca.run_monthly(force=True)
    pf = broker.portfolio()
    assert pf["contributed"] == 15_000_000
    # reserve was below the 4% floor, so it is topped up to 10% of NAV
    assert pf["reserve"] == pytest.approx(0.10 * 115_000_000)
    pend = proposals.pending(kind="DCA")
    assert pend and all(p.batch.startswith("DCA-") for p in pend)
    assert sum(p.lots * p.est_price * 100 for p in pend) <= pf["cash"]
    assert "already ran" in dca.run_monthly(force=True)
    done = proposals.approve_batch(pend[0].batch)
    assert all(p.status == "EXECUTED" for p in done), [(p.ticker, p.result) for p in done]
    s = plan.summary()
    assert s["counts"]["holdings"] == len(done)
    assert "DCA" in report


def test_des_exit_check(market, monkeypatch):
    broker.buy("PGAS", 10)
    real = shariah.is_eligible
    monkeypatch.setattr(shariah, "is_eligible",
                        lambda t: (False, "PGAS is not on the Daftar Efek Syariah (des=0)") if t == "PGAS" else real(t))
    out = plan.run_checks()
    assert "DES_EXIT" in out or "PGAS" in out
    p = proposals.pending("PGAS", "SELL", "DES_EXIT")[0]
    assert proposals.approve(p.id).status == "EXECUTED"  # no cooling-off for a DES exit
    # and no re-entry for 12 months
    monkeypatch.setattr(shariah, "is_eligible", real)
    with pytest.raises(broker.OrderError, match="re-entry"):
        broker.buy("PGAS", 1)


def test_cooldown_uses_real_elapsed_time(market):
    """Stored datetimes come back naive UTC; 6d20h must still be inside the 7-day cooling-off."""
    broker.buy("TLKM", 5)
    with session() as s:
        s.add(JournalEntry(ticker="TLKM", kind="sell_intent", text="x",
                           created_at=now_wib() - timedelta(days=6, hours=20)))
        s.commit()
    with pytest.raises(broker.OrderError, match="cooling-off"):
        broker.sell("TLKM", trigger="THESIS_BROKEN")


def test_universe_and_market_lists(market, monkeypatch):
    from idx_agent import universe
    with session() as s:
        s.add(WatchItem(ticker="BBCA"))
        s.commit()
    assert "BBCA" not in universe.get_universe()  # never traded/scanned in Shariah mode
    assert "BBCA" in universe.market_tickers()  # but visible (view-only) in the Market tab
    monkeypatch.setattr(get_settings(), "strategy_profile", "legacy")
    assert "BBCA" in universe.get_universe()  # legacy: LQ45 even though UNIVERSE=SHARIAH


def test_profile_switch_persists(market, monkeypatch):
    from idx_agent import db
    cfg = get_settings()
    db.set_setting("strategy_profile", "legacy")
    assert not cfg.shariah
    broker.buy("BBCA", 1)  # allowed in legacy
    monkeypatch.setattr(cfg, "strategy_profile", "shariah_dca")  # simulate a fresh process reading .env
    db._apply_overrides(db.engine())
    assert cfg.strategy_profile == "legacy"
    db.set_setting("strategy_profile", "shariah_dca")
    with pytest.raises(broker.OrderError, match="conventional bank"):
        broker.buy("BBCA", 1)


def test_neutral_research_has_no_trade_tools(monkeypatch):
    from idx_agent import agent
    seen = {}

    class FakeRunner:
        def until_done(self):
            raise agent.anthropic.APIConnectionError(request=__import__("httpx").Request("POST", "http://x"))

    class FakeClient:
        class beta:
            class messages:
                @staticmethod
                def tool_runner(**kw):
                    seen.update(kw)
                    return FakeRunner()

    monkeypatch.setattr(agent, "_llm", lambda: agent.LLM("anthropic", FakeClient(), "claude-opus-5-5", True))
    with pytest.raises(agent.AgentUnavailable):
        agent.research("BBCA", mode="neutral")
    assert seen["system"] is agent.SYSTEM_NEUTRAL
    assert not any(t in agent.TRADE_TOOLS for t in seen["tools"])


def test_universe_file_matches_official_lists():
    """plan/shariah_universe.csv was checked against OJK DES KEP-31/PM.01/2026 and IDX JII70 (Dec 2026)."""
    u = shariah.universe()
    assert all(r.verified for r in u.values())
    for t in ("ASII", "TOWR", "MEDC", "BRPT", "PWON"):  # not on DES Periode II 2026
        assert not shariah.is_eligible(t)[0]
    for t in shariah.targets():  # every model-portfolio stock is on DES
        assert shariah.is_eligible(t)[0], t
    assert sum(r.jii70 for r in u.values()) == 70


def _intent_aged(ticker, days=8):
    with session() as s:
        s.add(JournalEntry(ticker=ticker, kind="sell_intent", text="urge", created_at=now_wib() - timedelta(days=days)))
        s.commit()


def test_urge_sell_capped_at_5pct_never_full(market):
    """Deck: after the cooling-off, an urge sell may be at most 5% of the position, never all of it."""
    broker.buy("TLKM", 40)
    _intent_aged("TLKM")
    with pytest.raises(broker.OrderError, match="at most 2 of 40 lots"):
        broker.sell("TLKM")  # full position, no trigger
    with pytest.raises(broker.OrderError, match="urge_sell_cap"):
        broker.sell("TLKM", 3)
    assert broker.sell("TLKM", 2).lots == 2  # 5% of 40
    with pytest.raises(broker.OrderError, match="unknown exit trigger"):
        broker.sell("TLKM", 1, trigger="PANIC")


def test_rotation_max_one_holding_per_quarter(market):
    broker.buy("TLKM", 5)
    broker.buy("ICBP", 5)
    _intent_aged("TLKM")
    _intent_aged("ICBP")
    assert broker.sell("TLKM", 2, trigger="ROTATION").lots == 2
    assert broker.sell("TLKM", 3, trigger="ROTATION").lots == 3  # same holding: still one rotation
    with pytest.raises(broker.OrderError, match="rotation limit: already rotated out of TLKM"):
        broker.sell("ICBP", trigger="ROTATION")
    assert broker.sell("ICBP", trigger="THESIS_BROKEN").side == "SELL"  # other triggers unaffected


def test_rejected_reserve_buy_returns_money_to_reserve(market):
    from idx_agent import proposals
    from idx_agent.db import Account
    with session() as s:
        a = s.get(Account, 1)
        cash0, res0 = a.cash, a.reserve
        a.cash -= 1_000_000  # simulate the reserve -> cash move done when the tranche fired
        a.reserve += 0
        s.add(a)
        s.commit()
    p = proposals.create(kind="RESERVE", side="BUY", ticker="TLKM", lots=2, est_price=2_500.0, bucket="core",
                         batch="RESERVE-L1-test", reason="test")
    proposals.reject(p.id)
    with session() as s:
        a = s.get(Account, 1)
        expected = 2 * 100 * 2_500.0 * (1 + get_settings().buy_fee_pct / 100)
        assert a.reserve == pytest.approx(res0 + expected) and a.cash == pytest.approx(cash0 - 1_000_000 - expected)
    p2 = proposals.create(kind="DCA", side="BUY", ticker="TLKM", lots=1, est_price=2_500.0, bucket="core", batch="x")
    proposals.reject(p2.id)  # non-reserve proposals don't touch the reserve
    with session() as s:
        assert s.get(Account, 1).reserve == pytest.approx(res0 + expected)


def test_buy_zone_alert_once_and_only_for_eligible(market, monkeypatch):
    zone = {"TLKM": "buy", "UNVR": "fair", "PGAS": "buy"}

    def fake_value(t):
        return {"ticker": t, "price": 2000.0, "fair": 3000.0, "buy_below": 2550.0, "discount_pct": -33.3,
                "zone": zone.get(t), "bucket": "core", "triggers": [], "notes": []}

    monkeypatch.setattr(plan.valuation, "value", fake_value)
    monkeypatch.setattr(plan, "_buy_zone_tickers", lambda: ["TLKM", "UNVR", "PGAS"])
    real = shariah.is_eligible
    monkeypatch.setattr(shariah, "is_eligible", lambda t: (False, "not on DES") if t == "PGAS" else real(t))
    out = "\n".join(plan.buy_zone_check())
    assert "TLKM" in out and "UNVR" not in out and "PGAS" not in out
    assert "Rp2,550" in out
    assert plan.buy_zone_check() == []  # not again within 30 days


def test_buy_zone_breaks_near_ties_only():
    t, p = {"A": 10, "B": 10}, {"A": 1000, "B": 1000}
    one_lot = 100_000
    assert dca.allocate(one_lot, t, {}, p, 10_000_000, 0) == {"A": 1}  # plain tie: first listed
    assert dca.allocate(one_lot, t, {}, p, 10_000_000, 0, in_zone={"B"}) == {"B": 1}  # tie → buy-zone stock
    # B is 3% of target less underweight than A → still within the band, B wins
    assert dca.allocate(one_lot, t, {"B": 30_000}, p, 10_000_000, 0, in_zone={"B"}) == {"B": 1}
    # B is 20% of target less underweight → A is clearly more underweight and wins
    assert dca.allocate(one_lot, t, {"B": 200_000}, p, 10_000_000, 0, in_zone={"B"}) == {"A": 1}
    # being in the zone never buys a stock that is at target
    assert dca.allocate(one_lot, {"B": 10}, {"B": 1_000_000}, {"B": 1000}, 10_000_000, 0, in_zone={"B"}) == {}


def test_small_position_may_urge_sell_one_lot_but_never_all(market):
    broker.buy("TLKM", 8)
    _intent_aged("TLKM")
    with pytest.raises(broker.OrderError, match="at most 1 of 8 lots"):
        broker.sell("TLKM", 2)
    assert broker.sell("TLKM", 1).lots == 1  # under 20 lots: 1 lot allowed (5% would be 0)
    broker.buy("ICBP", 1)
    _intent_aged("ICBP")
    with pytest.raises(broker.OrderError, match="only lot"):
        broker.sell("ICBP", 1)  # 1 lot = the full position


def test_rights_issue_creates_exercise_proposal_at_the_exercise_price(market):
    broker.buy("TLKM", 8)  # 800 shares
    with session() as s:
        cash0 = s.get(Account, 1).cash
    p = proposals.rights_issue("TLKM", old=4, new=1, price=1500)  # 800 × 1/4 = 200 new shares = 2 lots
    assert (p.kind, p.side, p.lots, p.est_price) == ("RIGHTS", "BUY", 2, 1500)
    done = proposals.approve(p.id)
    assert done.status == "EXECUTED"
    with session() as s:
        pos = s.exec(select(Position).where(Position.ticker == "TLKM")).first()
        assert pos.shares == 1000 and s.get(Account, 1).cash == pytest.approx(cash0 - 200 * 1500)
    with session() as s:
        o = s.exec(select(Order).order_by(Order.id.desc())).first()
    assert (o.side, o.price, o.lots, o.fee) == ("BUY", 1500, 2, 0)


def test_rights_issue_needs_a_holding_and_passes_the_guards(market, monkeypatch):
    with pytest.raises(ValueError, match="no position"):
        proposals.rights_issue("ICBP", old=4, new=1, price=1500)
    broker.buy("UNVR", 1)  # 100 shares × 1/4 = 25 new shares → under one lot
    with pytest.raises(ValueError, match="less than one lot"):
        proposals.rights_issue("UNVR", old=4, new=1, price=1000)
    broker.buy("ICBP", 4)
    p = proposals.rights_issue("ICBP", old=1, new=1, price=5000)
    real = shariah.is_eligible
    monkeypatch.setattr(shariah, "is_eligible", lambda t: (False, "not on DES") if t == "ICBP" else real(t))
    assert proposals.approve(p.id).status == "FAILED"  # guards still apply to an exercise


def test_swing_budget_scales_the_long_term_plan(market, monkeypatch):
    cfg = get_settings()
    base = {t: x.target_pct for t, x in shariah.targets().items()}
    monkeypatch.setattr(cfg, "swing_allocation_pct", 10.0)
    assert shariah.targets()["TLKM"].target_pct == pytest.approx(base["TLKM"] * 0.9)
    bt = shariah.bucket_targets()
    assert bt["reserve"] == pytest.approx(cfg.reserve_target_pct * 0.9) and bt["swing"] == 10.0
    assert sum(bt.values()) == pytest.approx(100.0)
    monkeypatch.setattr(cfg, "swing_allocation_pct", 0.0)
    assert shariah.targets()["TLKM"].target_pct == pytest.approx(base["TLKM"])
    assert "swing" not in shariah.bucket_targets()
