"""Builds the plan (which stocks, what weight) from the latest screen, in two rankings. Nothing here is a fixed list.

Ranking 1, the company: each criterion gives 0-100 points between its worst and best value (SCALES), weighted into three
pillars: moat, health, valuation. Every stock that passes the screen is ranked and shown.
Ranking 2, with what you own: (100 - own_bonus)% of ranking 1, plus own_bonus points for stocks held in Bibit.
The plan is the top PLAN_SIZE of ranking 2, at equal target weights, with limits per sector and for commodities:
  - a new stock must not be above fair value and must score at least "weak" in ranking 1;
  - a plan stock stays while it passes and isn't weak, so the list doesn't change every half year ...
  - ... unless a stock outside scores at least "gap" points more: then it is replaced. A held stock that was replaced
    gets no new buys and, if the gap is still there at the next half-yearly screen, leaves in stages (exits.py).
The weights come from the tests in docs/RESEARCH.md and can be changed on the Screener page.
"""

from __future__ import annotations

import json
import statistics

from . import shariah
from .config import get_settings
from .db import Setting, add_alert, session
from .idx_rules import LOT_SIZE

PILLARS = {"moat": ("roe_avg", "margin", "roe_now", "stable", "growth"), "health": ("debt", "cash", "cover", "liquid"),
           "value": ("fair", "yield")}
# criterion -> (value that scores 0, value that scores 100)
SCALES = {
    "roe_avg": (0.05, 0.25),  # average of up to 4 years; capped, so a tiny equity base can't win on its own
    "margin": (0.0, 0.25),    # average operating margin (banks: net margin)
    "roe_now": (0.05, 0.25),  # last 12 months
    "stable": (0.5, 0.05),    # spread of the margin over the years, relative to its average
    "growth": (0.0, 0.10),    # yearly growth of profit per share
    "debt": (3.0, 0.0),       # net debt / EBITDA
    "cash": (0.5, 1.1),       # operating cash flow / net profit, all years together
    "cover": (2.0, 10.0),     # EBIT / interest
    "liquid": (0.8, 2.0),     # current assets / current liabilities
    "fair": (0.0, -50.0),     # price vs fair value, %
    "yield": (0.0, 8.0),      # dividend yield, %
}
SHARIAH = {
    "weights": {"roe_avg": 9, "margin": 6, "roe_now": 4, "stable": 3, "growth": 3,  # moat 25
                "debt": 8, "cash": 8, "cover": 5, "liquid": 4,                       # health 25
                "fair": 25, "yield": 25},                                            # valuation 50
    "own_bonus": 10,  # points for a stock you already hold
    "strong": 65,     # ranking 1 score from which a buy signal is "strong"
    "weak": 45,       # below this a stock can't be in the plan
    "gap": 15,        # an outsider must score this much more to replace a plan stock
}
ALL_STOCKS = SHARIAH | {"weights": {"roe_avg": 5, "margin": 4, "roe_now": 2, "stable": 2, "growth": 2,  # moat 15
                                    "debt": 5, "cash": 5, "cover": 3, "liquid": 2,                       # health 15
                                    "fair": 35, "yield": 35}}                                            # valuation 70
DEFAULTS = {"des": SHARIAH, "any": ALL_STOCKS}
SETTINGS = {"des": "scoring", "any": "scoring_any"}  # one set of weights for Shariah stocks only, one for all stocks
INVESTOR = "investor"  # answers to the "About you" form of the introduction
PLAN_SIZE = 12
MAX_PER_SECTOR = 2
MAX_COMMODITY = 3
CORE_ROE = 0.15
LOT_SHARE = 0.25          # one lot may cost at most this share of the monthly amount
CAUTIOUS_DEBT = 1.5       # net debt / EBITDA for someone who would sell after a 30% drop (the screen allows 3)
CAUTIOUS_COMMODITY = 1
STRICT_DEBT = 0.30         # total debt / market cap, as in AAOIFI; the DES itself allows more debt
# Yahoo's names: profits here follow a world price, so a stock can look cheap at the top of the cycle
COMMODITY_SECTORS = {"Energy", "Basic Materials"}
NOT_COMMODITY = {"Building Materials", "Specialty Chemicals"}


def pool() -> str:
    """Which set of weights is in use: "any" when the user allows non-Shariah stocks."""
    return "any" if shariah.any_allowed() else "des"


def config(which: str | None = None) -> dict:
    which = which or pool()
    with session() as s:
        row = s.get(Setting, SETTINGS[which])
    saved = json.loads(row.value) if row else {}
    return {**DEFAULTS[which], **saved}


