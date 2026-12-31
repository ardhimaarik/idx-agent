"""Long-term Shariah screener: filters and ranking (no network)."""

from idx_agent import screener as sc

GOOD_INFO = {"longName": "Good Co", "sector": "Consumer Defensive", "marketCap": 20e12, "returnOnEquity": 0.18}
GOOD_FIN = {"fcf": {2025: 1.0, 2024: 2.0, 2023: -1.0, 2022: 3.0}}
GOOD_VAL = {"fair": 1500.0, "discount_pct": -30.0, "zone": "buy", "nd_ebitda": 1.0, "pe_now": 12.0}


def test_quality_company_passes():
    assert sc.evaluate(GOOD_INFO, GOOD_FIN, GOOD_VAL, value60=8e9, bank=False) == []


def test_each_filter_reports_why():
    fails = sc.evaluate({**GOOD_INFO, "marketCap": 1e12, "returnOnEquity": 0.05},
                        {"fcf": {2025: -1.0, 2024: -1.0, 2023: 1.0, 2022: -1.0}},
                        {**GOOD_VAL, "nd_ebitda": 3.5, "fair": None}, value60=1e9, bank=False)
    joined = " | ".join(fails)
    for word in ("traded value", "market cap", "ROE", "free cash flow", "net debt", "fair value"):
        assert word in joined


def test_banks_skip_cash_flow_and_debt_tests():
    assert sc.evaluate(GOOD_INFO, {"fcf": {}}, {**GOOD_VAL, "nd_ebitda": None}, value60=8e9, bank=True) == []


def test_rank_puts_passing_best_score_first():
    rows = [{"ticker": "A", "fails": [], "final": 40.0}, {"ticker": "B", "fails": ["x"], "final": 90.0},
            {"ticker": "C", "fails": [], "final": 70.0}]
    assert [r["ticker"] for r in sc.rank(rows)] == ["C", "A", "B"]


def test_watch_adds_universe_row_and_keeps_watch_date(tmp_path, monkeypatch):
    from datetime import timedelta

    from idx_agent import data, shariah
    from idx_agent.db import WatchItem, aware, now_wib, session

    codes = tmp_path / "des_codes.txt"
    codes.write_text("# test\nNEWC\n")
    uni = tmp_path / "uni.csv"
    uni.write_text("ticker,name,sector,des,jii70,verified,review_date\n")
    monkeypatch.setattr(sc, "DES_CODES", codes)
    monkeypatch.setattr(shariah, "UNIVERSE_CSV", uni)
    monkeypatch.setattr(data, "fundamentals", lambda t: {"longName": "New, Co", "sector": "Industrials"})
    with session() as s:
        old = s.get(WatchItem, "NEWC")
        if old:
            s.delete(old)
        s.add(WatchItem(ticker="NEWC", added_at=now_wib() - timedelta(days=50)))
        s.commit()
    assert "Shariah universe" in sc.watch("NEWC")
    assert shariah.is_eligible("NEWC") == (True, "")
    with session() as s:
        assert (now_wib() - aware(s.get(WatchItem, "NEWC").added_at)).days >= 49  # clock not restarted
    import pytest
    with pytest.raises(ValueError, match="not on the current DES"):
        sc.watch("ZZZZ")


def test_funnel_stops_each_stock_at_its_first_failed_stage():
    bad = sc.evaluate({"marketCap": 1e12, "returnOnEquity": 0.01}, {"fcf": {2025: -1}}, {"nd_ebitda": 9}, 1e9, False)
    prefixes = tuple(p for _, ps in sc.STAGES for p in ps)
    assert len(bad) == 6 and all(f.startswith(prefixes) for f in bad)  # every reason belongs to a stage
    rows = [{"ticker": "AAAA", "fails": [], "zone": "buy"}, {"ticker": "BBBB", "fails": bad[2:], "zone": None},
            {"ticker": "CCCC", "fails": bad[3:4], "zone": "fair"}, {"ticker": "DDDD", "fails": [], "zone": "above fair"}]
    f = sc.funnel(rows)
    assert [(s["id"], s["left"], s["stopped"]) for s in f["stages"]] == [
        ("liquid", 4, []), ("business", 3, ["BBBB"]), ("audit", 2, ["CCCC"]), ("value", 2, [])]
    assert f["zones"] == {"buy": 1, "fair": 0, "above fair": 1}



def test_roe_combines_the_four_year_average_with_the_latest_year():
    fin = {**GOOD_FIN, "net_income": {y: 20.0 for y in range(2021, 2026)}, "equity": {y: 100.0 for y in range(2022, 2026)}}
    assert sc.roe_average(fin) == 0.2
    assert sc.roe_average({"net_income": {2025: 1.0}, "equity": {2025: 5.0}}) is None  # one year is no average
    assert 0.07 < sc.roe_combined(0.07, 0.2) < 0.2 and sc.roe_combined(0.07, None) == 0.07
    assert sc.evaluate({**GOOD_INFO, "returnOnEquity": 0.07}, fin, GOOD_VAL, 8e9, False) == []  # one weak year
    assert sc.evaluate({**GOOD_INFO, "returnOnEquity": 0.12}, {**fin, "net_income": {y: 3.0 for y in range(2022, 2026)}},
                       GOOD_VAL, 8e9, False)  # one good year doesn't hide four poor ones


def test_a_result_without_scores_counts_as_no_screen():
    sc.RESULT.write_text('{"rows": []}')
    assert sc.last() is None
