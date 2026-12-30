"""Data health checks and the stale-price filter used by the DCA / reserve planners (no network)."""

from datetime import date

import pandas as pd
import pytest

from idx_agent import data, dca, health


def bars(last: str, n: int = 60) -> pd.DataFrame:
    idx = pd.bdate_range(end=last, periods=n)
    return pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1e6}, index=idx)


@pytest.fixture
def feed(monkeypatch):
    frames = {"TLKM": bars("2027-03-10"), "ICBP": bars("2027-03-10"), "SIDO": bars("2027-03-03")}  # SIDO 5 days behind
    monkeypatch.setattr(data, "history", lambda t, period="1y", interval="1d": bars("2027-03-10", 250))
    monkeypatch.setattr(data, "history_many", lambda ts, period="1y": {t: frames[t] for t in ts if t in frames})
    monkeypatch.setattr(data, "quote", lambda t: None)
    return frames


def test_business_day_count():
    assert health.bdays(date(2027, 3, 5), date(2027, 3, 8)) == 1  # Fri -> Mon
    assert health.bdays(date(2027, 3, 8), date(2027, 3, 8)) == 0


def test_stale_and_missing_prices_are_flagged(feed):
    stale = health.stale_tickers(["TLKM", "SIDO", "KLBF"])
    assert set(stale) == {"SIDO", "KLBF"} and "trading days behind" in stale["SIDO"] and stale["KLBF"] == "no price data"


def test_planners_never_price_off_stale_data(feed):
    assert set(dca.prices_for(["TLKM", "ICBP", "SIDO", "KLBF"])) == {"TLKM", "ICBP"}


def test_report_shape(feed):
    r = health.report()
    assert r["status"] in {"ok", "warn", "error"}
    names = [c["name"] for c in r["checks"]]
    assert names[:2] == ["IHSG feed", "Prices"] and "Shariah list (DES)" in names
    assert all(c["status"] in {"ok", "warn", "error"} for c in r["checks"])
