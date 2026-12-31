"""The plan is chosen by weighted score, with limits, and only changes when the gap is large."""

import json

import pytest

from idx_agent import exits, guards, picker, screener, shariah
from idx_agent.db import ExitWatch, now_wib, session
from sqlmodel import select


def row(t, score, sector=None, zone="buy", fails=(), industry=""):
    return {"ticker": t, "score": score, "final": score, "points": {}, "sector": sector or f"S-{t}", "industry": industry, "zone": zone,
            "fails": list(fails), "roe_avg": 0.2, "name": t}


def many(n=12, top=80):
    return [row(f"S{i:02d}", top - i) for i in range(n)]


def names(plan):
    return [p["ticker"] for p in plan]


CFG = picker.DEFAULTS["des"]
FIN = {"revenue": {2024: 100.0, 2025: 100.0}, "ebit": {2024: 25.0, 2025: 25.0}, "net_income": {2024: 10.0, 2025: 10.0},
       "op_cash": {2024: 11.0, 2025: 11.0}, "interest": {2025: -1.0}, "cur_assets": {2025: 20.0}, "cur_debts": {2025: 10.0}}


def pts(bank=False, fin=FIN, **val):
    return picker.points({"returnOnEquity": 1.02, "dividendYield": 9.0}, fin, {"discount_pct": -60, "nd_ebitda": -1} | val, bank, 0.3, 0.2)


def test_default_weights_match_the_documented_pillars():
    w = CFG["weights"]
    assert {p: sum(w[k] for k in keys) for p, keys in picker.PILLARS.items()} == {"moat": 25, "health": 25, "value": 50}


def test_best_stock_scores_100_and_a_stock_without_data_0():
    assert set(pts().values()) == {100.0} and set(pts()) == set(picker.SCALES)
    empty = picker.points({}, {}, {}, False, None, None)
    assert set(empty.values()) == {0.0} and set(empty) == set(picker.SCALES)


def test_criteria_read_the_statements():
    fin = FIN | {"op_cash": {2024: 8.0, 2025: 8.0}, "interest": {2025: -5.0}, "cur_assets": {2025: 14.0}, "ebit": {2024: 5.0, 2025: 15.0}}
    p = pts(fin=fin, nd_ebitda=1.5, discount_pct=-25)
    assert (p["cash"], p["cover"], p["liquid"], p["debt"], p["fair"]) == (50.0, 12.5, 50.0, 50.0, 50.0)
    assert p["margin"] == 40.0 and p["stable"] == 0.0  # margin 5% then 15%: average 10%, spread half of it


def test_a_bank_has_no_health_pillar_and_its_other_weights_count_for_more():
    r = [{"ticker": "BANK", "points": pts(bank=True, fin={})}]
    picker.score_rows(r, set(), CFG)
    assert r[0]["pillars"]["health"] is None and r[0]["score"] == 100 and "margin" not in r[0]["points"]


def test_ranking_two_adds_points_for_owned_stocks_only_with_a_portfolio():
    rows = [{"ticker": t, "points": dict.fromkeys(picker.SCALES, 70.0)} for t in ("MINE", "ELSE")]
    picker.score_rows(rows, set(), CFG)
    assert [r["final"] for r in rows] == [70, 70]
    picker.score_rows(rows, {"MINE"}, CFG)
    assert [(r["score"], r["final"]) for r in rows] == [(70, 73), (70, 63)]


def test_settings_are_checked_saved_and_reset():
    new = {**CFG, "weights": {**CFG["weights"], "yield": 0}, "own_bonus": 5}
    assert picker.save_config(new)["own_bonus"] == 5 and picker.config()["weights"]["yield"] == 0
    for bad in ({"weights": {"fair": 1}}, {"weights": dict.fromkeys(picker.SCALES, 0)}, {"own_bonus": 80}, {"weak": 70}, {"gap": 0}):
        with pytest.raises(ValueError):
            picker.save_config({**CFG, **bad})
    assert picker.save_config(None) == CFG


def test_takes_the_best_within_the_limits():
    coal = [row(f"C{i}", 99 - i, sector=s) for i, s in enumerate(["Energy", "Energy", "Basic Materials", "Basic Materials"])]
    food = [row(f"F{i}", 90 - i, sector="Food") for i in range(3)]
    plan, _ = picker.choose(coal + food + many() + [row("FAIL", 100, fails=["ROE"]), row("DEAR", 100, zone="above fair")], [], CFG)
    got = names(plan)
    assert len(got) == picker.PLAN_SIZE and got[:5] == ["C0", "C1", "C2", "F0", "F1"]  # 3 commodities, 2 per sector
    assert not {"C3", "F2", "FAIL", "DEAR"} & set(got)


def test_plantations_count_as_commodity_but_paint_and_cement_do_not():
    assert picker.is_commodity(row("TAPG", 1, "Consumer Defensive", industry="Farm Products"))
    assert not picker.is_commodity(row("AVIA", 1, "Basic Materials", industry="Specialty Chemicals"))


