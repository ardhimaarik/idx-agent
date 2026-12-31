"""Fair value, buy zones and the deck's two quantitative exit triggers.

Model (from the strategy deck):
  - relative: median PER over ~5 years (year-end close ÷ that year's EPS) × trailing EPS; cyclical
    stocks use average EPS over the years instead (earnings swing with the cycle); no relative value when
    the median PER is above MAX_USABLE_PE (earnings too small to mean anything);
  - DCF: 10 years, WACC 11% (deck 10–12%), terminal growth 4%; base FCF = average of the last 3 years;
    growth = EPS CAGR clamped to 0–10% for years 1–5, fading linearly to 4% by year 10; equity value is
    scaled to the owners' share of profit (net income ÷ (net income + minority interests));
  - fair value = the lower of the two (conservative; calibrated 2026-12-31 against analyst targets);
  - buy zone: ≤85% of fair value, ≤70% for cyclical sectors (shariah.CYCLICAL_SECTORS);
  - OVERVALUATION trigger: PER > 2× its 5-year average;
  - DEBT trigger: net debt / EBITDA > 4× and interest cover (EBIT / interest) < 3×.
Banks (sector Financials) get no DCF or debt ratios: those don't describe a bank.
Triggers only flag and alert; selling stays a human decision (cooling-off, journal).
"""

from __future__ import annotations

import statistics

from . import data, shariah

WACC, TERMINAL, YEARS = 0.11, 0.04, 10
MAX_USABLE_PE = 40
BUY_ZONE = {"core": 0.85, "cyclical": 0.70}


def eps_cagr(eps: dict[int, float]) -> float | None:
    ys = sorted(y for y, v in eps.items() if v > 0)
    if len(ys) < 2:
        return None
    first, last = eps[ys[0]], eps[ys[-1]]
    return (last / first) ** (1 / (ys[-1] - ys[0])) - 1


def dcf_per_share(fcf: float, growth: float, net_debt: float, shares: float,
                  wacc: float = WACC, terminal: float = TERMINAL, years: int = YEARS) -> float | None:
    if fcf <= 0 or shares <= 0:
        return None
    pv, f = 0.0, fcf
    for n in range(1, years + 1):
        g = growth if n <= 5 else growth + (terminal - growth) * (n - 5) / (years - 5)
        f *= 1 + g
        pv += f / (1 + wacc) ** n
    pv += f * (1 + terminal) / (wacc - terminal) / (1 + wacc) ** years
    return (pv - net_debt) / shares


def pe_history(eps: dict[int, float], year_end_close: dict[int, float]) -> dict[int, float]:
    return {y: year_end_close[y] / e for y, e in eps.items() if e > 0 and y in year_end_close}


def value(ticker: str) -> dict:
    """Cached 6h: statements change quarterly and the 10-year price history is slow to fetch."""
    return data._cached(f"val:{ticker.upper()}:{shariah.sector_of(ticker)}", 6 * 3600, lambda: _value(ticker),
                        ok=lambda out: "eps_ttm" in out)  # False: no statements, maybe only for now


