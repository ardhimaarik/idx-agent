"""Indonesia Stock Exchange (IDX / BEI) trading rules used by the paper broker.

- 1 lot = 100 shares
- Tick size (fraksi harga) depends on price band
- Auto Rejection Atas/Bawah (ARA/ARB) bound the daily move vs previous close
- Trading hours (WIB): Session 1 09:00-12:00 (Fri 09:00-11:30),
  Session 2 13:30-15:49 (Fri 14:00-15:49), pre-close/closing auction until 16:00
"""

from __future__ import annotations

import math
from datetime import datetime, time
from zoneinfo import ZoneInfo

LOT_SIZE = 100
MIN_PRICE = 50  # regular board
WIB = ZoneInfo("Asia/Jakarta")

# (upper bound exclusive, tick)
_TICKS = [(200, 1), (500, 2), (2_000, 5), (5_000, 10), (math.inf, 25)]


def tick_size(price: float) -> int:
    for upper, tick in _TICKS:
        if price < upper:
            return tick
    return 25


def round_to_tick(price: float, direction: str = "nearest") -> int:
    """Round a price to a valid IDX tick. direction: nearest|down|up."""
    tick = tick_size(price)
    q = price / tick
    if direction == "down":
        n = math.floor(q + 1e-9)
    elif direction == "up":
        n = math.ceil(q - 1e-9)
    else:
        n = round(q)
    return max(MIN_PRICE, int(n * tick))


def ara_pct(prev_close: float) -> float:
    if prev_close <= 200:
        return 35.0
    if prev_close <= 5_000:
        return 25.0
    return 20.0


def price_limits(prev_close: float, arb_pct: float | None = 7.0) -> tuple[int, int]:
    """Return (lower, upper) allowed prices for the day."""
    up = ara_pct(prev_close)
    down = up if arb_pct is None else arb_pct
    upper = round_to_tick(prev_close * (1 + up / 100), "down")
    lower = max(MIN_PRICE, round_to_tick(prev_close * (1 - down / 100), "up"))
    return lower, upper


def lots_for_budget(budget: float, price: float, fee_pct: float = 0.0) -> int:
    if price <= 0:
        return 0
    per_lot = price * LOT_SIZE * (1 + fee_pct / 100)
    return max(0, int(budget // per_lot))


def is_market_open(now: datetime | None = None) -> bool:
    now = (now or datetime.now(WIB)).astimezone(WIB)
    if now.weekday() >= 5:
        return False
    t = now.time()
    friday = now.weekday() == 4
    s1_end = time(11, 30) if friday else time(12, 0)
    s2_start = time(14, 0) if friday else time(13, 30)
    return time(9, 0) <= t < s1_end or s2_start <= t < time(16, 0)


def to_yahoo(ticker: str) -> str:
    t = ticker.upper().strip()
    if t.startswith("^") or "=" in t:  # index, currency or commodity
        return t
    return t if t.endswith(".JK") else f"{t}.JK"


def from_yahoo(symbol: str) -> str:
    return symbol.upper().removesuffix(".JK")