def test_a_plan_stock_stays_until_the_gap_is_large():
    plan = many()
    current = names(plan)
    weakest = plan[-1]  # score 69
    assert names(picker.choose(plan + [row("NEW", 69 + CFG["gap"] - 1)], current, CFG)[0]) == current
    got, replaced = picker.choose(plan + [row("NEW", 69 + CFG["gap"])], current, CFG)
    assert replaced == {weakest["ticker"]: "NEW"} and weakest["ticker"] not in names(got) and len(got) == 12


def test_a_plan_stock_above_fair_value_stays_and_a_failing_one_leaves():
    rows = many() + [row("NEXT", 50), row("LOW", 44)]
    rows[0]["zone"], rows[1]["fails"] = "above fair", ["ROE"]
    got = names(picker.choose(rows, names(many()), CFG)[0])
    assert "S00" in got and "S01" not in got and "NEXT" in got
    rows[2]["score"] = 44  # now weak
    got = names(picker.choose(rows, names(many()), CFG)[0])
    assert "S02" not in got and "LOW" not in got


def test_first_plan_comes_from_the_screen_and_survives_a_data_outage():
    shariah.PLAN_FILE.unlink()
    assert shariah.targets() == {}  # no screen yet: no plan, nothing to buy
    screen = {"ran_at": now_wib().isoformat(), "rows": many()}
    out = picker.rebuild(screen, set())
    assert set(shariah.targets()) == set(names(many())) and out["added"] == out["removed"] == []
    assert sum(t.target_pct for t in shariah.model_portfolio()) == pytest.approx(90)  # 10% is the reserve
    assert picker.rebuild({**screen, "rows": many(5)}, set()) is None  # too few pass: keep the plan
    assert len(shariah.targets()) == 12


def test_a_replaced_holding_is_watched_until_the_gap_closes():
    with session() as s:
        for w in s.exec(select(ExitWatch)).all():
            s.delete(w)
        s.commit()
    shariah.PLAN_FILE.unlink()
    old, new = many(), row("NEW", 90)

    def run(rows):
        screener.RESULT.write_text(json.dumps({"criteria": list(picker.SCALES), "ran_at": now_wib().isoformat(), "rows": rows}))
        out = picker.rebuild({"ran_at": now_wib().isoformat(), "rows": rows}, set())
        with session() as s:  # exits.sync() only looks at plan stocks, holdings and stocks already watched
            if out["replaced"] and not s.get(ExitWatch, "S11"):
                s.add(ExitWatch(ticker="S11", since=now_wib()))
                s.commit()
        exits.sync()
        return out

    run(old)
    assert run(old + [new])["replaced"] == {"S11": "NEW"}
    assert "replaced by NEW: score 69 vs 90" in exits.watched()["S11"].reasons
    assert run(old + [new])["replaced"] == {"S11": "NEW"}  # the next screen still agrees
    old[-1]["final"] = 80
    assert run(old + [new])["replaced"] == {} and "S11" not in exits.watched()


def test_leftover_holdings_do_not_block_the_plans_buys():
    pf = {"positions": [{"ticker": f"OLD{i}"} for i in range(18)], "equity": 1e9}
    def check(t):
        return guards.holdings_count(guards.GuardContext(guards.OrderIntent("BUY", t, 1, 1000, "core"), pf))
    assert check("TLKM") is None and "already 18 holdings" in check("ZZZZ")


def test_the_first_bibit_import_reorders_the_plan_but_later_ones_do_not():
    shariah.PLAN_FILE.unlink()
    rows = many() + [row("MINE", 68)]
    screen = {"ran_at": now_wib().isoformat(), "rows": rows}
    picker.rebuild(screen, set())
    assert "MINE" not in shariah.targets()
    rows[-1]["final"] = 75
    out = picker.rebuild(screen, {"MINE"})
    assert out["added"] == ["MINE"] and out["removed"] == ["S11"] and out["replaced"] == {}
    rows[-1]["final"] = 60
    assert picker.rebuild(screen, {"MINE"})["added"] == []  # small changes don't reshuffle it


@pytest.mark.parametrize("kw,want", [
    (dict(status="des_exit"), "sell"), (dict(status="exit_tranche"), "sell"), (dict(status="exit_wait"), "stop"),
    (dict(status="overweight"), "enough"), (dict(status="not_in_plan"), "hold"), (dict(zone="above fair"), "wait"),
    (dict(gap_pp=-1.0), "enough"), (dict(score=65), "strong_buy"), (dict(score=64), "buy"), (dict(status="keep"), "strong_buy"),
])
def test_signal(kw, want):
    from idx_agent import actions
    assert actions.signal(**(dict(status=None, zone="buy", gap_pp=5.0, score=80, strong=65) | kw)) == want
