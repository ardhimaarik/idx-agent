"""Import a Bibit "Transaction History" PDF (stocks only) and track the real portfolio. Plain parsing, no LLM.

Sections read: "Stocks - Transaction" (Buy/Sell, lot, price, net value after fees and tax), "Stocks - Exercise"
(rights, code XXXX-H → XXXX shares) and "Stocks - Cash Dividend". Each section's rows are checked against the
statement's own "Total" line. The account holder's name and SID are never stored, nor is the PDF itself.
Read-only tracking: nothing here places orders. The status column applies the plan's own rules (DES exit per the
deck; screener failures per exits.py) and is information, not advice.
"""

from __future__ import annotations

import hashlib
import io
import re
from collections import Counter, defaultdict
from datetime import date, datetime

import pandas as pd
from sqlmodel import select

from .config import get_settings
from .db import BibitTxn, session

STOCK_SECTIONS = ("Stocks - Transaction", "Stocks - Exercise", "Stocks - Cash Dividend")
DATE = r"(\d{2} [A-Z][a-z]{2} \d{4})"
NUM = r"([\d,]+(?:\.\d+)?|-)"
ROW = {
    "Stocks - Transaction": re.compile(rf"^{DATE} ([A-Z0-9-]+) (Buy|Sell) {NUM} {NUM} {NUM} {NUM}$"),
    "Stocks - Exercise": re.compile(rf"^{DATE} ([A-Z0-9-]+) {NUM} {NUM} {NUM}$"),
    "Stocks - Cash Dividend": re.compile(rf"^{DATE} ([A-Z0-9-]+) {NUM} {NUM} {NUM}$"),
}
TOTAL = re.compile(r"^Total (.+)$")
PERIOD = re.compile(r"Transaction History • (.+?)(?: Page \d+ of \d+)?$")


def _num(s: str) -> float | None:
    return None if s == "-" else float(s.replace(",", ""))


def _money(s: str) -> list[float]:
    return [_num(x.replace("Rp", "")) or 0.0 for x in s.split()]


def parse_lines(lines: list[str]) -> dict:
    rows, warnings, checks, period = [], [], [], ""
    section, sums, n = None, None, 0
    for raw in lines:
        line = raw.strip()
        if not period and (m := PERIOD.search(line)):
            period = m.group(1)
        if line in STOCK_SECTIONS or line.startswith(("Mutual Fund", "SBN Retail", "Stocks - ")):
            section, sums, n = (line, [0.0, 0.0], 0) if line in STOCK_SECTIONS else (None, None, 0)
            continue
        if section is None:
            continue
        if (m := TOTAL.match(line)):
            expected = _money(m.group(1))
            parsed = [round(x) for x in sums[:len(expected)]]
            tol = 1 + 0.5 * n  # rows are printed rounded; Bibit totals the unrounded values
            checks.append({"section": section, "ok": all(abs(p - e) <= tol for p, e in zip(parsed, expected)),
                           "expected": [round(x) for x in expected], "parsed": parsed})
            section = None
            continue
        m = ROW[section].match(line)
        if not m:
            if re.match(DATE, line):
                warnings.append(f"{section}: could not read line {line!r}")
            continue
        n += 1
        d = datetime.strptime(m.group(1), "%d %b %Y").date()
        ticker = m.group(2).removesuffix("-H")  # rights (HMETD) code → the underlying stock
        if section == "Stocks - Transaction":
            side, lot, price, buy, sell = m.group(3), _num(m.group(4)), _num(m.group(5)), _num(m.group(6)), _num(m.group(7))
            value = buy if side == "Buy" else sell
            if lot is None or price is None or value is None:
                warnings.append(f"{section}: missing value in {line!r}")
                continue
            sums[0 if side == "Buy" else 1] += value
            if lot != int(lot):  # lot/price don't match a real trade; counted in the Total check but not in holdings
                warnings.append(f"{d} {ticker}: fractional lot {lot:g} at Rp{price:g} (Rp{value:,.0f}) left out; check this row")
                continue
            rows.append({"date": d, "ticker": ticker, "kind": side.upper(), "shares": lot * 100, "price": price,
                         "value": value})
        elif section == "Stocks - Exercise":
            shares, price, value = _num(m.group(3)), _num(m.group(4)), _num(m.group(5))
            sums[0] += value
            rows.append({"date": d, "ticker": ticker, "kind": "EXERCISE", "shares": shares, "price": price, "value": value})
        else:
            lot, per_share, value = _num(m.group(3)), _num(m.group(4)), _num(m.group(5))
            sums[0] += value
            rows.append({"date": d, "ticker": ticker, "kind": "DIVIDEND", "shares": lot * 100, "price": per_share,
                         "value": value})
    return {"rows": rows, "checks": checks, "warnings": warnings, "period": period}


