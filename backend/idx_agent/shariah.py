"""Shariah universe, sector map and the target model portfolio.

Both live in editable CSV files under backend/plan/ so the user can keep them in sync
with the OJK Daftar Efek Syariah (DES, reviewed every May and November) and their own
target weights, without touching code.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .config import BASE_DIR, get_settings

PLAN_DIR = BASE_DIR / "plan"
UNIVERSE_CSV = PLAN_DIR / "shariah_universe.csv"
MODEL_CSV = PLAN_DIR / "model_portfolio.csv"

BUCKETS = ("core", "defensive", "cyclical", "value")
BUCKET_LABELS = {"core": "Core Compounders", "defensive": "Defensive Dividend", "cyclical": "Cyclical Growth",
                 "value": "Opportunistic Value", "reserve": "Tactical Reserve", "swing": "Swing satellite", "intraday": "Intraday (paper practice)"}

# Never eligible regardless of what the CSV says (riba / non-halal core business).
BLOCKLIST = {
    **{t: "conventional bank (riba)" for t in
       ("BBCA", "BBRI", "BMRI", "BBNI", "BBTN", "BNGA", "BDMN", "PNBN", "BJBR", "BJTM", "MEGA", "NISP",
        "ARTO", "BBYB", "BNLI", "AGRO", "BBKP")},
    **{t: "tobacco" for t in ("GGRM", "HMSP", "WIIM")},
    **{t: "alcoholic beverages" for t in ("MLBI", "DLTA")},
    **{t: "conventional finance / insurance" for t in ("BFIN", "ADMF", "LIFE", "PNLF")},
}


@dataclass(frozen=True)
class UniverseRow:
    ticker: str
    name: str
    sector: str
    des: bool
    jii70: bool
    verified: bool
    review_date: str


@dataclass(frozen=True)
class Target:
    ticker: str
    bucket: str
    target_pct: float


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        lines = [ln for ln in f if ln.strip() and not ln.lstrip().startswith("#")]
    return list(csv.DictReader(lines))


def _flag(v: str | None) -> bool:
    return str(v or "").strip().lower() in {"1", "true", "yes", "y"}


@lru_cache
def _universe_cached(mtime: float) -> dict[str, UniverseRow]:
    out = {}
    for r in _rows(UNIVERSE_CSV):
        t = r["ticker"].strip().upper()
        out[t] = UniverseRow(t, r.get("name", "").strip(), r.get("sector", "").strip() or "Unknown",
                             _flag(r.get("des")), _flag(r.get("jii70")), _flag(r.get("verified")),
                             (r.get("review_date") or "").strip())
    return out


@lru_cache
def _model_cached(mtime: float) -> tuple[Target, ...]:
    out = []
    for r in _rows(MODEL_CSV):
        b = r["bucket"].strip().lower()
        if b not in BUCKETS:
            raise ValueError(f"model_portfolio.csv: unknown bucket {b!r} for {r['ticker']}")
        out.append(Target(r["ticker"].strip().upper(), b, float(r["target_pct"])))
    return tuple(out)


def _mtime(p: Path) -> float:
    return p.stat().st_mtime if p.exists() else 0.0


def universe() -> dict[str, UniverseRow]:
    """Reloads automatically when the CSV changes."""
    return _universe_cached(_mtime(UNIVERSE_CSV))


def long_term_scale() -> float:
    """Share of NAV for the long-term plan: all of it, minus the swing satellite's cash when swing is on."""
    return 1 - get_settings().swing_allocation_pct / 100


def reserve_target_pct() -> float:
    return get_settings().reserve_target_pct * long_term_scale()


def model_portfolio() -> list[Target]:
    k = long_term_scale()
    return [Target(t.ticker, t.bucket, t.target_pct * k) for t in _model_cached(_mtime(MODEL_CSV))]


def targets() -> dict[str, Target]:
    return {t.ticker: t for t in model_portfolio()}


def bucket_targets() -> dict[str, float]:
    out = {b: 0.0 for b in BUCKETS}
    for t in model_portfolio():
        out[t.bucket] += t.target_pct
    out["reserve"] = reserve_target_pct()
    if get_settings().swing_allocation_pct > 0:
        out["swing"] = get_settings().swing_allocation_pct
    return out


def is_eligible(ticker: str) -> tuple[bool, str]:
    t = ticker.upper()
    if t in BLOCKLIST:
        return False, f"{t} is excluded: {BLOCKLIST[t]}"
    row = universe().get(t)
    if row is None:
        return False, f"{t} is not in plan/shariah_universe.csv (add it after checking the DES list)"
    if not row.des:
        return False, f"{t} is not on the Daftar Efek Syariah (des=0)"
    return True, ""


def sector_of(ticker: str) -> str:
    row = universe().get(ticker.upper())
    return row.sector if row else "Unknown"


def bucket_of(ticker: str) -> str | None:
    t = targets().get(ticker.upper())
    return t.bucket if t else None


def tickers() -> list[str]:
    """All DES-eligible tickers in the universe file."""
    return sorted(t for t, r in universe().items() if r.des and t not in BLOCKLIST)
