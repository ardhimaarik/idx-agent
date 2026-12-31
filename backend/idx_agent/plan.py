"""Plan view + rule checks for the Shariah DCA profile.

- summary(): buckets / holdings / sectors vs targets, reserve status, DCA status.
- run_checks(): pre-committed exit triggers that can be evaluated from data we have:
    * DES exit  -> SELL proposal (sell within 30 days, no re-entry for 12 months)
    * stock > 15% of NAV -> trim proposal back to 12%
    * bucket > 60% / sector > 30% -> alert (fix with new money, not by selling)
    * PER > 2x 5y average / net debt-EBITDA > 4x with interest cover < 3x -> weekly alert (valuation.py)
    * an eligible holding / model / watchlist stock at or below its buy-zone price -> alert (once per 30 days)
    * fails the screener -> no new buys; confirmed by the next screen -> staged exit proposals (exits.py)
  Other fundamental triggers (thesis broken, governance, structural change) need human judgement;
  they stay in the journal/review.
"""

from __future__ import annotations

import math
from collections import defaultdict

from sqlmodel import select

from . import broker, corporate_actions, des_sync, exits, proposals, reserve, shariah, valuation
from .config import get_settings
from .db import Account, DcaPause, now_wib, session, watchlist
from .dca import MAX_SKIPS, business_day_of_month


def summary() -> dict:
    cfg = get_settings()
    pf = broker.portfolio()
    nav = pf["equity"] or 1.0
    tgt = shariah.targets()
    uni = shariah.universe()
    held = {p["ticker"]: p for p in pf["positions"]}

    failing = exits.watched()
    with session() as s:
        skipped = {r.ticker: r.months for r in s.exec(select(DcaPause)).all() if r.months <= MAX_SKIPS}

    rows = []
    for t in sorted(set(tgt) | set(held), key=lambda x: (-(tgt[x].target_pct if x in tgt else 0), x)):
        p = held.get(t)
        target = tgt[t].target_pct if t in tgt else 0.0
        actual = p["market_value"] / nav * 100 if p else 0.0
        cost_pct = p["avg_price"] * p["shares"] / nav * 100 if p else 0.0
        ok, why = shariah.is_eligible(t)
        u = uni.get(t)
        rows.append({
            "ticker": t, "name": u.name if u else "", "sector": shariah.sector_of(t),
            "bucket": (p["bucket"] if p else None) or (tgt[t].bucket if t in tgt else "value"),
            "target_pct": target, "actual_pct": actual, "drift_pp": actual - target, "cost_pct": cost_pct,
            "lots": p["lots"] if p else 0, "price": p["price"] if p else None,
            "market_value": p["market_value"] if p else 0.0, "unrealized_pct": p["unrealized_pct"] if p else None,
            "eligible": ok, "eligibility_note": why, "verified": bool(u and u.verified),
            "in_model": t in tgt, "pending": len(proposals.pending(t)),
            "buy_pause": (f"fails the screener: {failing[t].reasons}" if t in failing else
                          f"above fair value: skipped by the last {skipped[t]} DCA(s)" if t in skipped else ""),
        })

    buckets = []
    bt = shariah.bucket_targets()
    for b in (*shariah.BUCKETS, "swing", "intraday", "reserve"):
        mv = pf["reserve"] if b == "reserve" else sum(p["market_value"] for p in pf["positions"] if p["bucket"] == b)
        if b in ("swing", "intraday") and not mv and not bt.get(b):
            continue
        buckets.append({"bucket": b, "label": shariah.BUCKET_LABELS[b], "target_pct": bt.get(b, 0.0),
                        "actual_pct": mv / nav * 100, "value": mv})
    buckets.append({"bucket": "cash", "label": "Cash (carry-forward)", "target_pct": 0.0,
                    "actual_pct": pf["cash"] / nav * 100, "value": pf["cash"]})

    sec = defaultdict(float)
    for p in pf["positions"]:
        sec[shariah.sector_of(p["ticker"])] += p["market_value"]
    sectors = sorted(({"sector": k, "actual_pct": v / nav * 100, "cap_pct": cfg.max_sector_pct}
                      for k, v in sec.items()), key=lambda r: -r["actual_pct"])

    st = reserve.state()
    try:
        ms = reserve.market_state()
    except Exception:  # data outage must not break the dashboard
        ms = None
    today = now_wib().date()
    with session() as s:
        last_dca = s.get(Account, 1).last_dca_month
    unverified = sum(1 for r in uni.values() if not r.verified)
    return {
        "profile": cfg.strategy_profile, "nav": pf["equity"], "cash": pf["cash"], "reserve": pf["reserve"],
        "invested": pf["invested"], "return_pct": pf["return_pct"],
        "dividends": {"total": corporate_actions.dividends_received(),
                      "this_year": corporate_actions.dividends_received(now_wib().year)},
        "holdings": rows, "buckets": buckets, "sectors": sectors,
        "counts": {"holdings": len(held), "min": 12, "max": cfg.max_holdings},
        "limits": {"max_stock_cost_pct": cfg.max_stock_cost_pct, "max_stock_mv_pct": cfg.max_position_pct,
                   "max_sector_pct": cfg.max_sector_pct, "max_bucket_pct": cfg.max_bucket_pct,
                   "sell_cooldown_days": cfg.sell_cooldown_days, "quarantine_days": cfg.quarantine_days},
        "reserve_state": {
            "balance": pf["reserve"], "pct_nav": pf["reserve"] / nav * 100, "target_pct": shariah.reserve_target_pct(),
            "floor_pct": cfg.reserve_floor_pct, "yield_pct": cfg.reserve_yield_pct,
            "episode_active": st.episode_active, "episode_start_balance": st.episode_start_balance,
            "deployed": st.deployed, "level_reached": st.level, "market": ms,
            "ladder": [{"level": k, "rule": reserve.LEVEL_TEXT[k], "cumulative_pct": reserve.LEVEL_FRACTION[k] * 100,
                        "buckets": sorted(reserve.LEVEL_BUCKETS[k])} for k in (1, 2, 3, 4)],
            "foreign_flow": "unavailable (no IDX foreign-flow feed configured)",
        },
        "dca": {"monthly_contribution": cfg.monthly_contribution, "last_month": last_dca,
                "this_month_done": last_dca == f"{today:%Y-%m}", "business_day": business_day_of_month(today),
                "window_days": cfg.dca_window_days},
        "pending_proposals": len(proposals.pending()),
        "universe": {"count": len(uni), "unverified": unverified, "file": str(shariah.UNIVERSE_CSV.name),
                     "sync": des_sync.last_status()},
        "autopilot": cfg.autopilot,
    }


