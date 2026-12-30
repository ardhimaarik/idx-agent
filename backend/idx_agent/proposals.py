"""Proposal queue: intent is separated from execution.

Planner jobs (DCA, reserve, exit checks) and the Claude agent create *proposals*.
A proposal executes only when the user approves it (dashboard / Telegram), or
immediately when AUTOPILOT=true. The paper broker re-runs every guard at execution.
"""

from __future__ import annotations

from datetime import timedelta

from sqlmodel import select

from . import broker
from .config import get_settings
from .db import Proposal, add_alert, aware, now_wib, session


def create(*, kind: str, side: str, ticker: str, lots: int, est_price: float = 0.0, bucket: str = "core",
           reason: str = "", trigger: str = "", batch: str = "") -> Proposal:
    with session() as s:
        p = Proposal(kind=kind, side=side.upper(), ticker=ticker.upper(), lots=lots, est_price=est_price,
                     bucket=bucket, reason=reason, trigger=trigger, batch=batch)
        s.add(p)
        s.commit()
        s.refresh(p)
    if get_settings().autopilot:
        return approve(p.id, by="autopilot")
    return p


def pending(ticker: str | None = None, side: str | None = None, kind: str | None = None) -> list[Proposal]:
    with session() as s:
        q = select(Proposal).where(Proposal.status == "PENDING")
        if ticker:
            q = q.where(Proposal.ticker == ticker.upper())
        if side:
            q = q.where(Proposal.side == side.upper())
        if kind:
            q = q.where(Proposal.kind == kind)
        return list(s.exec(q.order_by(Proposal.created_at)).all())


def recent(limit: int = 100, status: str | None = None) -> list[Proposal]:
    with session() as s:
        q = select(Proposal)
        if status:
            q = q.where(Proposal.status == status.upper())
        return list(s.exec(q.order_by(Proposal.created_at.desc()).limit(limit)).all())


def batch_exists(batch: str) -> bool:
    with session() as s:
        return s.exec(select(Proposal).where(Proposal.batch == batch)).first() is not None


def _finish(pid: int, status: str, result: str, by: str) -> Proposal:
    with session() as s:
        p = s.get(Proposal, pid)
        p.status, p.result, p.decided_by, p.decided_at = status, result, by, now_wib()
        s.add(p)
        s.commit()
        s.refresh(p)
    _after_close(p)
    return p


def _after_close(p: Proposal) -> None:
    if p.kind == "RESERVE" and p.status in {"REJECTED", "EXPIRED", "FAILED"}:
        from . import reserve  # local import: reserve imports proposals
        reserve.refund(p)


def approve(pid: int, by: str = "user") -> Proposal:
    with session() as s:
        p = s.get(Proposal, pid)
        if p is None:
            raise KeyError(pid)
        if p.status != "PENDING":
            return p
        side, ticker, lots, bucket, reason, trigger, kind = (p.side, p.ticker, p.lots, p.bucket, p.reason,
                                                            p.trigger, p.kind)
        est_price = p.est_price
    src = "autopilot" if by == "autopilot" else by
    why = f"{kind} P-{pid:04d}: {reason}"
    try:
        if kind == "RIGHTS":
            fill = broker.exercise_rights(ticker, lots, est_price, source=src, reason=why)
        elif side == "BUY":
            fill = broker.buy(ticker, lots, bucket=bucket, strategy=kind.lower(), source=src, reason=why)
        else:
            held = next((x for x in broker.portfolio()["positions"] if x["ticker"] == ticker), None)
            fill = broker.sell(ticker, min(lots, held["lots"]) if held else lots, source=src, reason=why,
                               trigger=trigger)
    except broker.OrderError as e:
        return _finish(pid, "FAILED", str(e), by)
    return _finish(pid, "EXECUTED", fill.text(), by)


def rights_issue(ticker: str, old: int, new: int, price: float) -> Proposal:
    """A rights issue (HMETD) of `new` shares per `old` held at `price`: proposal to exercise the whole-lot part.
    Approve to exercise; reject or let it expire to let the rights lapse (paper: rights aren't sold)."""
    t = ticker.upper()
    if old <= 0 or new <= 0 or price <= 0:
        raise ValueError("ratio and price must be positive")
    pos = next((p for p in broker.portfolio()["positions"] if p["ticker"] == t), None)
    if not pos:
        raise ValueError(f"no position in {t}: rights go to existing holders")
    entitled = pos["shares"] * new // old
    lots = entitled // 100
    if lots == 0:
        raise ValueError(f"{pos['shares']} shares × {new}/{old} = {entitled} new shares, less than one lot")
    return create(kind="RIGHTS", side="BUY", ticker=t, lots=lots, est_price=price, bucket=pos["bucket"],
                  batch=f"RIGHTS-{t}-{now_wib():%Y-%m-%d}",
                  reason=f"Rights issue {old}:{new} at Rp{price:,.0f}: {pos['shares']:,} shares → {entitled:,} new "
                         f"shares ({lots} lot(s); the odd remainder lapses). Approve to exercise, or reject/let "
                         "it expire to let the rights lapse.")


def reject(pid: int, by: str = "user", note: str = "") -> Proposal:
    with session() as s:
        p = s.get(Proposal, pid)
        if p is None:
            raise KeyError(pid)
        if p.status != "PENDING":
            return p
    return _finish(pid, "REJECTED", note or "rejected", by)


def approve_batch(batch: str, by: str = "user") -> list[Proposal]:
    with session() as s:
        ids = [p.id for p in s.exec(select(Proposal).where(Proposal.batch == batch, Proposal.status == "PENDING")
                                    .order_by(Proposal.id)).all()]
    return [approve(i, by) for i in ids]


def expire_stale() -> int:
    """Pending proposals older than PROPOSAL_TTL_DAYS expire (prices have moved)."""
    cutoff = now_wib() - timedelta(days=get_settings().proposal_ttl_days)
    with session() as s:
        ids = [p.id for p in s.exec(select(Proposal).where(Proposal.status == "PENDING",
                                                            Proposal.kind != "DES_EXIT")).all()
               if aware(p.created_at) < cutoff]
    for pid in ids:
        _finish(pid, "EXPIRED", "not approved in time", "system")
    if ids:
        add_alert(f"{len(ids)} pending proposal(s) expired", "info")
    return len(ids)


def as_dict(p: Proposal) -> dict:
    d = p.model_dump()
    d["ticket"] = p.ticket
    d["est_value"] = p.est_price * p.lots * 100
    for k in ("created_at", "decided_at"):
        d[k] = aware(d[k]).isoformat() if d[k] else None
    return d


def summary_line(p: Proposal) -> str:
    return (f"{p.ticket} {p.side} {p.ticker} {p.lots} lot ≈Rp{p.est_price * p.lots * 100:,.0f} [{p.bucket}] "
            f"— {p.reason}")
