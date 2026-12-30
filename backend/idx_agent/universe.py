"""Stock universes. IDX rebalances LQ45/IDX30 every February and August —
update these lists (or use UNIVERSE=CUSTOM) when constituents change."""

from __future__ import annotations

from .config import get_settings
from .db import watchlist

LQ45 = [
    "AADI", "ACES", "ADMR", "ADRO", "AKRA", "AMMN", "AMRT", "ANTM", "ARTO", "ASII",
    "BBCA", "BBNI", "BBRI", "BBTN", "BMRI", "BRIS", "BRPT", "CPIN", "CTRA", "EXCL",
    "GOTO", "ICBP", "INCO", "INDF", "INKP", "ISAT", "ITMG", "JPFA", "JSMR", "KLBF",
    "MAPA", "MAPI", "MBMA", "MDKA", "MEDC", "PGAS", "PGEO", "PTBA", "SIDO", "SMGR",
    "TLKM", "TOWR", "UNTR", "UNVR", "CUAN",
]

IDX30 = [
    "ADRO", "AKRA", "AMMN", "AMRT", "ANTM", "ASII", "BBCA", "BBNI", "BBRI", "BMRI",
    "BRIS", "BRPT", "CPIN", "GOTO", "ICBP", "INCO", "INDF", "INKP", "ISAT", "KLBF",
    "MDKA", "MEDC", "PGAS", "PTBA", "SMGR", "TLKM", "TOWR", "UNTR", "UNVR", "MBMA",
]

BENCHMARK = "^JKSE"  # IHSG / Jakarta Composite


def get_universe() -> list[str]:
    s = get_settings()
    if s.shariah:
        from . import shariah
        # Shariah profile never scans/trades blocklisted names, even if watchlisted.
        return sorted((set(shariah.tickers()) | set(watchlist())) - set(shariah.BLOCKLIST))
    if s.universe.upper() == "CUSTOM" and s.custom_universe.strip():
        base = [t.strip().upper() for t in s.custom_universe.split(",") if t.strip()]
    elif s.universe.upper() == "IDX30":
        base = IDX30
    else:
        base = LQ45
    # Watchlist names are always scanned too.
    return sorted(set(base) | set(watchlist()))


def market_tickers() -> list[str]:
    """What the Market tab shows: the trading universe plus every watchlisted name
    (non-Shariah watchlist names are view-only in the Shariah profile)."""
    return sorted(set(get_universe()) | set(watchlist()))