def _buy_zone_tickers() -> list[str]:
    held = [p["ticker"] for p in broker.portfolio()["positions"] if p["bucket"] not in ("swing", "intraday")]
    return sorted(set(held) | set(shariah.targets()) | set(watchlist()))


def buy_zone_check() -> list[str]:
    """Alert when an eligible stock trades at or below its buy-zone price. Alerts only: DCA sizing is unchanged."""
    lines = []
    for t in _buy_zone_tickers():
        if not shariah.is_eligible(t)[0]:
            continue
        v = valuation.value(t)
        if v.get("zone") != "buy":
            continue
        rule = "85%" if v["bucket"] in ("core", "defensive") else "70%"
        if reserve._alert_once(f"🟢 {t} entered its buy zone: Rp{v['price']:,.0f} ≤ Rp{v['buy_below']:,.0f} "
                               f"({rule} of fair value Rp{v['fair']:,.0f}, {v['discount_pct']:+.0f}%). "
                               "Check the thesis still holds before adding.", f"{t} entered its buy zone",
                               days=30, level="info"):
            lines.append(f"🟢 {t} in buy zone: Rp{v['price']:,.0f} ≤ Rp{v['buy_below']:,.0f} "
                         f"(fair Rp{v['fair']:,.0f})")
    return lines


