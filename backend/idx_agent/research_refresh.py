"""Keep research on holdings current: refresh a report when it has gone stale.

Stale when: no report yet; a newer quarterly statement than the report could have seen (statements come out
~1 month after the quarter, so a period ending ≥ FILING_LAG_DAYS before the report was already known);
the price moved ≥ PRICE_MOVE_PCT since the report; or the report is older than MAX_AGE_DAYS.
Weekly job: refreshes at most MAX_PER_RUN holdings (most urgent first) to cap AI cost; without an AI key it
only lists them.
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlmodel import select

from . import agent, broker, data
from .db import Research, aware, now_wib, session

FILING_LAG_DAYS = 30
PRICE_MOVE_PCT = 15
MAX_AGE_DAYS = 180
MAX_PER_RUN = 3
URGENCY = ("no report", "new results", "price", "old")  # pick order


def reasons(report_date: date | None, price_at: float | None, price_now: float | None,
            last_period: date | None, today: date) -> list[str]:
    if report_date is None:
        return ["no report yet"]
    out = []
    if last_period and last_period > report_date - timedelta(days=FILING_LAG_DAYS):
        out.append(f"new results (period {last_period})")
    if price_at and price_now and abs(price_now / price_at - 1) * 100 >= PRICE_MOVE_PCT:
        out.append(f"price {(price_now / price_at - 1) * 100:+.0f}% since the report")
    if (today - report_date).days > MAX_AGE_DAYS:
        out.append(f"report {(today - report_date).days} days old")
    return out


def stale() -> dict[str, list[str]]:
    """{ticker: reasons} for every long-term holding."""
    today = now_wib().date()
    out = {}
    for p in broker.portfolio()["positions"]:
        if p["bucket"] in ("swing", "intraday"):
            continue
        t = p["ticker"]
        with session() as s:
            r = s.exec(select(Research).where(Research.ticker == t, Research.kind == "deep")
                       .order_by(Research.created_at.desc())).first()
        out[t] = reasons(aware(r.created_at).date() if r else None, r.price_at if r else None, p["price"],
                         data.last_period_end(t), today)
    return out


def pick(st: dict[str, list[str]], n: int) -> list[str]:
    def urgency(t):
        return min((i for i, key in enumerate(URGENCY) for why in st[t] if why.startswith(key)), default=len(URGENCY))

    return sorted((t for t in st if st[t]), key=lambda t: (urgency(t), t))[:n]


def run() -> str:
    st = stale()
    todo = [t for t in st if st[t]]
    if not todo:
        return ""
    if not agent.enabled():
        return "🔄 Research is stale (no AI key, so not refreshed): " + "; ".join(f"{t}: {', '.join(st[t])}" for t in todo)
    chosen = pick(st, MAX_PER_RUN)
    lines = ["🔄 Research refresh"]
    for t in chosen:
        try:
            r = agent.research(t, "plan")
            fair = f", fair {r.fair_low:,.0f}–{r.fair_high:,.0f}" if r.fair_low and r.fair_high else ""
            lines.append(f"• {t} ({', '.join(st[t])}) → {r.verdict or '?'}{fair}")
        except agent.AgentUnavailable as e:
            lines.append(f"• {t}: failed ({e})")
            break
    rest = [t for t in todo if t not in chosen]
    if rest:
        lines.append(f"Still stale, next week: {', '.join(rest)}")
    return "\n".join(lines)
