"""Valuation model: DCF, PER history and the two quantitative exit triggers (no network)."""

import pandas as pd
import pytest

from idx_agent import data, valuation as v


def test_dcf_matches_hand_calculation():
    # zero growth everywhere except the fade to 4%: check against an explicit sum
    fcf, wacc, tg = 100.0, 0.11, 0.04
    f, pv = fcf, 0.0
    for n in range(1, 11):
        g = 0.0 if n <= 5 else 0.04 * (n - 5) / 5
        f *= 1 + g
        pv += f / (1 + wacc) ** n
    pv += f * (1 + tg) / (wacc - tg) / (1 + wacc) ** 10
    assert v.dcf_per_share(fcf, 0.0, net_debt=50.0, shares=2.0) == pytest.approx((pv - 50) / 2)
    assert v.dcf_per_share(-5, 0.05, 0, 1) is None


def test_eps_cagr_and_pe_history():
    assert v.eps_cagr({2021: 100, 2023: 121}) == pytest.approx(0.10)
    assert v.pe_history({2023: 100, 2024: -5}, {2023: 1500, 2024: 900}) == {2023: 15.0}


def _fake(monkeypatch, eps, ebitda=100.0, net_debt=0.0, ebit=50.0, interest=5.0, price=1000.0, sector="Consumer",
          fcf=10.0, minority_ni=0.0, bucket="core", eps_ttm=None):
    fin = {"eps": eps, "fcf": {2024: fcf, 2023: fcf, 2022: fcf}, "ebit": {2024: ebit}, "ebitda": {2024: ebitda},
           "interest": {2024: -interest}, "net_debt": {2024: net_debt}, "total_debt": {}, "cash": {}, "shares": {},
           "net_income": {2024: 100.0}, "minority_ni": {2024: -minority_ni},
           "eps_ttm": eps_ttm or eps[max(eps)], "shares_out": 1.0}
    idx = pd.to_datetime(["2022-12-30", "2023-12-29", "2024-12-30"])
    monkeypatch.setattr(data, "financials", lambda t: fin)
    monkeypatch.setattr(data, "history", lambda t, period="1y": pd.DataFrame({"close": [1000.0] * 3}, index=idx))
    monkeypatch.setattr(data, "quote", lambda t: type("Q", (), {"price": price})())
    monkeypatch.setattr(v.shariah, "sector_of", lambda t: sector)
    monkeypatch.setattr(v.shariah, "bucket_of", lambda t: bucket)


def test_overvaluation_trigger(monkeypatch):
    _fake(monkeypatch, {2022: 100.0, 2023: 100.0, 2024: 100.0}, price=2500.0)  # PER 25 vs 5y avg 10
    r = v._value("XXXX")
    assert r["pe_avg5"] == pytest.approx(10.0) and "OVERVALUATION" in r["triggers"]


def test_debt_trigger_and_buy_zone(monkeypatch):
    _fake(monkeypatch, {2023: 100.0, 2024: 100.0}, ebitda=100.0, net_debt=500.0, ebit=20.0, interest=10.0)
    r = v._value("XXXX")
    assert r["nd_ebitda"] == pytest.approx(5.0) and r["interest_cover"] == pytest.approx(2.0)
    assert "DEBT" in r["triggers"]
    assert r["buy_below"] == pytest.approx(r["fair"] * 0.85)


def test_bank_uses_per_only(monkeypatch):
    _fake(monkeypatch, {2023: 100.0, 2024: 100.0}, net_debt=10_000.0, ebit=1.0, sector="Financials")
    r = v._value("BRIS")
    assert r["dcf_fair"] is None and "DEBT" not in r["triggers"] and r["fair"] == pytest.approx(1000.0)


def test_usd_statements_are_converted_to_idr():
    fin = {"eps": {2025: 0.01}, "fcf": {2025: 1e6}, "ebit": {2025: 2.0}, "ebitda": {2025: 3.0}, "interest": {2025: 1.0},
           "net_debt": {2025: 5.0}, "total_debt": {}, "cash": {}, "shares": {2025: 100.0},
           "eps_ttm": 160.0, "shares_out": 100.0}
    out = data.to_idr(fin, 16_000.0)
    assert out["eps"] == {2025: 160.0} and out["fcf"] == {2025: 1.6e10} and out["net_debt"] == {2025: 80_000.0}
    assert out["shares"] == {2025: 100.0} and out["eps_ttm"] == 160.0  # counts and Yahoo's IDR fields untouched


def test_dcf_counts_only_the_owners_share(monkeypatch):
    _fake(monkeypatch, {2023: 100.0, 2024: 100.0}, fcf=1000.0, minority_ni=25.0)  # minorities earn 20% of profit
    r = v._value("XXXX")
    assert r["owner_share"] == pytest.approx(0.8)
    assert r["dcf_fair"] == pytest.approx(v.dcf_per_share(1000.0, 0.0, 0.0, 1.0) * 0.8)


def test_fair_is_the_lower_of_dcf_and_median_per(monkeypatch):
    # PERs 10, 10, 40 → median 10 (mean would be 20); DCF of FCF 1,000 is far above 10 × 100
    _fake(monkeypatch, {2022: 100.0, 2023: 100.0, 2024: 25.0}, fcf=1000.0, eps_ttm=100.0)
    r = v._value("XXXX")
    assert r["pe_median"] == pytest.approx(10.0) and r["relative_fair"] == pytest.approx(1000.0)
    assert r["dcf_fair"] > r["relative_fair"] and r["fair"] == pytest.approx(r["relative_fair"])


def test_cyclicals_use_average_earnings_and_tiny_earnings_give_no_per_value(monkeypatch):
    _fake(monkeypatch, {2022: 100.0, 2023: 100.0, 2024: 100.0}, fcf=-1.0, bucket="cyclical", eps_ttm=40.0)
    r = v._value("XXXX")  # PER 10 × average EPS 100, not × the trough 40
    assert r["relative_fair"] == pytest.approx(1000.0) and r["buy_below"] == pytest.approx(700.0)
    _fake(monkeypatch, {2022: 10.0, 2023: 10.0, 2024: 10.0}, fcf=-1.0)  # PER 100 every year
    r = v._value("XXXX")
    assert r["relative_fair"] is None and r["fair"] is None and r["zone"] is None
