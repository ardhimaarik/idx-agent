"""One signal per stock, from the user's own rules: what the plan would do with new money, and what is on its way out.

Your Bibit portfolio is compared when it was imported, otherwise the paper account. Information only: nothing here trades.
"""

from __future__ import annotations

ORDER = ("sell", "strong_buy", "buy", "wait", "enough", "hold", "stop")
FROM_STATUS = {"des_exit": "sell", "exit_tranche": "sell", "exit_wait": "stop", "exit_watch": "stop",
               "overweight": "enough", "not_in_plan": "hold"}


def signal(*, status: str | None, zone: str | None, gap_pp: float, score: float, strong: float) -> str:
    """status: the Bibit-style status of a held stock (None = not held). gap_pp: target minus held weight."""
    if status in FROM_STATUS:
        return FROM_STATUS[status]
    if zone == "above fair":
        return "wait"
    if gap_pp <= 0:
        return "enough"
    return "strong_buy" if score >= strong else "buy"


def signals() -> dict:
    from datetime import datetime

    from . import bibit, exits, picker, plan, screener, shariah, valuation
    screen = screener.last()
    if not screen:
        return {"source": None, "pool": picker.pool(), "rows": []}
    rows = {r["ticker"]: r for r in screen["rows"]}
    picked = {s["ticker"]: s["target_pct"] for s in shariah.plan().get("stocks", [])}
    total = sum(picked.values()) or 1
    real = bibit.summary()
    if not real["empty"]:
        held = {p["ticker"]: (p["weight_pct"], p["status"]["action"]) for p in real["positions"]}
    else:
        paper = [h for h in plan.summary()["holdings"] if h["lots"] > 0 and h["bucket"] not in ("swing", "intraday")]
        worth, failing, ran_at = sum(h["market_value"] for h in paper) or 1, exits.watched(), datetime.fromisoformat(screen["ran_at"])
        held = {}
        for h in paper:
            t, w = h["ticker"], h["market_value"] / worth * 100
            held[t] = (w, bibit.status(des=h["eligible"], screen="fail" if t in failing else "pass", in_model=t in picked,
                                       confirmed=t in failing and exits.confirmed(failing[t], ran_at),
                                       zone=valuation.value(t).get("zone"), weight_pct=w)["action"])
    strong, out = picker.config()["strong"], []
    for t in {*picked, *held}:
        r, (weight, status) = rows.get(t, {}), held.get(t, (0.0, None))
        target, zone = picked.get(t, 0.0) / total * 100, valuation.value(t).get("zone")
        out.append({"ticker": t, "score": r.get("score"), "final": r.get("final"), "owned": t in held, "in_plan": t in picked,
                    "target_pct": target, "held_pct": weight, "gap_pp": target - weight, "zone": zone, "status": status,
                    "des": r.get("des", True),
                    "signal": signal(status=status, zone=zone, gap_pp=target - weight, score=r.get("score") or 0, strong=strong)})
    out.sort(key=lambda x: (ORDER.index(x["signal"]), -x["gap_pp"], -(x["final"] or 0)))
    return {"source": "paper" if real["empty"] else "bibit", "pool": picker.pool(), "rows": out}