def parse_pdf(data: bytes) -> dict:
    import pdfplumber
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        lines = [ln for page in pdf.pages for ln in (page.extract_text() or "").splitlines()]
    out = parse_lines(lines)
    if not out["checks"] and not out["rows"]:
        out["warnings"].append("No stock sections found. Is this a Bibit Transaction History PDF?")
    return out


def _uid(r: dict, n: int) -> str:
    key = f"{r['date']}|{r['ticker']}|{r['kind']}|{r['shares']:g}|{r['price']:g}|{r['value']:.2f}|{n}"
    return hashlib.sha1(key.encode()).hexdigest()


def store(rows: list[dict]) -> dict:
    """Save parsed rows; identical rows already stored are skipped (the nth identical row keeps its own key)."""
    seen = Counter()
    imported = skipped = 0
    with session() as s:
        existing = set(s.exec(select(BibitTxn.uid)).all())
        for r in rows:
            k = (r["date"], r["ticker"], r["kind"], r["shares"], r["price"], r["value"])
            seen[k] += 1
            uid = _uid(r, seen[k])
            if uid in existing:
                skipped += 1
                continue
            s.add(BibitTxn(uid=uid, **r))
            existing.add(uid)
            imported += 1
        s.commit()
    return {"imported": imported, "skipped": skipped}


def transactions() -> list[dict]:
    with session() as s:
        rows = s.exec(select(BibitTxn).order_by(BibitTxn.date, BibitTxn.id)).all()
    return [{k: getattr(r, k) for k in ("date", "ticker", "kind", "shares", "price", "value")} for r in rows]


def clear() -> int:
    with session() as s:
        rows = s.exec(select(BibitTxn)).all()
        for r in rows:
            s.delete(r)
        s.commit()
    return len(rows)


def normalize(rows: list[dict]) -> tuple[list[dict], list[str]]:
    """Cap each sell at the shares the statements show as held. A sell of shares bought before the first statement
    has no known cost, so that part is left out of P/L and the IHSG comparison (and reported)."""
    held, out, warns = defaultdict(float), [], []
    for r in sorted(rows, key=lambda x: x["date"]):
        r = dict(r)
        if r["kind"] in ("BUY", "EXERCISE"):
            held[r["ticker"]] += r["shares"]
        elif r["kind"] == "SELL":
            have = held[r["ticker"]]
            if r["shares"] > have + 0.5:
                warns.append(f"{r['date']} {r['ticker']}: sold {r['shares']:,.0f} shares but the statements show "
                             f"{have:,.0f} bought; the other {r['shares'] - have:,.0f} were bought before the first "
                             "imported statement and are left out")
                r["value"] = r["value"] * have / r["shares"] if r["shares"] else 0.0
                r["shares"] = have
            held[r["ticker"]] -= r["shares"]
            if r["shares"] <= 0.5:
                continue
        out.append(r)
    return out, warns


def shares_held(rows: list[dict]) -> dict[str, float]:
    held = defaultdict(float)
    for r in rows:
        if r["kind"] != "DIVIDEND":
            held[r["ticker"]] += -r["shares"] if r["kind"] == "SELL" else r["shares"]
    return held