def _value(ticker: str) -> dict:
    t = ticker.upper()
    fin = data.financials(t)
    q = data.quote(t)
    out: dict = {"ticker": t, "price": q.price if q else None, "triggers": [], "notes": []}
    if not fin or not fin.get("eps"):
        out["notes"].append("no financial statements from Yahoo Finance")
        return out
    bank = shariah.sector_of(t) == "Financials"
    # by the kind of business, never by plan membership: a stock must not get a better value for being picked
    bucket = "cyclical" if shariah.is_cyclical(t) else "core"

    hist = data.history(t, period="10y")
    closes = {}
    if hist is not None and len(hist):
        for y, c in hist["close"].groupby(hist.index.year).last().items():
            closes[int(y)] = float(c)
    pes = pe_history(fin["eps"], closes)
    pe_avg = sum(pes.values()) / len(pes) if pes else None
    pe_med = statistics.median(pes.values()) if pes else None
    eps_ttm = fin.get("eps_ttm") or fin["eps"][max(fin["eps"])]
    pe_now = out["price"] / eps_ttm if out["price"] and eps_ttm and eps_ttm > 0 else None
    eps_rel = statistics.mean(fin["eps"].values()) if bucket == "cyclical" else eps_ttm
    out.update(eps_ttm=eps_ttm, pe_now=pe_now, pe_avg5=pe_avg, pe_median=pe_med, pe_years=len(pes), relative_fair=None)
    if pe_med and pe_med > MAX_USABLE_PE:
        out["notes"].append(f"median PER {pe_med:.0f}× (earnings near zero): no PER-based value")
    elif pe_med and eps_rel and eps_rel > 0:
        out["relative_fair"] = pe_med * eps_rel
    if pe_now and pe_avg and pe_now > 2 * pe_avg:
        out["triggers"].append("OVERVALUATION")
        out["notes"].append(f"PER {pe_now:.1f}× is more than 2× its {len(pes)}-year average {pe_avg:.1f}×")

    out["dcf_fair"] = None
    if not bank:
        years = sorted(fin["fcf"], reverse=True)[:3]
        fcf = sum(fin["fcf"][y] for y in years) / len(years) if years else 0.0
        g = min(max(eps_cagr(fin["eps"]) or 0.0, 0.0), 0.10)
        nd = fin["net_debt"].get(max(fin["net_debt"]), 0.0) if fin["net_debt"] else \
            (fin["total_debt"].get(max(fin["total_debt"]), 0.0) - fin["cash"].get(max(fin["cash"]), 0.0)
             if fin["total_debt"] and fin["cash"] else 0.0)
        shares = fin.get("shares_out") or (fin["shares"][max(fin["shares"])] if fin["shares"] else 0)
        y = max(fin.get("net_income") or {0: 0})
        ni, mi = fin.get("net_income", {}).get(y, 0.0), abs(fin.get("minority_ni", {}).get(y, 0.0))
        owner = min(max(ni / (ni + mi), 0.3), 1.0) if ni > 0 else 1.0
        dcf = dcf_per_share(fcf, g, nd, shares or 0)
        out.update(growth=g, fcf_base=fcf, net_debt=nd, owner_share=owner, dcf_fair=dcf * owner if dcf else None)
        if out["dcf_fair"] is None:
            out["notes"].append("DCF not possible (negative free cash flow or no share count)")
        y = max(fin["ebitda"]) if fin["ebitda"] else None
        ebitda = fin["ebitda"].get(y) if y else None
        interest = abs(fin["interest"].get(y, 0.0)) if y else 0.0
        out["nd_ebitda"] = nd / ebitda if ebitda and ebitda > 0 else None
        out["interest_cover"] = fin["ebit"].get(y, 0.0) / interest if y and interest else None
        if out["nd_ebitda"] and out["nd_ebitda"] > 4 and out["interest_cover"] is not None \
                and out["interest_cover"] < 3:
            out["triggers"].append("DEBT")
            out["notes"].append(f"net debt/EBITDA {out['nd_ebitda']:.1f}× with interest cover "
                                f"{out['interest_cover']:.1f}×")
    else:
        out["notes"].append("bank: DCF and debt ratios not used; fair value from PER history")

    fair = min((x for x in (out["dcf_fair"], out["relative_fair"]) if x and x > 0), default=None)
    out["fair"] = fair
    out["buy_below"] = fair * BUY_ZONE[bucket] if fair else None
    out["discount_pct"] = (out["price"] / fair - 1) * 100 if fair and out["price"] else None
    out["zone"] = (None if not fair or not out["price"] else "buy" if out["price"] <= out["buy_below"]
                   else "fair" if out["price"] <= fair else "above fair")
    out["bucket"] = bucket
    return out
