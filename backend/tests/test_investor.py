"""The "About you" form: answers filter the plan, never the scores. No network."""

import json

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from idx_agent import api, broker, data, exits, guards, picker, screener, shariah, valuation
from idx_agent.config import get_settings
from idx_agent.db import Setting, now_wib, session

ANSWERS = {"horizon": "long", "emergency": True, "debt": False, "drop": "hold", "avoid": [], "shariah": "des"}
FORM = {**ANSWERS, "starting_cash": 0, "monthly_contribution": 15_000_000}


def row(t, points, price=1000.0, sector=None, industry="", nd=0.5, bank=False):
    return {"ticker": t, "name": t, "points": dict.fromkeys(picker.SCALES, float(points)), "sector": sector or f"S-{t}", "industry": industry,
            "zone": "buy", "fails": [], "roe_avg": 0.2, "price": price, "nd_ebitda": nd, "debt_mcap": 0.1, "bank": bank}


@pytest.fixture
def client(monkeypatch):
    cfg = get_settings()
    old = cfg.starting_cash, cfg.monthly_contribution
    monkeypatch.setattr(shariah, "add_to_universe", lambda *a: None)
    monkeypatch.setattr(exits, "sync", lambda: [])
    shariah.PLAN_FILE.unlink(missing_ok=True)
    rows = [row(f"S{i:02d}", 90 - i) for i in range(16)]
    rows[0]["price"] = 24_000.0  # one lot = Rp2.4 m
    rows[1]["nd_ebitda"] = 2.5
    for i in (2, 3, 4):
        rows[i].update(sector="Energy" if i < 4 else "Basic Materials", industry="Coal")
    screener.RESULT.write_text(json.dumps({"criteria": list(picker.SCALES), "ran_at": now_wib().isoformat(), "passed": 16, "rows": rows}))
    broker.reset_account()
    screener.rescore()
    yield TestClient(api.app)
    cfg.starting_cash, cfg.monthly_contribution = old
    with session() as s:
        for k in ("starting_cash", "monthly_contribution", picker.INVESTOR):
            if r := s.get(Setting, k):
                s.delete(r)
        s.commit()
    broker.reset_account()


def plan():
    return [s["ticker"] for s in shariah.plan()["stocks"]]


def send(client, **kw):
    return client.put("/api/investor", json={**FORM, **kw})


def test_without_answers_or_with_neutral_ones_nothing_is_left_out(client):
    before = plan()
    assert before == [f"S{i:02d}" for i in range(12)] and client.get("/api/investor").json()["answers"] is None
    r = send(client).json()
    assert r["answers"] == ANSWERS and r["monthly_contribution"] == 15_000_000 and plan() == before


def test_a_small_monthly_amount_leaves_out_expensive_lots_but_keeps_their_score(client):
    send(client, monthly_contribution=2_000_000)
    assert "S00" not in plan() and len(plan()) == 12
    top = client.get("/api/screen").json()["result"]["rows"][0]
    assert (top["ticker"], top["score"], top["skips"]) == ("S00", 90, ["lot"])
    client.put("/api/paper", json={"starting_cash": 0, "monthly_contribution": 15_000_000})  # Settings counts too
    assert client.get("/api/screen").json()["result"]["rows"][0]["skips"] == []


def test_a_cautious_investor_gets_less_debt_and_one_commodity_stock(client):
    send(client, drop="sell")
    assert "S01" not in plan() and [t for t in plan() if t in ("S02", "S03", "S04")] == ["S02"]
    assert client.get("/api/screen").json()["max_commodity"] == 1


def test_avoided_sectors_and_commodities(client):
    send(client, avoid=["commodity", "S-S05"])
    assert not {"S02", "S03", "S04", "S05"} & set(plan()) and len(plan()) == 12


def test_stricter_shariah_leaves_out_high_or_unknown_debt(client):
    saved = json.loads(screener.RESULT.read_text())
    for r in saved["rows"]:
        r["debt_mcap"] = {"S00": 0.31, "S01": None, "S05": 0.30}.get(r["ticker"], 0.1)
        r["bank"] = r["ticker"] == "S01"
        if r["ticker"] == "S06":
            r["debt_mcap"] = None
    screener.RESULT.write_text(json.dumps(saved))
    send(client, shariah="strict")
    assert not {"S00", "S06"} & set(plan()) and {"S01", "S05"} <= set(plan())  # a bank has no such ratio
    send(client)
    assert {"S00", "S06"} <= set(plan())


@pytest.fixture
def outside(monkeypatch, tmp_path):
    """BBCA and BBRI trade, but aren't on the DES."""
    monkeypatch.setattr(shariah, "OTHER_FILE", tmp_path / "other.json")
    des = [f"S{i:02d}" for i in range(16)]
    monkeypatch.setattr(screener, "des_codes", lambda: des)
    monkeypatch.setattr(screener, "MIN_LISTED", 5)
    monkeypatch.setattr(data, "listed", lambda: [*des, "BBCA", "BBRI"])
    prices = pd.DataFrame({"close": [1000.0] * 60, "volume": [1e8] * 60})
    monkeypatch.setattr(data, "history_many", lambda ts, period: {t: prices for t in ts})
    monkeypatch.setattr(data, "fundamentals", lambda t: {"longName": t, "marketCap": 9e12, "returnOnEquity": 0.2, "dividendYield": 8,
        "sector": "Financial Services" if t.startswith("BB") else f"X-{t}", "industry": "Banks - Regional" if t.startswith("BB") else "Other"})
    monkeypatch.setattr(data, "financials", lambda t: {"total_debt": {2025: 1e12}, "fcf": {y: 1.0 for y in range(2022, 2026)}})
    seen = {}
    monkeypatch.setattr(valuation, "value", lambda t: seen.setdefault(t, shariah.sector_of(t)) and {
        "price": 1000.0, "fair": 2000.0, "zone": "buy", "discount_pct": -50 if t.startswith("BB") else -45, "nd_ebitda": 1.0})
    monkeypatch.setattr(screener, "run_background", lambda fresh=False: bool(screener.run(fresh)))
    return seen