def save_config(new: dict | None, which: str | None = None) -> dict:
    """Store new scoring settings for one kind of plan; None restores its tested defaults."""
    which = which or pool()
    if new is not None:
        w = new["weights"]
        if set(w) != set(SCALES) or min(w.values()) < 0 or sum(w.values()) <= 0:
            raise ValueError("Weights must be zero or more, for every criterion, and not all zero")
        if not 0 <= new["own_bonus"] <= 50:
            raise ValueError("The bonus for stocks you own must be 0-50 points")
        if not 0 <= new["weak"] < new["strong"] <= 100:
            raise ValueError("The weak limit must be below the strong limit (both 0-100)")
        if not 0 < new["gap"] <= 100:
            raise ValueError("The replacement gap must be 1-100 points")
    with session() as s:
        row = s.get(Setting, SETTINGS[which])
        if row:
            s.delete(row)
            s.flush()
        if new is not None:
            s.add(Setting(key=SETTINGS[which], value=json.dumps({k: new[k] for k in DEFAULTS[which]})))
        s.commit()
    return config(which)


def _latest(d: dict) -> float | None:
    return d[max(d)] if d else None


def points(info: dict, fin: dict, val: dict, bank: bool, roe_avg: float | None, eps_growth: float | None) -> dict[str, float]:
    """0-100 per criterion. Missing data scores 0.
    Banks have no health criteria: those ratios don't describe a bank."""
    rev, profit = fin.get("revenue", {}), fin.get("net_income" if bank else "ebit", {})
    margins = [profit[y] / rev[y] for y in sorted(rev, reverse=True)[:4] if y in profit and rev[y] > 0]
    mean = statistics.mean(margins) if margins else None
    ocf, ni = fin.get("op_cash", {}), fin.get("net_income", {})
    years = set(ocf) & set(ni)
    earned = sum(ni[y] for y in years)
    ebit, interest = _latest(fin.get("ebit", {})), abs(_latest(fin.get("interest", {})) or 0.0)
    assets, debts = _latest(fin.get("cur_assets", {})), _latest(fin.get("cur_debts", {}))
    raw = {"roe_avg": roe_avg, "margin": mean, "roe_now": info.get("returnOnEquity"),
           "stable": statistics.pstdev(margins) / abs(mean) if len(margins) > 1 and mean else None, "growth": eps_growth,
           "fair": val.get("discount_pct"), "yield": info.get("dividendYield")}
    if bank and not margins:  # Yahoo has no revenue for the Shariah banks: judge them without a margin
        del raw["margin"], raw["stable"]
    if not bank:
        raw |= {"debt": val.get("nd_ebitda"), "cash": sum(ocf[y] for y in years) / earned if earned > 0 else None,
                "cover": None if ebit is None else ebit / interest if interest else SCALES["cover"][1],
                "liquid": assets / debts if assets and debts else None}
    out = {}
    for k, v in raw.items():
        worst, best = SCALES[k]
        out[k] = 0.0 if v is None else round(min(max((v - worst) / (best - worst), 0.0), 1.0) * 100, 1)
    return out


def _weighted(pts: dict[str, float], weights: dict[str, float], keys) -> float | None:
    """Weighted mean over the criteria the stock has; a bank's other weights count for more."""
    total = sum(weights[k] for k in keys if k in pts)
    return round(sum(weights[k] * pts[k] for k in keys if k in pts) / total, 1) if total else None


def score_rows(rows: list[dict], owned: set[str], cfg: dict) -> None:
    """Fills in ranking 1 (score, pillars) and ranking 2 (final). Without a Bibit portfolio they are the same."""
    bonus = cfg["own_bonus"] if owned else 0
    for r in rows:
        r["score"] = _weighted(r["points"], cfg["weights"], SCALES) or 0.0
        r["pillars"] = {p: _weighted(r["points"], cfg["weights"], keys) for p, keys in PILLARS.items()}
        r["owned"] = r["ticker"] in owned
        r["final"] = round(r["score"] * (100 - bonus) / 100 + (bonus if r["owned"] else 0), 1)


def is_commodity(row: dict) -> bool:
    ind = row.get("industry")
    return ind == "Farm Products" or (row["sector"] in COMMODITY_SECTORS and ind not in NOT_COMMODITY)


def investor() -> dict | None:
    """{horizon: short|mid|long, emergency: bool, debt: bool, drop: sell|hold|buy, avoid: [sector or "commodity"],
    shariah: any|des|strict}. "any" also screens stocks outside the DES."""
    with session() as s:
        row = s.get(Setting, INVESTOR)
    return json.loads(row.value) if row else None


def save_investor(answers: dict | None) -> None:
    with session() as s:
        if answers is not None:
            s.merge(Setting(key=INVESTOR, value=json.dumps(answers)))
        elif row := s.get(Setting, INVESTOR):
            s.delete(row)
        s.commit()


def max_commodity(answers: dict | None) -> int:
    return CAUTIOUS_COMMODITY if answers and answers["drop"] == "sell" else MAX_COMMODITY


