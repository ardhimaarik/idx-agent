"""Home page: one ordered list of next steps, built from the plan, the Bibit import and the screener.

Returns ids and items only; the dashboard holds the wording (English / Indonesian). Bibit items describe the
status under the user's own rules. Nothing here trades.
"""

from __future__ import annotations

from datetime import date, timedelta

PAUSED = ("exit_watch", "exit_wait", "overweight", "pause")


def next_steps(plan: dict, bibit: dict, screen: dict | None, health_errors: list[str]) -> list[dict]:
    held: dict[str, list[str]] = {}
    for p in bibit.get("positions", []):
        held.setdefault(p["status"]["action"], []).append(p["ticker"])
    dca = plan["dca"]
    dca_due = not dca["this_month_done"] and (not dca["last_month"] or dca["business_day"] <= dca["window_days"])
    n = plan["pending_proposals"]
    out = []

    def add(id_: str, level: str, view: str, items: list) -> None:
        if items:
            out.append({"id": id_, "level": level, "view": view, "items": [str(i) for i in items]})

    add("health", "do", "plan", health_errors)
    add("bibit_des", "do", "bibit", held.get("des_exit", []))
    add("proposals", "do", "proposals", [n] if n else [])
    add("dca", "do", "plan", [1] if dca_due else [])
    add("screen", "do", "screener", [] if screen else [1])
    add("bibit_years", "do", "bibit", bibit.get("missing_years", []))
    add("bibit_exit", "do", "bibit", held.get("exit_tranche", []))
    add("plan_paused", "know", "plan", [h["ticker"] for h in plan["holdings"] if h["buy_pause"]])
    add("bibit_pause", "know", "bibit", sorted(t for a in PAUSED for t in held.get(a, [])))
    add("bibit_outside", "know", "bibit", held.get("not_in_plan", []))
    owned = {p["ticker"] for p in bibit.get("positions", [])}
    add("candidates", "know", "screener", [r["ticker"] for r in (screen or {}).get("rows", [])
                                           if not r["fails"] and r["zone"] == "buy" and r["status"] in ("new", "universe")
                                           and r["ticker"] not in owned])
    add("bibit_import", "know", "bibit", [1] if bibit["empty"] else [])
    return out


def next_dates(today: date) -> dict:
    """The next month's first weekday (DCA) and the next half-yearly screen (first Monday of June / December)."""
    d = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
    while d.weekday() > 4:
        d += timedelta(days=1)
    firsts = [date(y, m, 1) for y in (today.year, today.year + 1) for m in (6, 12)]
    mondays = [f + timedelta(days=-f.weekday() % 7) for f in firsts]
    return {"dca": str(d), "screen": str(next(m for m in mondays if m > today))}
