"""Bibit transaction-history import (stocks only), on made-up statement lines — never real user data."""

from datetime import date

import pandas as pd
import pytest

from idx_agent import bibit

STATEMENT = """PT BIBIT TUMBUH BERSAMA
Transaction History • 01 Jan 2025 – 31 Dec 2025
Some Person
SID : XXX
Mutual Fund - IDR
Txn. Date Name Type Unit NAV Buy Value Sell Value
10 Jun 2025 Some Sharia Fund Buy 743.196 1,345.5400 1,000,000 -
Total Rp1,000,000 -
Stocks - Transaction
Txn. Date Name Type Lot Price Net Buy Value Net Sell Value
03 Feb 2025 AAAA Buy 2 1,000 200,300 -
03 Feb 2025 AAAA Buy 2 1,000 200,300 -
Transaction History • 01 Jan 2025 – 31 Dec 2025 Page 2 of 3
Txn. Date Name Type Lot Price Net Buy Value Net Sell Value
10 Mar 2025 BBBB Buy 1 30,000 3,004,500 -
05 May 2025 AAAA Sell 2 1,500 - 299,250
Total Rp3,405,100 Rp299,250
* The net value is after deduction of fee and income tax (PPh 10%).
Stocks - Exercise
Txn. Date Name Shares Price Net Exercise Value
09 Jun 2025 AAAA-H 100 900 90,000
Total Rp90,000
Stocks - Cash Dividend
Txn. Date Name Lot Cash Dividend Net Value
24 Oct 2025 BBBB 1 500 45,000
Total Rp45,000
"""


def test_parse_stock_sections_and_check_totals():
    out = bibit.parse_lines(STATEMENT.splitlines())
    rows = out["rows"]
    assert [(r["kind"], r["ticker"], r["shares"]) for r in rows] == [
        ("BUY", "AAAA", 200), ("BUY", "AAAA", 200), ("BUY", "BBBB", 100), ("SELL", "AAAA", 200),
        ("EXERCISE", "AAAA", 100), ("DIVIDEND", "BBBB", 100)]
    assert rows[0]["date"] == date(2025, 2, 3) and rows[0]["value"] == 200_300 and rows[0]["price"] == 1000
    assert rows[3]["value"] == 299_250 and rows[5]["value"] == 45_000 and rows[5]["price"] == 500
    assert out["checks"] == [  # every section's rows add up to the statement's own Total line
        {"section": "Stocks - Transaction", "ok": True, "expected": [3_405_100, 299_250], "parsed": [3_405_100, 299_250]},
        {"section": "Stocks - Exercise", "ok": True, "expected": [90_000], "parsed": [90_000]},
        {"section": "Stocks - Cash Dividend", "ok": True, "expected": [45_000], "parsed": [45_000]}]
    assert out["warnings"] == []
    assert out["period"] == "01 Jan 2025 – 31 Dec 2025"


def test_total_mismatch_and_odd_rows_are_reported():
    lines = STATEMENT.replace("Total Rp90,000", "Total Rp91,000").replace(
        "10 Mar 2025 BBBB Buy 1 30,000", "10 Mar 2025 BBBB Buy 1.5 30,000").splitlines()
    out = bibit.parse_lines(lines)
    assert [c["ok"] for c in out["checks"]] == [True, False, True]  # the odd row still counts towards its Total
    assert any("1.5" in w and "BBBB" in w for w in out["warnings"])
    assert "BBBB" not in [r["ticker"] for r in out["rows"] if r["kind"] == "BUY"]  # but is kept out of holdings


def test_import_is_idempotent_but_keeps_genuine_duplicates():
    bibit.clear()
    first = bibit.store(bibit.parse_lines(STATEMENT.splitlines())["rows"])
    again = bibit.store(bibit.parse_lines(STATEMENT.splitlines())["rows"])
    assert (first, again) == ({"imported": 6, "skipped": 0}, {"imported": 0, "skipped": 6})
    assert len(bibit.transactions()) == 6  # the two identical AAAA buys on 3 Feb are both kept