def skips(row: dict, answers: dict | None, monthly: float) -> list[str]:
    """Why a healthy stock doesn't fit this investor. It keeps its score and place in ranking 1, but can't be in the plan."""
    if not answers:
        return []
    out = []
    if monthly and (row["price"] or 0) * LOT_SIZE > monthly * LOT_SHARE:
        out.append("lot")
    if answers["drop"] == "sell" and not row["bank"] and (row["nd_ebitda"] or 0) > CAUTIOUS_DEBT:
        out.append("debt")
    if answers["shariah"] == "strict" and not row["bank"]:
        ratio = row.get("debt_mcap")
        if ratio is None or ratio > STRICT_DEBT:  # unknown can't be called compliant
            out.append("shariah")
    if row["sector"] in answers["avoid"] or ("commodity" in answers["avoid"] and is_commodity(row)):
        out.append("sector")
    return out


def _fits(row: dict, chosen: list[dict], commodities: int) -> bool:
    return (sum(c["sector"] == row["sector"] for c in chosen) < MAX_PER_SECTOR
            and not (is_commodity(row) and sum(map(is_commodity, chosen)) >= commodities))


def choose(rows: list[dict], current: list[str], cfg: dict) -> tuple[list[dict], dict[str, str]]:
    """(the plan's rows best first, {replaced ticker: its replacement}). rows need score_rows() first."""
    commodities = cfg.get("max_commodity", MAX_COMMODITY)
    passing = sorted((r for r in rows if not r["fails"] and not r.get("skips") and r["score"] >= cfg["weak"]), key=lambda r: -r["final"])
    plan = [r for r in passing if r["ticker"] in current]
    outside = [r for r in passing if r["ticker"] not in current and r["zone"] in ("buy", "fair")]
    for r in outside:
        if len(plan) < PLAN_SIZE and _fits(r, plan, commodities):
            plan.append(r)
    replaced = {}
    for r in outside:
        if r in plan:
            continue
        for old in sorted((p for p in plan if p["ticker"] in current), key=lambda p: p["final"]):
            rest = [p for p in plan if p is not old]
            if r["final"] - old["final"] >= cfg["gap"] and _fits(r, rest, commodities):
                plan = rest + [r]
                replaced[old["ticker"]] = r["ticker"]
                break
    return sorted(plan, key=lambda r: -r["final"]), replaced


def still_replaced(previous: dict[str, str], rows: list[dict], plan: list[dict], gap: float) -> dict[str, str]:
    """Earlier replacements whose score gap is still there."""
    by, now = {r["ticker"]: r for r in rows if not r["fails"]}, {p["ticker"] for p in plan}
    return {old: new for old, new in previous.items()
            if old not in now and new in now and old in by and by[new]["final"] - by[old]["final"] >= gap}


def _bucket(row: dict) -> str:
    if is_commodity(row) or shariah.is_cyclical(row["ticker"]):
        return "cyclical"
    return "core" if (row.get("roe_avg") or 0) >= CORE_ROE else "defensive"


def rebuild(screen: dict, owned: set[str], fresh: bool = False) -> dict | None:
    """Write the new plan from scored rows. fresh: choose from scratch instead of keeping the current stocks.
    Keeps the old one when too few stocks pass: that is usually a data outage."""
    rows, old = screen["rows"], shariah.plan()
    before = [s["ticker"] for s in old.get("stocks", [])]
    # the first Bibit import may reorder everything; later ones only add a month of transactions
    current = [] if fresh or bool(owned) != old.get("with_bibit", False) else before
    if sum(not r["fails"] for r in rows) < PLAN_SIZE:
        add_alert(f"The screen passed fewer than {PLAN_SIZE} stocks, probably missing data: the plan was not changed.",
                  "warn")
        return None
    cfg, limits = config() | {"max_commodity": max_commodity(investor())}, get_settings()
    plan, replaced = choose(rows, current, cfg)
    tickers = [p["ticker"] for p in plan]
    if not plan:
        raise ValueError("No stock is left with these settings")
    pct = round(min((100 - limits.reserve_target_pct) / len(plan), limits.max_stock_cost_pct), 2)
    out = {"built_at": screen["ran_at"],
           "stocks": [{"ticker": p["ticker"], "bucket": _bucket(p), "target_pct": pct, "score": p["score"],
                       "final": p["final"]} for p in plan],
           "added": [t for t in tickers if t not in before] if before else [],
           "removed": [t for t in before if t not in tickers],
           "replaced": still_replaced(old.get("replaced", {}), rows, plan, cfg["gap"]) | replaced,
           "with_bibit": bool(owned)}
    shariah.PLAN_FILE.parent.mkdir(exist_ok=True)
    tmp = shariah.PLAN_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=1))
    tmp.replace(shariah.PLAN_FILE)
    if out["added"] or out["removed"]:
        add_alert(f"Plan changed. In: {', '.join(out['added']) or 'none'}. "
                  f"Out: {', '.join(out['removed']) or 'none'}.", "info")
    return out
