"""Long-term screener: which stocks are good enough for the plan?

Every IDX stock is screened and saved; the plan and every page see only DES stocks unless the user answered that
non-Shariah is fine (_view). So changing that answer needs no new download.

Stage 1 (fast, one batch download): every stock with ≥ MIN_VALUE60 average daily traded value.
Stage 2 (slow, ~3 s per stock): fundamentals + the valuation model, then these filters:
  - market cap ≥ MIN_MCAP;  ROE ≥ MIN_ROE (4-year average and latest, combined);  a fair value;
  - non-banks: free cash flow positive in ≥ 3 of the last 4 years; net debt/EBITDA ≤ MAX_ND_EBITDA
    (stricter than the 4× DEBT exit trigger).
Passing stocks get a weighted score and the best ones become the plan (picker.py). Orders still need approval.
Runs twice a year after the DES update (June, December) or on demand.
"""

from __future__ import annotations

import json
import threading

from . import data, picker, shariah, valuation
from .config import BASE_DIR, get_settings
from .db import WatchItem, add_alert, now_wib, session, watchlist

MIN_VALUE60 = 5e9  # Rp/day
MIN_MCAP = 5e12  # Rp
MIN_ROE = 0.10
MIN_LISTED = 500  # fewer means Yahoo returned only part of the exchange
MAX_ND_EBITDA = 3.0
DES_CODES = BASE_DIR / "plan" / "des_codes.txt"
RESULT = BASE_DIR / "data" / "screen.json"
_running = threading.Lock()


def roe_average(fin: dict) -> float | None:
    """Mean of net income / equity over the last 4 fiscal years (needs at least 2)."""
    ni, eq = fin.get("net_income", {}), fin.get("equity", {})
    years = sorted((y for y in ni if eq.get(y, 0) > 0), reverse=True)[:4]
    return sum(ni[y] / eq[y] for y in years) / len(years) if len(years) >= 2 else None


def roe_combined(now: float | None, avg: float | None) -> float | None:
    """70% average, 30% latest ROE; one of them alone if the other is missing."""
    if now is None or avg is None:
        return now if avg is None else avg
    return 0.7 * avg + 0.3 * now


def evaluate(info: dict, fin: dict, val: dict, value60: float, bank: bool) -> list[str]:
    """Reasons the stock fails the long-term screen ([] = passes)."""
    fails = []
    if value60 < MIN_VALUE60:
        fails.append(f"traded value Rp{value60 / 1e9:.1f} bn/day < {MIN_VALUE60 / 1e9:g} bn")
    mcap = info.get("marketCap") or 0
    if mcap < MIN_MCAP:
        fails.append(f"market cap Rp{mcap / 1e12:.1f} T < {MIN_MCAP / 1e12:g} T")
    roe = roe_combined(info.get("returnOnEquity"), roe_average(fin))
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


# evaluate()'s reasons, grouped into the stages the wizard explains. A stock stops at the first stage it fails.
STAGES = (("liquid", ("traded value",)), ("business", ("market cap", "ROE")),
          ("audit", ("free cash flow", "net debt/EBITDA")), ("value", ("no fair value",)))


def funnel(rows: list[dict]) -> dict:
    """How many screened stocks are left after each stage, who stopped where, and today's price zones of the rest."""
    left, stages = rows, []
    for name, prefixes in STAGES:
        stopped = [r["ticker"] for r in left if any(f.startswith(prefixes) for f in r["fails"])]
        left = [r for r in left if r["ticker"] not in stopped]
        stages.append({"id": name, "left": len(left), "stopped": stopped})
    return {"stages": stages, "zones": {z: sum(r["zone"] == z for r in left) for z in ("buy", "fair", "above fair")}}


def rank(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda r: (bool(r["fails"]), -r["final"]))


def des_codes() -> list[str]:
    return [ln.strip() for ln in DES_CODES.read_text().splitlines() if ln.strip() and not ln.startswith("#")]


