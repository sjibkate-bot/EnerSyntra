"""Vendor rating: figures worked out from orders, receipts and bills, plus the 1-to-5 score Purchase gives each finished order."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from .procurement import ProcError, _get_order, _names

ONE = Decimal("0.1")


def _pct(part: Decimal, whole: Decimal) -> str | None:
    return f"{(part * 100 / whole).quantize(ONE, ROUND_HALF_UP)}" if whole else None


def performance(s: Session, vendor_id: Any = None) -> dict[str, dict[str, Any]]:
    """Per vendor: on-time delivery, rejections, price against budget, orders closed before delivery, bills that did not match."""
    orders = s.execute(text(
        "SELECT id, vendor_id, status, lines, delivery_date FROM purchase_orders WHERE status IN ('approved', 'closed') "
        "AND (CAST(:v AS uuid) IS NULL OR vendor_id = CAST(:v AS uuid))"), {"v": str(vendor_id) if vendor_id else None}).all()
    by_order = {str(o.id): o for o in orders}
    out: dict[str, dict[str, Any]] = {}

    def acc(vid: Any) -> dict[str, Any]:
        return out.setdefault(str(vid), {"orders": 0, "closed": 0, "promised": 0, "on_time": 0, "received_value": Decimal(0),
                                         "rejected_value": Decimal(0), "order_value": Decimal(0), "budget_value": Decimal(0),
                                         "bills": 0, "bills_held": 0, "scores": []})

    for o in orders:
        a = acc(o.vendor_id)
        a["orders"] += 1
        a["closed"] += o.status == "closed"
        for x in o.lines:
            a["order_value"] += Decimal(x["qty"]) * Decimal(x["rate"])
            a["budget_value"] += Decimal(x["qty"]) * Decimal(x["budget_rate"])
    if by_order:
        for g in s.execute(text("SELECT order_id, received_on, lines FROM goods_receipts WHERE order_id = ANY(:o)"),
                           {"o": list(by_order)}):
            o = by_order[str(g.order_id)]
            a = acc(o.vendor_id)
            promised = {x["material_id"]: x.get("promised_on") for x in o.lines}
            for x in g.lines:
                rate = Decimal(str(x.get("rate") or 0))
                a["received_value"] += Decimal(str(x["received"])) * rate
                a["rejected_value"] += Decimal(str(x["rejected"])) * rate
                due = promised.get(x["material_id"]) or (o.delivery_date.isoformat() if o.delivery_date else None)
                if due:
                    a["promised"] += 1
                    a["on_time"] += g.received_on.isoformat() <= due
        for m in s.execute(text("SELECT order_id, status, decided_by FROM bill_matches WHERE order_id = ANY(:o) AND status <> 'cancelled'"),
                           {"o": list(by_order)}):
            a = acc(by_order[str(m.order_id)].vendor_id)
            a["bills"] += 1
            a["bills_held"] += m.status in ("held", "released")
    names = _names(s)
    for r in s.execute(text("SELECT r.vendor_id, r.score, r.note, r.rated_by, r.rated_at, o.number FROM vendor_ratings r "
                            "JOIN purchase_orders o ON o.id = r.order_id WHERE (CAST(:v AS uuid) IS NULL OR r.vendor_id = CAST(:v AS uuid)) "
                            "ORDER BY r.rated_at DESC"), {"v": str(vendor_id) if vendor_id else None}):
        acc(r.vendor_id)["scores"].append({"order": r.number, "score": r.score, "note": r.note,
                                           "by": names.get(r.rated_by, r.rated_by), "at": r.rated_at.isoformat()})
    result = {}
    for vid, a in out.items():
        scores = [x["score"] for x in a["scores"]]
        result[vid] = {
            "orders": a["orders"],
            "score": f"{(Decimal(sum(scores)) / len(scores)).quantize(ONE, ROUND_HALF_UP)}" if scores else None,
            "scored": len(scores),
            "on_time_pct": _pct(Decimal(a["on_time"]), Decimal(a["promised"])), "deliveries": a["promised"],
            "rejected_pct": _pct(a["rejected_value"], a["received_value"]),
            "price_vs_budget_pct": _pct(a["order_value"] - a["budget_value"], a["budget_value"]),
            "closed_orders": a["closed"],
            "bills_held_pct": _pct(Decimal(a["bills_held"]), Decimal(a["bills"])), "bills": a["bills"],
            "recent_scores": a["scores"][:10],
        }
    return result


def empty() -> dict[str, Any]:
    return {"orders": 0, "score": None, "scored": 0, "on_time_pct": None, "deliveries": 0, "rejected_pct": None,
            "price_vs_budget_pct": None, "closed_orders": 0, "bills_held_pct": None, "bills": 0, "recent_scores": []}


def order_rating(s: Session, oid: Any, receipt_state: str) -> dict[str, Any]:
    """The score given to one order, and whether it can be scored now."""
    r = s.execute(text("SELECT score, note, rated_by, rated_at FROM vendor_ratings WHERE order_id = :i"), {"i": oid}).first()
    names = _names(s)
    given = {"score": r.score, "note": r.note, "by": names.get(r.rated_by, r.rated_by), "at": r.rated_at.isoformat()} if r else None
    return {"given": given, "open": given is None and receipt_state in ("full", "closed")}


def rate_order(s: Session, oid: Any, email: str, score: int, note: str) -> dict[str, Any]:
    o = _get_order(s, oid)
    if o.status not in ("approved", "closed"):
        raise ProcError("Only an approved or closed order can be scored.", 409)
    if o.status == "approved":
        from .stores import order_progress, receipt_status
        if receipt_status(order_progress(s, oid)) != "full":
            raise ProcError("Score the vendor once everything has arrived, or once the order is closed.", 409)
    if not 1 <= int(score) <= 5:
        raise ProcError("Give a score from 1 to 5.")
    why = " ".join(note.split())
    if int(score) <= 2 and len(why) < 5:
        raise ProcError("Say what went wrong, so the next buyer knows.")
    if s.execute(text("SELECT 1 FROM vendor_ratings WHERE order_id = :i"), {"i": oid}).first():
        raise ProcError("This order has already been scored.", 409)
    s.execute(text("INSERT INTO vendor_ratings (tenant_id, vendor_id, order_id, score, note, rated_by) "
                   "VALUES (current_setting('app.tenant_id')::uuid, :v, :o, :sc, :n, :e)"),
              {"v": o.vendor_id, "o": oid, "sc": int(score), "n": why[:500], "e": email})
    return {"vendor_id": str(o.vendor_id)}
