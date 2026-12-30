"""Walk-forward backtest of the swing rules on daily bars (one position per stock at a time).

Entries fill at the signal day's close, exits at the close of the exit day; round-trip
fees (buy + sell) are deducted. Survivorship bias applies (today's index members).
"""

from __future__ import annotations

import statistics as st
from collections import Counter

from . import data
from .config import get_settings
from .strategies import regime_ok, swing_entries, swing_exit
from .universe import BENCHMARK, get_universe


def run(days: int = 250, tickers: list[str] | None = None) -> dict:
    cfg = get_settings()
    fees = (cfg.buy_fee_pct + cfg.sell_fee_pct) / 100
    hist = data.history_many(tickers or get_universe(), period="3y")
    index_df = data.history(BENCHMARK, period="3y")
    trades = []
    for t, df in hist.items():
        i = max(210, len(df) - days)
        while i < len(df) - 1:
            sigs = swing_entries(t, df.iloc[: i + 1])
            if sigs and not regime_ok(index_df, df.index[i]):
                sigs = []
            if not sigs:
                i += 1
                continue
            s = sigs[0]
            highest, reason, j = None, "open", len(df) - 1
            for j in range(i + 1, len(df)):
                r, highest = swing_exit(df.iloc[: j + 1], s.stop_loss, s.take_profit, highest)
                if r:
                    reason = r.split(" (")[0]
                    break
            ret = float(df["close"].iloc[j] / s.price - 1 - fees)
            trades.append({"ticker": t, "strategy": s.strategy, "entry_date": str(df.index[i].date()),
                           "exit_date": str(df.index[j].date()), "return_pct": round(ret * 100, 2),
                           "bars": j - i, "exit": reason})
            i = j + 1

    def stats(rows):
        if not rows:
            return {"trades": 0}
        rets = [r["return_pct"] for r in rows]
        wins = [r for r in rets if r > 0]
        losses = [r for r in rets if r <= 0]
        return {"trades": len(rows), "win_rate": round(100 * len(wins) / len(rows), 1),
                "avg_return_pct": round(st.mean(rets), 2),
                "avg_win_pct": round(st.mean(wins), 2) if wins else 0,
                "avg_loss_pct": round(st.mean(losses), 2) if losses else 0,
                "profit_factor": round(sum(wins) / -sum(losses), 2) if losses and sum(losses) else None,
                "avg_bars": round(st.mean(r["bars"] for r in rows), 1)}

    by_strat = {k: stats([r for r in trades if r["strategy"] == k]) for k in {r["strategy"] for r in trades}}
    return {"overall": stats(trades), "by_strategy": by_strat,
            "exits": dict(Counter(r["exit"] for r in trades)), "trades": trades}