def test_non_shariah_stocks_need_the_explicit_answer(client, outside):
    assert not shariah.is_eligible("BBCA")[0]
    send(client)
    assert "BBCA" not in plan()
    send(client, shariah="any")
    assert {"BBCA", "BBRI"} <= set(plan()) and outside["BBCA"] == "Financials"  # valued as a bank
    assert shariah.is_eligible("BBCA")[0] and not shariah.is_eligible("GGRM")[0]  # only stocks the screen looked at
    s = client.get("/api/screen").json()
    assert s["result"]["pool"] == "any" and not s["missing_pool"]
    assert {r["ticker"] for r in s["result"]["rows"] if not r["des"]} == {"BBCA", "BBRI"}


def test_choosing_shariah_again_takes_them_out_at_once(client, outside):
    send(client, shariah="any")
    send(client, shariah="des")
    assert not {"BBCA", "BBRI"} & set(plan()) and not shariah.is_eligible("BBCA")[0]
    s = client.get("/api/screen").json()["result"]
    assert s["pool"] == "des" and s["passed"] == 16 and all(r["des"] for r in s["rows"])


def test_changing_the_answer_needs_no_new_download(client, outside, monkeypatch):
    screener.run()
    assert "BBCA" not in plan() and client.get("/api/screen").json()["result"]["passed"] == 16
    monkeypatch.setattr(data, "history_many", None)  # any download would crash now
    for _ in range(2):
        send(client, shariah="any")
        assert {"BBCA", "BBRI"} <= set(plan())
        send(client, shariah="des")
        assert not {"BBCA", "BBRI"} & set(plan())


def test_rows_stay_ranked_after_changing_the_answer(client, outside):
    screener.run()
    for answer in ("any", "des"):
        send(client, shariah=answer)
        finals = [r["final"] for r in client.get("/api/screen").json()["result"]["rows"]]
        assert finals == sorted(finals, reverse=True) and len(finals) == (18 if answer == "any" else 16)


def test_shariah_and_all_stocks_have_their_own_weights(client, outside):
    screener.run()
    mine = {**picker.config("any"), "own_bonus": 3}
    before = plan()
    s = client.put("/api/scoring?pool=any", json=mine).json()  # not in use: saved, the plan stays
    assert s["scoring_pool"] == "des" and s["scoring"]["own_bonus"] == 10 and s["scorings"]["any"]["own_bonus"] == 3 and plan() == before
    send(client, shariah="any")
    s = client.get("/api/screen").json()
    assert s["scoring_pool"] == "any" and s["scoring"]["own_bonus"] == 3
    s = client.delete("/api/scoring?pool=any").json()
    assert s["scoring"] == picker.DEFAULTS["any"] and s["scorings"]["des"] == picker.DEFAULTS["des"]


def test_an_order_for_a_bank_is_blocked_unless_allowed(client, outside):
    ctx = guards.GuardContext(guards.OrderIntent("BUY", "BBCA", 1, 1000.0, "core"), broker.portfolio())
    assert "excluded" in guards.shariah_whitelist(ctx)
    send(client, shariah="any")
    assert guards.shariah_whitelist(ctx) is None


def test_without_yahoos_list_only_shariah_stocks_are_screened(client, outside, monkeypatch):
    monkeypatch.setattr(data, "listed", lambda: [])
    send(client, shariah="any")
    s = client.get("/api/screen").json()
    assert s["result"]["pool"] == "des" and s["missing_pool"] and "BBCA" not in plan()


def test_the_same_form_again_does_not_reshuffle_the_plan(client):
    send(client, avoid=["S-S05"])
    saved = json.loads(screener.RESULT.read_text())
    next(r for r in saved["rows"] if r["ticker"] == "S15")["points"] = dict.fromkeys(picker.SCALES, 80.0)  # better, but within the gap
    screener.RESULT.write_text(json.dumps(saved))
    before = set(plan())
    send(client, avoid=["S-S05"], horizon="mid")
    assert set(plan()) == before


def test_answers_that_leave_nothing_are_refused_and_undone(client):
    before = plan()
    r = send(client, avoid=[f"S-S{i:02d}" for i in range(16)] + ["commodity"], monthly_contribution=9_000_000)
    assert r.status_code == 400 and "No stock" in r.json()["detail"]
    assert plan() == before and client.get("/api/investor").json()["answers"] is None
    assert get_settings().monthly_contribution == 15_000_000


@pytest.mark.parametrize("bad", [{"horizon": "x"}, {"shariah": "none"}, {"drop": None}, {"monthly_contribution": -1}, {"monthly_contribution": 0}])
def test_bad_input(client, bad):
    assert send(client, **bad).status_code in (400, 422)


def test_banks_skip_the_debt_answer_and_missing_prices_do_not_crash():
    cautious = {**ANSWERS, "drop": "sell"}
    assert picker.skips(row("B", 50, bank=True, nd=9), cautious, 1e6) == []
    assert picker.skips(row("N", 50, price=None, nd=None), cautious, 1e6) == []