def run(fresh: bool = False) -> dict:
    """fresh: choose the plan from scratch, for when the kind of stocks allowed has changed."""
    if not _running.acquire(blocking=False):
        return {"error": "a screen is already running"}
    try:
        codes = [c for c in des_codes() if c not in shariah.BLOCKLIST]
        des, pool = set(codes), "des"
        try:
            listed = data.listed()
            if len(listed) < MIN_LISTED:
                raise ValueError(f"only {len(listed)} stocks listed")
            codes, pool = sorted(des | set(listed)), "any"
        except Exception as e:  # noqa: BLE001 - any Yahoo failure: a Shariah-only screen is better than none
            add_alert(f"Could not get the list of non-Shariah stocks from Yahoo ({e}): screened the DES only.", "warn")
        hist = data.history_many(codes, period="3mo")
        value60 = {t: float((df["close"] * df["volume"]).tail(60).mean()) for t, df in hist.items()}
        liquid = sorted((t for t, v in value60.items() if v >= MIN_VALUE60), key=lambda t: -value60[t])
        uni = shariah.universe()
        infos = {t: data.fundamentals(t) for t in liquid}
        if sum(bool(i.get("marketCap")) for i in infos.values()) < len(liquid) / 2:
            msg = "Yahoo returned no company data for most stocks (too many requests?): kept the previous screen. Try again later."
            add_alert(msg, "warn")
            return {"error": msg}
        if pool == "any":  # before valuing them: banks are valued differently
            shariah.save_others({t: {"name": infos[t].get("longName") or t, "sector": infos[t].get("sector") or "Unknown"}
                                 for t in liquid if t not in des})
        rows = []
        for t in liquid:
            info, fin, val = infos[t], data.financials(t), valuation.value(t)
            debt, mcap = fin.get("total_debt") or {}, info.get("marketCap")
            bank = "bank" in str(info.get("industry") or "").lower() or shariah.sector_of(t) == "Financials"
            row = {
                "ticker": t, "des": t in des, "name": info.get("longName") or (uni[t].name if t in uni else ""),
                "sector": info.get("sector") or shariah.sector_of(t),
                "industry": info.get("industry"), "bank": bank, "roe_avg": roe_average(fin),
                "eps_growth": valuation.eps_cagr(fin.get("eps", {})), "market_cap": info.get("marketCap"),
                "value60": value60[t], "roe": info.get("returnOnEquity"), "pe": val.get("pe_now"),
                "debt_mcap": debt[max(debt)] / mcap if debt and mcap else None,
                "nd_ebitda": val.get("nd_ebitda"), "dividend_yield": info.get("dividendYield"), "price": val.get("price"),
                "fair": val.get("fair"), "buy_below": val.get("buy_below"), "discount_pct": val.get("discount_pct"),
                "zone": val.get("zone"), "fails": evaluate(info, fin, val, value60[t], bank),
            }
            row["points"] = picker.points(info, fin, val, bank, row["roe_avg"], row["eps_growth"])
            rows.append(row)
        out = {"ran_at": now_wib().isoformat(), "des_count": len(des), "pool": pool, "listed": len(codes), "priced": len(hist), "liquid": len(liquid),
               "passed": sum(not r["fails"] for r in rows), "rows": rows, "criteria": list(picker.SCALES),
               "thresholds": {"min_value60": MIN_VALUE60, "min_mcap": MIN_MCAP, "min_roe": MIN_ROE,
                              "max_nd_ebitda": MAX_ND_EBITDA}}
        return _finish(out, fresh)
    finally:
        _running.release()


def _view(full: dict) -> dict:
    """The part of a screen the user allows. Same row objects, so scoring the view scores the saved rows."""
    rows = full["rows"] if shariah.any_allowed() else [r for r in full["rows"] if r.get("des", True)]
    return full | {"rows": rows, "pool": full.get("pool", "des") if shariah.any_allowed() else "des",
                   "liquid": len(rows), "passed": sum(not r["fails"] for r in rows)}


