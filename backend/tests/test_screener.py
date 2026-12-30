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


def test_rank_puts_passing_cheapest_first():
    rows = [{"ticker": "A", "fails": [], "discount_pct": -10.0}, {"ticker": "B", "fails": ["x"], "discount_pct": -60.0},
            {"ticker": "C", "fails": [], "discount_pct": -40.0}]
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
