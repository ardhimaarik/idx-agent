"""Yahoo refusing requests must give "unknown", never a wrong number."""

import json

import pandas as pd
import pytest

from idx_agent import data, screener, shariah, valuation


class Refused:
    """Statements arrive, but the info request (with the reporting currency) is refused."""
    info: dict = {"trailingPegRatio": None}
    income_stmt = pd.DataFrame({pd.Timestamp("2025-12-31"): [0.0023]}, index=["Diluted EPS"])
    cashflow = balance_sheet = pd.DataFrame()

    def __init__(self, sym):
        pass


@pytest.fixture(autouse=True)
def empty_cache(monkeypatch):
    monkeypatch.setattr(data, "_cache", {})


def test_statements_in_an_unknown_currency_are_not_used(monkeypatch):
    monkeypatch.setattr(data.yf, "Ticker", Refused)
    monkeypatch.setattr(data, "quote", lambda t: None)
    assert data.financials("ESSA") == {}
    assert valuation.value("ESSA").get("zone") is None


def test_a_refused_download_is_retried_after_minutes_not_a_day(monkeypatch):
    monkeypatch.setattr(data.yf, "Ticker", Refused)
    now = [1000.0]
    monkeypatch.setattr(data.time, "time", lambda: now[0])
    assert data.financials("ESSA") == {}
    monkeypatch.setattr(Refused, "info", {"financialCurrency": "IDR"})
    assert data.financials("ESSA") == {}
    now[0] += data.RETRY_AFTER + 1
    assert data.financials("ESSA")["eps"] == {2025: 0.0023}


def test_a_screen_without_company_data_keeps_the_previous_one(monkeypatch, tmp_path):
    result = tmp_path / "screen.json"
    result.write_text(json.dumps({"old": True}))
    monkeypatch.setattr(screener, "RESULT", result)
    monkeypatch.setattr(shariah, "any_allowed", lambda: False)
    monkeypatch.setattr(screener, "des_codes", lambda: ["AAAA", "BBBB"])
    prices = pd.DataFrame({"close": [1000.0] * 60, "volume": [1e8] * 60})
    monkeypatch.setattr(data, "history_many", lambda ts, period: {t: prices for t in ts})
    monkeypatch.setattr(data, "fundamentals", lambda t: {})
    assert "error" in screener.run()
    assert json.loads(result.read_text()) == {"old": True}