def test_average_cost_realized_and_dividends():
    rows = bibit.parse_lines(STATEMENT.splitlines())["rows"]
    pos = bibit.positions(rows, prices={"AAAA": 1200, "BBBB": 32_000})
    a, b = pos["open"]["AAAA"], pos["open"]["BBBB"]
    # AAAA: 400 sh cost 400,600 → avg 1,001.5; sell 200 → realized 299,250 - 200,300 = 98,950; +100 exercise at 90,000
    assert a["shares"] == 300 and a["cost"] == pytest.approx(200_300 + 90_000)
    assert a["realized"] == pytest.approx(98_950) and a["market_value"] == 360_000
    assert b["dividends"] == 45_000 and b["unrealized"] == pytest.approx(3_200_000 - 3_004_500)
    assert pos["totals"]["dividends"] == 45_000 and pos["totals"]["realized"] == pytest.approx(98_950)


def test_month_end_values_for_the_chart():
    rows = bibit.parse_lines(STATEMENT.splitlines())["rows"]
    close = {"AAAA": pd.Series({pd.Timestamp("2025-02-28"): 1100.0, pd.Timestamp("2025-03-31"): 1200.0}),
             "BBBB": pd.Series({pd.Timestamp("2025-03-31"): 31_000.0})}
    snaps = bibit.month_end_values(rows, close, until=date(2025, 3, 31))
    assert [(d.date(), v) for d, v, _ in snaps] == [(date(2025, 2, 28), 400 * 1100.0),
                                                   (date(2025, 3, 31), 400 * 1200.0 + 100 * 31_000.0)]


def test_flows_buys_in_sells_out_dividends_stay_in_value():
    rows = bibit.parse_lines(STATEMENT.splitlines())["rows"]
    f = bibit.flows(rows)
    assert sum(a for _, a in f) == pytest.approx(200_300 * 2 + 3_004_500 + 90_000 - 299_250)
    close = {"AAAA": pd.Series({pd.Timestamp("2025-10-31"): 1000.0}), "BBBB": pd.Series({pd.Timestamp("2025-10-31"): 30_000.0})}
    (_, v, _), = bibit.month_end_values(rows, close, until=date(2025, 10, 31), start=date(2025, 10, 1))
    assert v == 300 * 1000.0 + 100 * 30_000.0 + 45_000  # dividends received count as value


@pytest.mark.parametrize("kw, action", [
    (dict(des=False), "des_exit"),
    (dict(screen="fail", zone="above fair"), "exit_watch"),  # one failed screen never sells
    (dict(screen="fail", confirmed=True, zone="above fair"), "exit_tranche"),
    (dict(screen="fail", confirmed=True, zone="fair"), "exit_wait"),  # the "fair" zone is still below fair value
    (dict(screen="fail", confirmed=True, zone=None), "exit_wait"),
    (dict(screen="not liquid", confirmed=True, zone="above fair"), "exit_tranche"),
    (dict(), "keep"),
    (dict(zone="above fair"), "pause"),
    (dict(weight_pct=19.0), "overweight"),
    (dict(in_model=False), "not_in_plan"),
    (dict(screen="unknown"), "keep"),
])
def test_status_follows_the_chosen_exit_rules(kw, action):
    args = dict(des=True, screen="pass", confirmed=False, in_model=True, zone="fair", weight_pct=5.0) | kw
    assert bibit.status(**args)["action"] == action


def test_selling_shares_bought_before_the_statements_is_left_out():
    rows = [
        {"date": date(2024, 2, 1), "ticker": "CCCC", "kind": "BUY", "shares": 100, "price": 100, "value": 10_000},
        {"date": date(2024, 6, 1), "ticker": "CCCC", "kind": "SELL", "shares": 1000, "price": 120, "value": 120_000},
    ]
    norm, warns = bibit.normalize(rows)
    assert norm[1]["shares"] == 100 and norm[1]["value"] == pytest.approx(12_000)
    assert any("CCCC" in w and "900" in w for w in warns)
    pos = bibit.positions(norm, prices={})
    assert pos["closed"]["CCCC"]["realized"] == pytest.approx(2_000)
    assert sum(a for _, a in bibit.flows(norm)) == pytest.approx(10_000 - 12_000)
