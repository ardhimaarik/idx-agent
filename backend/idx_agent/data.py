"""Market data: Yahoo Finance (.JK, ~10-15 min delayed) + Google News RSS.

Everything is cached in-process so the scheduler, API and agent can share it.
Swap this module out if you subscribe to a real-time IDX feed.
"""

from __future__ import annotations

import logging
import time
import urllib.parse
from dataclasses import dataclass
from threading import Lock

import feedparser
import pandas as pd
import yfinance as yf

from .idx_rules import from_yahoo, to_yahoo

log = logging.getLogger(__name__)

_cache: dict[str, tuple[float, object]] = {}
_lock = Lock()


RETRY_AFTER = 600  # seconds before a failed download is tried again


def _cached(key: str, ttl: float, fn, ok=lambda val: True):
    """ok(val) False: a failed download, kept only RETRY_AFTER instead of ttl."""
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
    val = fn()
    with _lock:
        _cache[key] = (time.time() if ok(val) else time.time() - ttl + RETRY_AFTER, val)
    return val


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].dropna(subset=["close"])
    df = df[df["volume"] > 0] if len(df) > 5 else df
    df.index = pd.to_datetime(df.index).tz_localize(None)
    return df


def history(ticker: str, period: str = "1y", interval: str = "1d") -> pd.DataFrame:
    sym = to_yahoo(ticker)

    def load():
        df = yf.Ticker(sym).history(period=period, interval=interval, auto_adjust=False)
        return _clean(df) if not df.empty else df

    ttl = 300 if interval == "1d" else 60
    return _cached(f"h:{sym}:{period}:{interval}", ttl, load)


def history_many(tickers: list[str], period: str = "1y") -> dict[str, pd.DataFrame]:
    """Batch download daily bars; returns {TICKER: df}."""
    syms = [to_yahoo(t) for t in tickers]
    key = f"hm:{','.join(sorted(syms))}:{period}"

    def load():
        raw = yf.download(syms, period=period, interval="1d", auto_adjust=False,
                          group_by="ticker", progress=False, threads=True)
        out: dict[str, pd.DataFrame] = {}
        for sym in syms:
            try:
                df = raw[sym] if len(syms) > 1 else raw
                df = _clean(df)
                if len(df) >= 30:
                    out[from_yahoo(sym)] = df
            except (KeyError, ValueError):
                log.warning("no data for %s", sym)
        return out

    return _cached(key, 300, load)


@dataclass
class Quote:
    ticker: str
    price: float
    prev_close: float
    change_pct: float
    volume: float
    as_of: str


def quote(ticker: str) -> Quote | None:
    df = history(ticker, period="5d", interval="1d")
    if df is None or df.empty:
        return None
    last = df.iloc[-1]
    prev = df["close"].iloc[-2] if len(df) > 1 else last["close"]
    return Quote(
        ticker=from_yahoo(ticker),
        price=float(last["close"]),
        prev_close=float(prev),
        change_pct=float((last["close"] / prev - 1) * 100) if prev else 0.0,
        volume=float(last["volume"]),
        as_of=str(df.index[-1].date()),
    )


FUND_FIELDS = [
    "longName", "sector", "industry", "marketCap", "trailingPE", "forwardPE", "priceToBook",
    "returnOnEquity", "returnOnAssets", "profitMargins", "debtToEquity", "dividendYield",
    "payoutRatio", "revenueGrowth", "earningsGrowth", "currentRatio", "beta",
    "fiftyTwoWeekHigh", "fiftyTwoWeekLow", "bookValue", "trailingEps",
]


def fundamentals(ticker: str) -> dict:
    sym = to_yahoo(ticker)

    def load():
        try:
            info = yf.Ticker(sym).info or {}
        except Exception as e:  # yfinance raises many things on bad symbols
            log.warning("fundamentals %s failed: %s", sym, e)
            info = {}
        out = {k: info.get(k) for k in FUND_FIELDS}
        # yfinance returns dividendYield already in percent for many markets; normalise to %.
        dy = out.get("dividendYield")
        if dy is not None and dy < 1:
            out["dividendYield"] = dy * 100
        return out

    return _cached(f"f:{sym}", 6 * 3600, load, ok=lambda out: any(v is not None for v in out.values()))


def news(ticker_or_query: str, limit: int = 8) -> list[dict]:
    """Recent Indonesian news headlines via Google News RSS."""
    q = ticker_or_query
    if q.isalpha() and q.isupper() and len(q) == 4:
        q = f"saham {q}"
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": f"{q} when:7d", "hl": "id", "gl": "ID", "ceid": "ID:id"}
    )

    def load():
        feed = feedparser.parse(url)
        return [
            {"title": e.get("title", ""), "link": e.get("link", ""), "published": e.get("published", ""),
             "source": (e.get("source") or {}).get("title", "")}
            for e in feed.entries[:limit]
        ]

    return _cached(f"n:{q}:{limit}", 1800, load)


def listed() -> list[str]:
    """Every stock Yahoo lists on the IDX, without ".JK"."""
    out: list[str] = []
    while True:
        quotes = yf.screen(yf.EquityQuery("eq", ["exchange", "JKT"]), offset=len(out), size=250,
                           sortField="intradaymarketcap", sortAsc=False).get("quotes", [])
        out += [q["symbol"].removesuffix(".JK") for q in quotes]
        if len(quotes) < 250:
            return sorted(set(out))


