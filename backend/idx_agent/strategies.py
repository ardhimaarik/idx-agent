"""Signal generation.

Swing (days–weeks), on daily bars:
  * trend_pullback — uptrend (close > SMA50 > SMA200), RSI cooled to 38–55 and turning up
  * breakout       — close above 20-day high on >=1.5x average volume, above SMA50
  Exits: ATR stop, take-profit, trailing stop (highest close - 2.5 ATR), trend break (close < SMA50)

Core (long-term): a quality/value/dividend/momentum composite score, ranked across the
universe. The top N become core holdings; holdings that fall out of the top 2N or break
their long-term trend are sold at the monthly rebalance.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import pandas as pd

from .config import get_settings
from .idx_rules import round_to_tick
from .indicators import enrich


@dataclass
class SignalOut:
    ticker: str
    strategy: str
    action: str
    bucket: str
    score: float
    price: float
    stop_loss: float | None = None
    take_profit: float | None = None
    rationale: str = ""

    def dict(self) -> dict:
        return asdict(self)


def _liquid(e: pd.DataFrame) -> bool:
    v = e["value20"].iloc[-1]
    return not pd.isna(v) and v >= get_settings().min_avg_value_idr


def swing_entries(ticker: str, df: pd.DataFrame) -> list[SignalOut]:
    if len(df) < 210:
        return []
    e = enrich(df)
    if not _liquid(e):
        return []
    r, p = e.iloc[-1], e.iloc[-2]
    out: list[SignalOut] = []
    close, atr = float(r.close), float(r.atr14)

    uptrend = r.close > r.sma50 > r.sma200
    if uptrend and 38 <= r.rsi14 <= 55 and r.rsi14 > p.rsi14 and r.close > r.ema9 and r.macd_hist > p.macd_hist:
        stop = round_to_tick(close - 2 * atr, "down")
        tgt = round_to_tick(close + 3 * atr, "up")
        score = 50 + (55 - r.rsi14) + min(20, (r.sma50 / r.sma200 - 1) * 200)
        out.append(SignalOut(ticker, "trend_pullback", "BUY", "swing", round(score, 1), close, stop, tgt,
                             f"Uptrend (close>SMA50>SMA200), RSI {r.rsi14:.0f} turning up, MACD hist rising."))

    vol_ratio = r.volume / r.vol20 if r.vol20 else 0
    if r.close > r.high20 and vol_ratio >= 1.5 and r.close > r.sma50 and r.rsi14 < 78:
        stop = round_to_tick(max(float(r.low10), close - 2 * atr), "down")
        tgt = round_to_tick(close + 4 * atr, "up")
        score = 55 + min(25, (vol_ratio - 1.5) * 10) + (10 if r.close > r.high55 else 0)
        out.append(SignalOut(ticker, "breakout", "BUY", "swing", round(score, 1), close, stop, tgt,
                             f"Close {close:,.0f} broke 20d high {r.high20:,.0f} on {vol_ratio:.1f}x volume."))
    return out


def regime_ok(index_df: pd.DataFrame | None, at=None) -> bool:
    """Bull regime = IHSG close above its 200-day SMA (on/before date `at`)."""
    if not get_settings().regime_filter or index_df is None or len(index_df) < 200:
        return True
    c = index_df["close"]
    sma200 = c.rolling(200).mean()
    if at is not None:
        c, sma200 = c[c.index <= at], sma200[sma200.index <= at]
    return bool(c.iloc[-1] > sma200.iloc[-1])


def swing_exit(df: pd.DataFrame, stop: float | None, target: float | None, highest: float | None) -> tuple[str | None, float]:
    """Return (reason, new_highest) — reason is None if position should be held."""
    e = enrich(df)
    r = e.iloc[-1]
    close = float(r.close)
    highest = max(highest or close, close)
    trail = highest - 2.5 * float(r.atr14)
    if stop and close <= stop:
        return f"stop loss hit ({close:,.0f} <= {stop:,.0f})", highest
    if target and close >= target:
        return f"take profit ({close:,.0f} >= {target:,.0f})", highest
    if highest > (stop or 0) and close < trail and close > (stop or 0) and highest >= close * 1.05:
        return f"trailing stop ({close:,.0f} < {trail:,.0f})", highest
    if not pd.isna(r.sma50) and close < r.sma50 * 0.98:
        return "trend break (close < SMA50)", highest
    return None, highest


def _clip(x, lo, hi):
    return max(lo, min(hi, x))


def core_score(df: pd.DataFrame, f: dict) -> tuple[float, str]:
    """0-100 composite. Returns (score, explanation)."""
    e = enrich(df)
    r = e.iloc[-1]
    parts: dict[str, float] = {}

    roe = f.get("returnOnEquity")
    if roe is not None:
        parts["quality"] = _clip(roe * 100, 0, 30) / 30 * 25  # ROE 30%+ = full 25
    pe = f.get("trailingPE")
    pbv = f.get("priceToBook")
    if pe and pe > 0:
        parts["value"] = _clip((25 - pe) / 20, 0, 1) * 15  # PE 5 = full, 25+ = 0
        if pbv and pbv > 0 and roe:
            parts["value"] += _clip(roe * 100 / pbv / 10, 0, 1) * 5  # ROE/PBV earnings yield proxy
    dy = f.get("dividendYield")
    if dy is not None:
        parts["dividend"] = _clip(dy / 7, 0, 1) * 15
    de = f.get("debtToEquity")
    if de is not None:
        parts["balance"] = _clip((200 - de) / 200, 0, 1) * 10
    g = f.get("earningsGrowth") or f.get("revenueGrowth")
    if g is not None:
        parts["growth"] = _clip(g / 0.3, -0.5, 1) * 10
    mom = r.ret_6m if not pd.isna(r.ret_6m) else 0
    parts["momentum"] = _clip((mom + 0.1) / 0.4, 0, 1) * 10
    parts["trend"] = 10.0 if not pd.isna(r.sma200) and r.close > r.sma200 else 0.0

    available = {"quality": 25, "value": 20, "dividend": 15, "balance": 10, "growth": 10, "momentum": 10, "trend": 10}
    max_pts = sum(v for k, v in available.items() if k in parts)
    score = sum(parts.values()) / max_pts * 100 if max_pts else 0
    why = ", ".join(f"{k} {v:.0f}/{available[k]}" for k, v in parts.items())
    return (round(score, 1) if not math.isnan(score) else 0.0), why


def rank_core(data: dict[str, pd.DataFrame], funds: dict[str, dict]) -> list[SignalOut]:
    ranked: list[SignalOut] = []
    for t, df in data.items():
        if len(df) < 200:
            continue
        e = enrich(df)
        if not _liquid(e):
            continue
        score, why = core_score(df, funds.get(t, {}))
        close = float(df["close"].iloc[-1])
        ranked.append(SignalOut(t, "core_quality", "BUY", "core", score, close,
                                stop_loss=round_to_tick(close * 0.80, "down"), rationale=why))
    ranked.sort(key=lambda s: s.score, reverse=True)
    return ranked