def positions(rows: list[dict], prices: dict[str, float]) -> dict:
    """Average-cost book (as Indonesian brokers report it): open positions, closed ones, realized P/L, dividends."""
    book = defaultdict(lambda: {"shares": 0.0, "cost": 0.0, "realized": 0.0, "dividends": 0.0, "bought": 0.0,
                                "first": None, "last": None})
    for r in sorted(rows, key=lambda x: x["date"]):
        b = book[r["ticker"]]
        b["first"] = b["first"] or r["date"]
        b["last"] = r["date"]
        if r["kind"] in ("BUY", "EXERCISE"):
            b["shares"] += r["shares"]
            b["cost"] += r["value"]
            b["bought"] += r["value"]
        elif r["kind"] == "SELL":
            avg = b["cost"] / b["shares"] if b["shares"] else 0.0
            sold = min(r["shares"], b["shares"])
            b["realized"] += r["value"] - avg * sold
            b["cost"] -= avg * sold
            b["shares"] -= sold
        else:
            b["dividends"] += r["value"]
    out, closed = {}, {}
    for t, b in book.items():
        b = dict(b, ticker=t)
        if b["shares"] > 0.5:
            px = prices.get(t)
            b["avg_price"] = b["cost"] / b["shares"]
            b["price"] = px
            b["market_value"] = px * b["shares"] if px else None
            b["unrealized"] = b["market_value"] - b["cost"] if px else None
            out[t] = b
        else:
            closed[t] = b
    mv = sum(b["market_value"] or 0 for b in out.values())
    totals = {"market_value": mv, "cost": sum(b["cost"] for b in out.values()),
              "unrealized": sum(b["unrealized"] or 0 for b in out.values()),
              "realized": sum(b["realized"] for b in book.values()),
              "dividends": sum(b["dividends"] for b in book.values()),
              "bought": sum(b["bought"] for b in book.values())}
    for b in out.values():
        b["weight_pct"] = (b["market_value"] or 0) / mv * 100 if mv else 0.0
    return {"open": out, "closed": closed, "totals": totals}


def flows(rows: list[dict]) -> list[tuple[datetime, float]]:
    """Money into the stock account (buys, exercises) and out of it (sells). Dividends stay in the value."""
    return [(datetime.combine(r["date"], datetime.min.time()), r["value"] if r["kind"] in ("BUY", "EXERCISE") else -r["value"])
            for r in rows if r["kind"] != "DIVIDEND"]


def month_end_values(rows: list[dict], close: dict[str, pd.Series], until: date,
                     start: date | None = None) -> list[tuple[pd.Timestamp, float, None]]:
    """(month end, holdings at that day's close + dividends received so far, None) for performance.compare."""
    if not rows:
        return []
    first = start or min(r["date"] for r in rows)
    out = []
    for me in pd.date_range(pd.Timestamp(first), pd.Timestamp(until), freq="ME"):
        held, divs = defaultdict(float), 0.0
        for r in rows:
            if r["date"] > me.date():
                continue
            if r["kind"] in ("BUY", "EXERCISE"):
                held[r["ticker"]] += r["shares"]
            elif r["kind"] == "SELL":
                held[r["ticker"]] -= r["shares"]
            else:
                divs += r["value"]
        value = divs
        for t, sh in held.items():
            s = close.get(t)
            s = s[s.index <= me] if s is not None else None
            if sh > 0.5 and s is not None and len(s):
                value += sh * float(s.iloc[-1])
        out.append((me, value, None))
    return out


ACTIONS = {
    "des_exit": "Off the DES list: the deck says exit within 30 days, orderly",
    "exit_tranche": "Failed two half-yearly screens and is at/above fair value: a 1/3 exit tranche fits your rule",
    "exit_wait": "Failed two half-yearly screens but is below fair value: no new buys; your rule waits for fair value",
    "exit_watch": "Fails the latest screener, or was replaced by a much better score: no new buys. Selling is only considered if the next screen fails too",
    "overweight": "Over 15% of your stocks: no new buys, let new money dilute it",
    "pause": "Above fair value: pause new buys, keep holding",
    "keep": "In your plan and passes the screener",
    "not_in_plan": "Passes the screener but is is not in the plan: hold, no new buys",
}


