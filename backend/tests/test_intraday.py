"""Intraday paper mode: opening-range breakout on 15-minute bars (synthetic bars, no network)."""

import pandas as pd
import pytest

from idx_agent import intraday as it


def day(rows, d="2026-12-28"):
    """rows: (HH:MM, open, high, low, close)."""
    idx = pd.to_datetime([f"{d} {t}" for t, *_ in rows])
    return pd.DataFrame([r[1:] for r in rows], columns=["open", "high", "low", "close"], index=idx).assign(volume=1000)


OPEN = [("09:00", 1000, 1010, 995, 1005), ("09:15", 1005, 1010, 1000, 1008)]  # opening range 995–1010


def test_breakout_then_target():
    bars = day(OPEN + [("09:30", 1008, 1016, 1007, 1015),  # closes above 1010 → buy 1015, stop 995, target 1055
                       ("09:45", 1015, 1060, 1014, 1050)])
    t = it.orb_trade(bars)
    assert (t["entry"], t["stop"], t["target"], t["exit"], t["why"]) == (1015, 995, 1055, 1055, "target")
    assert t["r"] == pytest.approx(2.0)


def test_stop_and_time_exit_and_no_signal():
    stop = day(OPEN + [("09:30", 1008, 1016, 1007, 1015), ("09:45", 1015, 1016, 990, 992)])
    assert it.orb_trade(stop)["why"] == "stop" and it.orb_trade(stop)["exit"] == 995
    flat = day(OPEN + [("09:30", 1008, 1016, 1007, 1015), ("15:45", 1015, 1025, 1010, 1020)])
    assert it.orb_trade(flat)["why"] == "time" and it.orb_trade(flat)["exit"] == 1020
    quiet = day(OPEN + [("09:30", 1008, 1009, 1001, 1005), ("10:00", 1005, 1009, 1000, 1002)])
    assert it.orb_trade(quiet) is None
    late = day(OPEN + [("14:45", 1008, 1016, 1007, 1015)])  # breakout after the entry window
    assert it.orb_trade(late) is None


def test_too_wide_range_is_skipped():
    wide = day([("09:00", 1000, 1050, 990, 1040), ("09:15", 1040, 1050, 1000, 1045), ("09:30", 1045, 1060, 1044, 1055)])
    assert it.orb_trade(wide) is None  # stop 6% away > MAX_STOP_PCT


def test_backtest_summary():
    days = [day(OPEN + [("09:30", 1008, 1016, 1007, 1015), ("09:45", 1015, 1060, 1014, 1050)], d)
            for d in ("2026-12-28", "2026-12-29")]
    days.append(day(OPEN + [("09:30", 1008, 1016, 1007, 1015), ("09:45", 1015, 1016, 990, 992)], "2026-12-30"))
    out = it.backtest_bars({"AAAA": pd.concat(days)})
    s = out["summary"]
    assert s["trades"] == 3 and s["wins"] == 2 and s["avg_r"] == pytest.approx(1.0)
    assert s["avg_net_pct"] < (1055 / 1015 * 2 + 995 / 1015 - 3) / 3 * 100  # fees reduce the gross average


def test_intraday_sells_skip_cooling_off_and_caps():
    from idx_agent import guards
    from idx_agent.guards import GuardContext, OrderIntent
    ctx = GuardContext(OrderIntent("SELL", "TLKM", 8, 3000.0, "intraday", "intraday"),
                       {"positions": [{"ticker": "TLKM", "lots": 8, "bucket": "intraday"}], "equity": 1e8, "cash": 1e8})
    for g in (guards.sell_cooldown, guards.urge_sell_cap, guards.sell_trigger_known):
        assert g(ctx) is None
