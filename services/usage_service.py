"""
services.usage_service - "Used in" records of a part.

A use is a stock consumption movement. Its reference links it to a design
project ("project:<id>") or marks it as a plain use ("manual-use"); undoing
returns the amount to the same holding.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from db.models import BuildBatch, DesignProject, Part, StockHolding, StockMovement
from services import inventory_service as stock

ACTOR = "web-interface"
MANUAL = "manual-use"


def _amount(value) -> int:
    try:
        amount = int(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError("Enter the used amount as a whole number") from None
    if amount < 1:
        raise ValueError("The used amount must be at least 1")
    return amount


def record(session: Session, dmtuid: str, amount, project_id, key: str) -> None:
    amount = _amount(amount)
    project = None
    if project_id:
        project = session.get(DesignProject, int(project_id))
        if not project:
            raise ValueError("Choose an existing project")
    if not session.get(Part, dmtuid):
        raise ValueError(f"Part {dmtuid} does not exist")
    stock.lock_inventory(session)
    rows = stock.holdings(session, dmtuid)
    if not rows:
        raise ValueError("This part has no stock count yet; set its quantity first")
    if any(not h.count_known for h in rows):
        raise ValueError("The stock count of this part is unknown; set its quantity first")
    available = sum(h.on_hand - h.reserved for h in rows)
    if amount > available:
        raise ValueError(f"Only {available} available in stock")
    allocations, left = [], amount
    for h in rows:
        take = min(left, h.on_hand - h.reserved)
        if take > 0:
            allocations.append({"holding_id": h.id, "quantity": take})
            left -= take
        if not left:
            break
    reason = f"Used in {project.name}" if project else "Used"
    stock.consume(session, f"project:{project.id}" if project else MANUAL, allocations,
                  key=key, actor=ACTOR, reason=reason)


def _returned(session: Session, movement_ids) -> dict:
    if not movement_ids:
        return {}
    rows = session.execute(select(StockMovement.reverses_id, func.sum(StockMovement.delta))
                           .where(StockMovement.reverses_id.in_(movement_ids))
                           .group_by(StockMovement.reverses_id))
    return dict(rows.all())


def undo(session: Session, dmtuid: str, movement_id: int, key: str) -> None:
    move = session.get(StockMovement, movement_id)
    holding = session.get(StockHolding, move.holding_id) if move else None
    if (not move or move.kind != "consumption" or not holding or holding.dmtuid != dmtuid
            or not (move.reference == MANUAL or move.reference.startswith("project:"))):
        raise ValueError("This use no longer exists")
    left = -move.delta - _returned(session, [move.id]).get(move.id, 0)
    if left <= 0:
        raise ValueError("This use was already undone")
    stock.return_stock(session, move.id, left, key=key, actor=ACTOR, reason="Undo recorded use")


def _target(session: Session, reference: str) -> dict:
    kind, _, ident = reference.partition(":")
    if kind == "project" and ident.isdigit() and (p := session.get(DesignProject, int(ident))):
        return {"label": p.name, "url": f"/designs/{p.id}", "undoable": True}
    if kind == "build" and ident.isdigit() and session.get(BuildBatch, int(ident)):
        return {"label": f"Build #{ident}", "url": f"/builds/{ident}", "undoable": False}
    return {"label": "", "url": "", "undoable": reference == MANUAL}


def for_part(session: Session, dmtuid: str) -> list[dict]:
    moves = session.scalars(select(StockMovement).join(StockHolding, StockMovement.holding_id == StockHolding.id)
                            .where(StockHolding.dmtuid == dmtuid, StockMovement.kind == "consumption")
                            .order_by(StockMovement.id.desc())).all()
    returned = _returned(session, [m.id for m in moves])
    result = []
    for m in moves:
        amount = -m.delta - returned.get(m.id, 0)
        if amount > 0:
            result.append({"id": m.id, "amount": amount, "date": m.created_at, **_target(session, m.reference)})
    return result


def for_project(session: Session, project_id: int) -> list[dict]:
    """Net used amount per part for a project."""
    moves = session.scalars(select(StockMovement).where(StockMovement.kind == "consumption",
                                                        StockMovement.reference == f"project:{project_id}")).all()
    returned = _returned(session, [m.id for m in moves])
    totals: dict[str, int] = {}
    for m in moves:
        uid = session.get(StockHolding, m.holding_id).dmtuid
        amount = -m.delta - returned.get(m.id, 0)
        if uid and amount > 0:
            totals[uid] = totals.get(uid, 0) + amount
    return [{"part": session.get(Part, uid), "amount": n} for uid, n in sorted(totals.items())]
