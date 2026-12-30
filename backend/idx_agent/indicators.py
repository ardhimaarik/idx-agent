"""Technical indicators (pure pandas)."""

from __future__ import annotations

import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def rsi(s: pd.Series, n: int = 14) -> pd.Series:
    d = s.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, 1e-12)
    return 100 - 100 / (1 + rs)


def macd(s: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(s, fast) - ema(s, slow)
    sig = ema(line, signal)
    return pd.DataFrame({"macd": line, "macd_signal": sig, "macd_hist": line - sig})


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    prev = df["close"].shift()
    tr = pd.concat([df["high"] - df["low"], (df["high"] - prev).abs(), (df["low"] - prev).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    c = out["close"]
    out["sma20"], out["sma50"], out["sma200"] = sma(c, 20), sma(c, 50), sma(c, 200)
    out["ema9"] = ema(c, 9)
    out["rsi14"] = rsi(c)
    out = out.join(macd(c))
    out["atr14"] = atr(out)
    out["vol20"] = out["volume"].rolling(20).mean()
    out["value20"] = (out["close"] * out["volume"]).rolling(20).mean()
    out["high20"] = out["high"].rolling(20).max().shift()
    out["high55"] = out["high"].rolling(55).max().shift()
    out["low10"] = out["low"].rolling(10).min().shift()
    out["ret_3m"] = c.pct_change(63)
    out["ret_6m"] = c.pct_change(126)
    return out


def snapshot(df: pd.DataFrame) -> dict:
    """Last-row indicator summary, JSON friendly."""
    e = enrich(df)
    r = e.iloc[-1]
    keys = ["close", "sma20", "sma50", "sma200", "rsi14", "macd", "macd_signal", "macd_hist", "atr14",
            "vol20", "value20", "high20", "high55", "low10", "ret_3m", "ret_6m", "volume"]
    snap = {k: (None if pd.isna(r[k]) else round(float(r[k]), 4)) for k in keys}
    snap["date"] = str(e.index[-1].date())
    return snap
