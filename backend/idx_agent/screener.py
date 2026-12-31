"""Long-term Shariah screener: which DES stocks are worth putting on the watchlist?

Stage 1 (fast, one batch download): every DES stock with ≥ MIN_VALUE60 average daily traded value.
Stage 2 (slow, ~3 s per stock): fundamentals + the valuation model, then these filters:
  - market cap ≥ MIN_MCAP;  ROE ≥ MIN_ROE;  a fair value from the valuation model;
  - non-banks: free cash flow positive in ≥ 3 of the last 4 years; net debt/EBITDA ≤ MAX_ND_EBITDA
    (stricter than the 4× DEBT exit trigger).
Passing stocks are ranked cheapest vs fair value first. Nothing is bought or watched automatically: you pick
candidates for the 90-day watchlist. Runs twice a year after the DES update (June, December) or on demand.
"""

from __future__ import annotations

import json
import threading

from . import data, shariah, valuation
from .config import BASE_DIR
from .db import WatchItem, now_wib, session, watchlist

MIN_VALUE60 = 5e9  # Rp/day
MIN_MCAP = 5e12  # Rp
MIN_ROE = 0.10
MAX_ND_EBITDA = 3.0
DES_CODES = BASE_DIR / "plan" / "des_codes.txt"
RESULT = BASE_DIR / "data" / "screen.json"
_running = threading.Lock()


def evaluate(info: dict, fin: dict, val: dict, value60: float, bank: bool) -> list[str]:
    """Reasons the stock fails the long-term screen ([] = passes)."""
    fails = []
    if value60 < MIN_VALUE60:
        fails.append(f"traded value Rp{value60 / 1e9:.1f} bn/day < {MIN_VALUE60 / 1e9:g} bn")
    mcap = info.get("marketCap") or 0
    if mcap < MIN_MCAP:
        fails.append(f"market cap Rp{mcap / 1e12:.1f} T < {MIN_MCAP / 1e12:g} T")
    roe = info.get("returnOnEquity")
    if roe is None or roe < MIN_ROE:
        fails.append(f"ROE {'n/a' if roe is None else f'{roe * 100:.0f}%'} < {MIN_ROE * 100:.0f}%")
    if not bank:
        fcf = [fin.get("fcf", {})[y] for y in sorted(fin.get("fcf", {}), reverse=True)[:4]]
        if sum(v > 0 for v in fcf) < 3:
            fails.append(f"free cash flow positive in {sum(v > 0 for v in fcf)} of {len(fcf)} years (need 3 of 4)")
        nd = val.get("nd_ebitda")
        if nd is not None and nd > MAX_ND_EBITDA:
            fails.append(f"net debt/EBITDA {nd:.1f}× > {MAX_ND_EBITDA:g}×")
    if not val.get("fair"):
        fails.append("no fair value (" + "; ".join(val.get("notes") or ["insufficient data"]) + ")")
    return fails


def rank(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda r: (bool(r["fails"]), r.get("discount_pct") if r.get("discount_pct") is not None
                                       else 1e9))


def des_codes() -> list[str]:
    return [ln.strip() for ln in DES_CODES.read_text().splitlines() if ln.strip() and not ln.startswith("#")]


def run() -> dict:
    if not _running.acquire(blocking=False):
        return {"error": "a screen is already running"}
    try:
        codes = [c for c in des_codes() if c not in shariah.BLOCKLIST]
        hist = data.history_many(codes, period="3mo")
        value60 = {t: float((df["close"] * df["volume"]).tail(60).mean()) for t, df in hist.items()}
        liquid = sorted((t for t, v in value60.items() if v >= MIN_VALUE60), key=lambda t: -value60[t])
        uni, model, watched = shariah.universe(), set(shariah.targets()), set(watchlist())
        rows = []
        for t in liquid:
            info, fin, val = data.fundamentals(t), data.financials(t), valuation.value(t)
            bank = "bank" in str(info.get("industry") or "").lower() or shariah.sector_of(t) == "Financials"
            rows.append({
                "ticker": t, "name": info.get("longName") or (uni[t].name if t in uni else ""),
                "sector": info.get("sector") or shariah.sector_of(t), "market_cap": info.get("marketCap"),
                "value60": value60[t], "roe": info.get("returnOnEquity"), "pe": val.get("pe_now"),
                "nd_ebitda": val.get("nd_ebitda"), "dividend_yield": info.get("dividendYield"), "price": val.get("price"),
                "fair": val.get("fair"), "buy_below": val.get("buy_below"), "discount_pct": val.get("discount_pct"),
                "zone": val.get("zone"), "fails": evaluate(info, fin, val, value60[t], bank),
                "status": "model" if t in model else "watchlist" if t in watched else
                          "universe" if t in uni else "new",
            })
        out = {"ran_at": now_wib().isoformat(), "des_count": len(codes), "priced": len(hist), "liquid": len(liquid),
               "passed": sum(not r["fails"] for r in rows), "rows": rank(rows),
               "thresholds": {"min_value60": MIN_VALUE60, "min_mcap": MIN_MCAP, "min_roe": MIN_ROE,
                              "max_nd_ebitda": MAX_ND_EBITDA}}
        RESULT.parent.mkdir(exist_ok=True)
        RESULT.write_text(json.dumps(out))
        from . import exits  # local import: exits imports screener
        exits.sync()  # pause / resume buys right away, not at the next daily check
        return out
    finally:
        _running.release()


def run_background() -> bool:
    if _running.locked():
        return False
    threading.Thread(target=run, daemon=True, name="screener").start()
    return True


def last() -> dict | None:
    return json.loads(RESULT.read_text()) if RESULT.exists() else None


def summary(out: dict, top: int = 10) -> str:
    passed = [r for r in out["rows"] if not r["fails"]]
    lines = [f"🔍 Shariah screen: {out['passed']} of {out['liquid']} liquid DES stocks pass "
             f"({out['des_count']} on the DES). Cheapest vs fair value:"]
    lines += [f"• {r['ticker']} {r['discount_pct']:+.0f}% vs fair, ROE {r['roe'] * 100:.0f}% [{r['status']}]"
              for r in passed[:top]]
    lines.append("Pick candidates for the 90-day watchlist on the Screener tab; nothing is bought automatically.")
    return "\n".join(lines)


def watch(ticker: str) -> str:
    """Put a screened stock on the watchlist; add it to the Shariah universe CSV if it isn't there yet."""
    t = ticker.upper()
    if t not in des_codes():
        raise ValueError(f"{t} is not on the current DES list")
    added = ""
    if t not in shariah.universe():
        info = data.fundamentals(t)
        name = str(info.get("longName") or t).replace(",", " ")
        sector = str(info.get("sector") or "Unknown").replace(",", " ")
        with open(shariah.UNIVERSE_CSV, "a") as f:
            f.write(f"{t},{name},{sector},1,0,1,{now_wib():%Y-%m-%d}\n")
        added = " and to the Shariah universe (des=1 from the OJK list; check jii70 by hand)"
    with session() as s:
        if s.get(WatchItem, t) is None:  # keep an existing entry's date: the 90-day clock must not restart
            s.add(WatchItem(ticker=t, note="from the Shariah screen"))
            s.commit()
    return f"{t} added to the watchlist{added}. It can be bought after the 90-day wait."