def status(*, des: bool, screen: str, confirmed: bool, in_model: bool, zone: str | None, weight_pct: float) -> dict:
    """screen: pass | fail | not liquid | replaced (in the plan) | unknown (no screen yet).
    confirmed: failed two half-yearly screens."""
    if not des:
        a = "des_exit"
    elif screen in ("fail", "not liquid", "replaced"):
        a = "exit_watch" if not confirmed else "exit_tranche" if zone == "above fair" else "exit_wait"
    elif not in_model:
        a = "not_in_plan"
    elif weight_pct > get_settings().max_position_pct:
        a = "overweight"
    else:
        a = "pause" if zone == "above fair" else "keep"
    return {"action": a, "text": ACTIONS[a]}


def summary() -> dict:
    from . import data, exits, performance, screener, shariah, valuation
    from .universe import BENCHMARK
    rows, warnings = normalize(transactions())
    if not rows:
        return {"empty": True}
    years = sorted({r["date"].year for r in rows})
    missing = [y for y in range(years[0], years[-1] + 1) if y not in years]
    if missing:
        warnings.insert(0, f"No transactions for {', '.join(map(str, missing))}: import that year's statement, "
                           "or positions and returns are incomplete")
    tickers = sorted({r["ticker"] for r in rows})
    hist = data.history_many(tickers, period="5y")
    close = {t: df["close"] for t, df in hist.items()}
    prices = {t: float(c.iloc[-1]) for t, c in close.items() if len(c)}
    pos = positions(rows, prices)
    ihsg_df = data.history(BENCHMARK, period="5y")
    ihsg = ihsg_df["close"] if ihsg_df is not None and len(ihsg_df) else pd.Series(dtype=float)
    today = date.today()
    value_now = pos["totals"]["market_value"] + pos["totals"]["dividends"]
    vs = performance.compare(flows(rows), ihsg, value_now, pd.Timestamp(today),
                             month_end_values(rows, close, until=today))
    try:
        des = None if shariah.any_allowed() else set(screener.des_codes())  # leaving the DES only matters if you follow it
    except OSError:
        des = None
    screen = screener.last()
    exits.sync()
    failing = exits.watched()
    screened = {r["ticker"]: r for r in (screen or {}).get("rows", [])}
    targets = shariah.targets()
    total_target = sum(t.target_pct for t in targets.values()) or 1
    for t, b in pos["open"].items():
        val = valuation.value(t)
        sr = screened.get(t)
        scr = "unknown" if screen is None else ("pass" if sr and not sr["fails"] else "fail" if sr else "not liquid")
        if scr == "pass" and t in failing:
            scr = "replaced"
        b.update(zone=val.get("zone"), fair=val.get("fair"), in_model=t in targets,
                 des=None if des is None else t in des, screen=scr, screen_fails=[failing[t].reasons] if scr == "replaced" else sr["fails"] if sr else [],
                 target_pct=targets[t].target_pct / total_target * 100 if t in targets else 0.0)
        b["status"] = status(des=b["des"] is not False, screen=scr, in_model=b["in_model"], zone=b["zone"],
                             weight_pct=b["weight_pct"], confirmed=screen is not None and t in failing and exits.confirmed(
                                 failing[t], datetime.fromisoformat(screen["ran_at"])))
    plan = [{"ticker": t, "target_pct": x.target_pct / total_target * 100,
             "held_pct": pos["open"][t]["weight_pct"] if t in pos["open"] else 0.0} for t, x in targets.items()]
    return {"empty": False, "first": str(rows[0]["date"]), "last": str(rows[-1]["date"]), "count": len(rows),
            "positions": sorted(pos["open"].values(), key=lambda b: -(b["market_value"] or 0)),
            "closed": sorted(pos["closed"].values(), key=lambda b: str(b["last"]), reverse=True),
            "totals": pos["totals"], "vs_ihsg": vs, "plan": sorted(plan, key=lambda p: -p["target_pct"]),
            "screen_ran_at": (screen or {}).get("ran_at"), "warnings": warnings,
            "years": years, "missing_years": missing}
