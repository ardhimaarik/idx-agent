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


def _fake(monkeypatch, eps, ebitda=100.0, net_debt=0.0, ebit=50.0, interest=5.0, price=1000.0, sector="Consumer"):
    fin = {"eps": eps, "fcf": {2024: 10.0, 2023: 10.0, 2022: 10.0}, "ebit": {2024: ebit}, "ebitda": {2024: ebitda},
           "interest": {2024: -interest}, "net_debt": {2024: net_debt}, "total_debt": {}, "cash": {}, "shares": {},
           "eps_ttm": eps[max(eps)], "shares_out": 1.0}
    idx = pd.to_datetime(["2022-12-30", "2023-12-29", "2024-12-30"])
    monkeypatch.setattr(data, "financials", lambda t: fin)
    monkeypatch.setattr(data, "history", lambda t, period="1y": pd.DataFrame({"close": [1000.0] * 3}, index=idx))
    monkeypatch.setattr(data, "quote", lambda t: type("Q", (), {"price": price})())
    monkeypatch.setattr(v.shariah, "sector_of", lambda t: sector)
    monkeypatch.setattr(v.shariah, "bucket_of", lambda t: "core")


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