def run_checks() -> str:
    cfg = get_settings()
    if not cfg.shariah:
        return "Plan checks are only used by the shariah_dca profile."
    pf = broker.portfolio()
    nav = pf["equity"] or 1.0
    lines = []
    for p in pf["positions"]:
        if p["bucket"] in ("swing", "intraday"):
            continue
        t = p["ticker"]
        ok, why = shariah.is_eligible(t)
        if not ok and not proposals.pending(t, "SELL", "DES_EXIT"):
            pr = proposals.create(kind="DES_EXIT", side="SELL", ticker=t, lots=p["lots"], est_price=p["price"],
                                  bucket=p["bucket"], trigger="DES_EXIT", batch=f"DES-{now_wib():%Y-%m}",
                                  reason=f"{why}. Deck rule: sell within 30 days; no re-entry for 12 months.")
            lines.append("🚨 " + proposals.summary_line(pr))
            continue
        w = p["market_value"] / nav * 100
        if w > cfg.max_position_pct and not proposals.pending(t, "SELL", "LIMIT_TRIM"):
            excess = p["market_value"] - nav * cfg.max_stock_cost_pct / 100
            lots = min(p["lots"], max(1, math.ceil(excess / (p["price"] * 100))))
            pr = proposals.create(kind="LIMIT_TRIM", side="SELL", ticker=t, lots=lots, est_price=p["price"],
                                  bucket=p["bucket"], trigger="LIMIT_TRIM", batch=f"TRIM-{now_wib():%Y-%m-%d}",
                                  reason=f"{t} is {w:.1f}% of NAV (> {cfg.max_position_pct:g}%); trim back to "
                                         f"{cfg.max_stock_cost_pct:g}%")
            lines.append("✂️ " + proposals.summary_line(pr))
        v = valuation.value(t)
        for trig in v["triggers"]:
            if reserve._alert_once(f"{t}: exit trigger {trig} firing ({'; '.join(v['notes'])}). Check whether the "
                                   f"thesis still holds; to sell, journal a sell intent and use trigger {trig}.",
                                   f"{t}: exit trigger {trig}"):
                lines.append(f"🔎 {t}: {trig} trigger firing, review it")
    s = summary()
    for b in s["buckets"]:
        if b["bucket"] in shariah.BUCKETS and b["actual_pct"] > cfg.max_bucket_pct:
            if reserve._alert_once(f"Bucket {b['label']} is {b['actual_pct']:.1f}% of NAV (> {cfg.max_bucket_pct:g}%). "
                                   "Direct new DCA money elsewhere.", f"Bucket {b['label']} is"):
                lines.append(f"⚖️ bucket {b['label']} {b['actual_pct']:.1f}% > {cfg.max_bucket_pct:g}%")
    for x in s["sectors"]:
        if x["actual_pct"] > cfg.max_sector_pct:
            if reserve._alert_once(f"Sector {x['sector']} is {x['actual_pct']:.1f}% of NAV (> {cfg.max_sector_pct:g}%).",
                                   f"Sector {x['sector']} is"):
                lines.append(f"⚖️ sector {x['sector']} {x['actual_pct']:.1f}% > {cfg.max_sector_pct:g}%")
    lines += exits.run()
    lines += buy_zone_check()
    n = proposals.expire_stale()
    if n:
        lines.append(f"⌛ {n} stale proposal(s) expired")
    return "\n".join(lines) if lines else "Plan checks: all holdings eligible and within limits."


def weekly_review() -> str:
    s = summary()
    top = sorted((h for h in s["holdings"] if h["in_model"]), key=lambda h: h["drift_pp"])[:3]
    ms = s["reserve_state"]["market"]
    lines = [
        "🗒 Weekly 5-minute review",
        f"NAV Rp{s['nav']:,.0f} ({s['return_pct']:+.2f}% on Rp{s['invested']:,.0f} invested)",
        f"Holdings {s['counts']['holdings']} (target 12-{s['counts']['max']}) · pending proposals {s['pending_proposals']}",
        "Most underweight: " + ", ".join(f"{h['ticker']} {h['drift_pp']:+.1f}pp" for h in top),
    ]
    if ms:
        lines.append(f"IHSG {ms['drawdown_pct']:.1f}% below ATH, {ms['vs_sma200_pct']:+.1f}% vs 200-DMA → L{ms['level']}")
    lines.append("Questions: Did any thesis break (not just the price)? Any governance/debt red flags in the news? "
                 "Anything you want to sell out of emotion? → /sellintent and wait 7 days.")
    return "\n".join(lines)