def _finish(full: dict, fresh: bool = False) -> dict:
    """Score, rank, rebuild the plan, save, and update which stocks may be bought."""
    from . import bibit, exits  # local import: both import screener
    out = _view(full)
    owned = {t for t, sh in bibit.shares_held(bibit.transactions()).items() if sh > 0.5}
    picker.score_rows(out["rows"], owned, picker.config())
    answers, monthly = picker.investor(), get_settings().monthly_contribution
    for r in out["rows"]:
        r["skips"] = picker.skips(r, answers, monthly)
    out["rows"] = rank(out["rows"])
    uni, watched = shariah.universe(), set(watchlist())
    if picker.rebuild(out, owned, fresh):
        for r in out["rows"]:
            if r["ticker"] in shariah.targets() and r["ticker"] not in uni and r.get("des", True):  # from the DES list, so eligible
                shariah.add_to_universe(r["ticker"], r["name"] or r["ticker"], r["sector"], f"{now_wib():%Y-%m-%d}")
    for r in out["rows"]:
        r["status"] = "plan" if r["ticker"] in shariah.targets() else "watchlist" if r["ticker"] in watched else ""
    RESULT.parent.mkdir(exist_ok=True)
    full["rows"] = out["rows"] + [r for r in full["rows"] if r not in out["rows"]]  # best first; the hidden ones last
    RESULT.write_text(json.dumps(full))
    exits.sync()
    return out


def rescore(fresh: bool = False) -> None:
    """Rank the last screen again after the weights or the Bibit portfolio changed. No download."""
    if not _running.acquire(blocking=False):
        return  # a running screen reads the new settings when it finishes
    try:
        full = _saved()
        if full:
            _finish(full, fresh)
    finally:
        _running.release()


def missing_pool() -> bool:
    """The user allows non-Shariah stocks, but the last screen didn't look at them."""
    full = _saved()
    return bool(full) and shariah.any_allowed() and full.get("pool") != "any"


def run_background(fresh: bool = False) -> bool:
    if _running.locked():
        return False
    threading.Thread(target=run, args=(fresh,), daemon=True, name="screener").start()
    return True


def _saved() -> dict | None:
    """The latest screen of every stock; None if there is none, or it predates the current criteria (then a new screen is needed)."""
    out = json.loads(RESULT.read_text()) if RESULT.exists() else {}
    return out if out.get("criteria") == list(picker.SCALES) else None


def last() -> dict | None:
    """The latest result, without the stocks the user doesn't allow."""
    full = _saved()
    return _view(full) if full else None


def summary(out: dict, top: int = 5) -> str:
    passed = [r for r in out["rows"] if not r["fails"]]
    kind = "liquid stocks (non-Shariah included)" if out["pool"] == "any" else "liquid DES stocks"
    lines = [f"🔍 Screen: {out['passed']} of {out['liquid']} {kind} pass."]
    p = shariah.plan()
    lines.append(f"Plan ({len(p.get('stocks', []))} stocks, score out of 100): "
                 + ", ".join(f"{x['ticker']} {x['final']:.0f}" for x in p.get("stocks", [])))
    if p.get("added") or p.get("removed"):
        lines.append(f"In: {', '.join(p['added']) or 'none'} · Out: {', '.join(p['removed']) or 'none'}")
    others = [r for r in passed if r["ticker"] not in shariah.targets()][:top]
    lines.append("Best outside the plan: " + ", ".join(f"{r['ticker']} {r['final']:.0f}" for r in others))
    lines.append("Nothing is bought until the monthly DCA proposes it and you approve.")
    return "\n".join(lines)


def watch(ticker: str) -> str:
    """Put a screened stock on the watchlist; add it to the Shariah universe CSV if it isn't there yet."""
    t = ticker.upper()
    outside = t not in des_codes() and shariah.is_eligible(t)[0]  # allowed by the "non-Shariah is fine" answer
    if t not in des_codes() and not outside:
        raise ValueError(f"{t} is not on the current DES list")
    added = ""
    if t not in shariah.universe() and not outside:
        info = data.fundamentals(t)
        shariah.add_to_universe(t, str(info.get("longName") or t), str(info.get("sector") or "Unknown"),
                                f"{now_wib():%Y-%m-%d}")
        added = " and to the Shariah universe (des=1 from the OJK list; check jii70 by hand)"
    with session() as s:
        if s.get(WatchItem, t) is None:  # keep an existing entry's date: the 90-day clock must not restart
            s.add(WatchItem(ticker=t, note="from the Shariah screen"))
            s.commit()
    return f"{t} added to the watchlist{added}. It can be bought after the 90-day wait."