def _row(df: pd.DataFrame, *names: str) -> dict[int, float]:
    """{fiscal year: value} for the first row name present (Yahoo statement frames, newest column first)."""
    for n in names:
        if df is not None and n in df.index:
            s = df.loc[n].dropna()
            return {c.year: float(v) for c, v in s.items()}
    return {}


MONEY_ROWS = ("eps", "fcf", "ebit", "ebitda", "interest", "net_debt", "total_debt", "cash", "net_income", "minority_ni",
              "equity", "revenue", "op_cash", "cur_assets", "cur_debts")


def to_idr(fin: dict, rate: float) -> dict:
    """Statements reported in another currency (e.g. USD for INCO, MDKA, PGAS, ADRO) → IDR at `rate`.
    Share counts and Yahoo's info fields (trailingEps, sharesOutstanding) are already in IDR / units."""
    return {k: ({y: v * rate for y, v in fin[k].items()} if k in MONEY_ROWS else fin[k]) for k in fin}


def fx_to_idr(currency: str) -> float | None:
    try:
        return float(yf.Ticker(f"{currency}IDR=X").history(period="5d")["Close"].dropna().iloc[-1])
    except Exception as e:  # yfinance raises many things on bad symbols
        log.warning("fx %s/IDR failed: %s", currency, e)
        return None


def financials(ticker: str) -> dict:
    """Annual statement lines used by the valuation model (up to ~5 fiscal years), in IDR. Cached 24h.
    Non-IDR statements are converted at today's rate (so older years' PER is approximate); {} if no rate."""
    sym = to_yahoo(ticker)

    def load():
        try:
            t = yf.Ticker(sym)
            inc, cf, bs = t.income_stmt, t.cashflow, t.balance_sheet
            info = t.info or {}
        except Exception as e:  # yfinance raises many things on bad symbols
            log.warning("financials %s failed: %s", sym, e)
            return {}
        ebit = _row(inc, "EBIT")
        dep = _row(inc, "Reconciled Depreciation")
        ebitda = _row(inc, "Normalized EBITDA", "EBITDA") or {y: ebit[y] + dep.get(y, 0.0) for y in ebit}
        capex = _row(cf, "Capital Expenditure")  # negative; IDX companies rarely have an "Operating Cash Flow" row
        fin = {
            "eps": _row(inc, "Diluted EPS", "Basic EPS"), "fcf": _row(cf, "Free Cash Flow"),
            "ebit": ebit, "ebitda": ebitda, "interest": _row(inc, "Interest Expense"),
            "net_debt": _row(bs, "Net Debt"), "total_debt": _row(bs, "Total Debt"),
            "cash": _row(bs, "Cash And Cash Equivalents"), "shares": _row(bs, "Ordinary Shares Number"),
            "revenue": _row(inc, "Total Revenue"), "op_cash": {y: v - capex.get(y, 0.0) for y, v in _row(cf, "Free Cash Flow").items()},
            "cur_assets": _row(bs, "Current Assets"), "cur_debts": _row(bs, "Current Liabilities"),
            "net_income": _row(inc, "Net Income"), "equity": _row(bs, "Stockholders Equity", "Common Stock Equity"), "minority_ni": _row(inc, "Minority Interests"),
            "eps_ttm": info.get("trailingEps"), "shares_out": info.get("sharesOutstanding"),
        }
        cur = info.get("financialCurrency")
        if not cur:  # Yahoo refused the request: reading USD statements as rupiah gives a fair value near zero
            log.warning("financials %s: reporting currency unknown, statements not used", sym)
            return {}
        if cur == "IDR":
            return fin
        rate = fx_to_idr(cur)
        return to_idr(fin, rate) if rate else {}

    return _cached(f"fin:{sym}", 24 * 3600, load, ok=bool)


def corporate_actions(ticker: str) -> dict[str, list[tuple[str, float]]]:
    """Dividends (Rp per share) and splits (ratio) by ex-date, from Yahoo Finance. Cached 12h."""
    sym = to_yahoo(ticker)

    def load():
        try:
            t = yf.Ticker(sym)
            div, spl = t.dividends, t.splits
        except Exception as e:  # yfinance raises many things on bad symbols
            log.warning("corporate actions %s failed: %s", sym, e)
            return {"dividends": [], "splits": []}
        return {"dividends": [(str(d.date()), float(v)) for d, v in div.items() if v > 0],
                "splits": [(str(d.date()), float(v)) for d, v in spl.items() if v > 0]}

    return _cached(f"ca:{sym}", 12 * 3600, load)


def last_period_end(ticker: str):
    """End date of the latest quarterly statement Yahoo has (a new one appears ~1 month after the quarter). Cached 24h."""
    sym = to_yahoo(ticker)

    def load():
        try:
            cols = yf.Ticker(sym).quarterly_income_stmt.columns
            return max(cols).date() if len(cols) else None
        except Exception as e:  # yfinance raises many things on bad symbols
            log.warning("quarterly statements %s failed: %s", sym, e)
            return None

    return _cached(f"qe:{sym}", 24 * 3600, load)
