"""Purchases that are not for a project: office and overheads charged to a cost centre, and company assets.

They use the same approval chain, receiving and three-way match as project purchases. What differs: no materials list
(lines are typed or picked from the item master), no project budget, delivery to the office, and the accounts they post to.
"""
from __future__ import annotations

import json
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..platform.numbering import next_number
from . import procurement as p
from .procurement import ProcError, _money, _num, _qty

CHARGE_TO = {"overhead": "Office and overheads", "asset": "Company asset"}
COST_CENTRES = ["Head office", "Administration", "Sales", "Finance", "Stores", "Site operations", "Service and O&M"]
ASSET_HINT = "Tools, test equipment, vehicles, computers, furniture"


def cost_centres(s: Session) -> list[str]:
    used = [r.c for r in s.execute(text(
        "SELECT DISTINCT cost_centre AS c FROM purchase_orders WHERE cost_centre IS NOT NULL "
        "UNION SELECT DISTINCT cost_centre FROM material_requests WHERE cost_centre IS NOT NULL"))]
    return COST_CENTRES + sorted(c for c in used if c not in COST_CENTRES)


def charge_label(charge_to: str, cost_centre: str | None) -> str:
    if charge_to == "overhead":
        return f"{CHARGE_TO['overhead']}: {cost_centre}"
    return CHARGE_TO["asset"] + (f": {cost_centre}" if cost_centre else "")


def _charge(body: dict[str, Any]) -> tuple[str, str | None]:
    to = str(body.get("charge_to") or "")
    if to not in CHARGE_TO:
        raise ProcError("Choose what it is for: office and overheads, or a company asset.")
    cc = " ".join(str(body.get("cost_centre") or "").split())[:60] or None
    if to == "overhead" and not cc:
        raise ProcError("Choose the cost centre it is charged to.")
    return to, cc


def _lines(s: Session, raw: list[dict[str, Any]], what: str, rate_required: bool, default_gst: Decimal) -> list[dict[str, Any]]:
    """Typed lines, or lines picked from the item master (which fills unit, HSN, GST and the usual rate)."""
    from .items import lookup
    master = lookup(s, [str(x.get("item_code")) for x in raw or [] if x.get("item_code")])
    out = []
    for i, x in enumerate(raw or [], 1):
        it = master.get(str(x.get("item_code") or ""))
        name = " ".join(str(x.get("name") or (it.name if it is not None else "")).split())[:200]
        if not name:
            raise ProcError(f"Line {i}: say what is to be bought.")
        unit = " ".join(str(x.get("unit") or (it.unit if it is not None else "")).split())[:20] or "nos"
        qty = _num(x.get("qty"), f"{name}: quantity")
        given = x.get("rate")
        if given in (None, "") and it is not None and Decimal(it.unit_cost) > 0 and not rate_required:
            given = it.unit_cost
        if given in (None, "") and not rate_required:
            given = 0                                  # a request may leave the rate to Purchase
        rate = _num(given, f"{name}: {'rate' if rate_required else 'estimated rate'}", allow_zero=not rate_required)
        gst = Decimal(str(x.get("gst_rate") if x.get("gst_rate") not in (None, "") else (it.gst_rate if it is not None else default_gst)))
        if gst not in {Decimal(r) for r in ("0", "0.25", "3", "5", "12", "18", "28", "40")}:
            raise ProcError(f"{name}: choose a GST rate.")
        hsn = "".join(str(x.get("hsn") or (it.hsn if it is not None else "")).split())[:8]
        mid = str(x.get("material_id") or "") or str(uuid.uuid4())
        out.append({"material_id": mid, "item_code": it.code if it is not None else None, "name": name,
                    "category": it.category if it is not None else "general", "unit": unit, "make": " ".join(str(x.get("make") or "").split())[:60],
                    "qty": _qty(qty), "rate": _money(rate), "budget_rate": _money(rate), "hsn": hsn, "gst_rate": f"{gst.normalize():f}"})
    if not out:
        raise ProcError(f"Add at least one line to the {what}.")
    return out


# ---- requests ------------------------------------------------------------------------------------------------

def raise_request(s: Session, body: dict[str, Any], email: str) -> dict[str, Any]:
    to, cc = _charge(body)
    reason = " ".join(str(body.get("reason", "")).split())
    if len(reason) < 5:
        raise ProcError("Say why it is needed.")
    lines = _lines(s, body.get("lines") or [], "request", rate_required=False, default_gst=Decimal(18))
    for x in lines:
        x.pop("rate")
    number = next_number(s, "MR")
    rid: Any = s.execute(text(
        "INSERT INTO material_requests (tenant_id, number, project_code, charge_to, cost_centre, lines, reason, requested_by) "
        "VALUES (current_setting('app.tenant_id')::uuid, :n, NULL, :to, :cc, CAST(:l AS jsonb), :r, :e) RETURNING id"),
        {"n": number, "to": to, "cc": cc, "l": json.dumps(lines), "r": reason[:1000], "e": email}).scalar_one()
    return p.request_detail(s, rid, email)


def _open_request(s: Session, rid: Any) -> Any:
    r = s.execute(text("SELECT * FROM material_requests WHERE id = :i"), {"i": rid}).first()
    if not r or r.charge_to == "project":
        raise ProcError("Request not found.", 404)
    if r.status != "approved":
        raise ProcError("Only an approved request can be ordered.", 409)
    taken = s.execute(text("SELECT number FROM purchase_orders WHERE request_id = :i AND status <> 'cancelled' LIMIT 1"), {"i": rid}).first()
    if taken:
        raise ProcError(f"This request is already on {taken.number}.", 409)
    return r


# ---- orders ----------------------------------------------------------------------------------------------------

def check_lines(s: Session, vendor_id: Any, raw: list[dict[str, Any]], default_gst: Decimal) -> tuple[Any, list[dict[str, Any]]]:
    v = s.execute(text("SELECT * FROM vendors WHERE id = :i"), {"i": vendor_id}).first()
    if not v:
        raise ProcError("Choose a vendor.")
    if v.approved_at is None:
        raise ProcError(f"{v.name} is not an approved vendor yet. The Purchase head approves vendors in Procurement, Vendors.")
    return v, _lines(s, raw, "order", rate_required=True, default_gst=default_gst)


def create_order(s: Session, body: dict[str, Any], email: str) -> dict[str, Any]:
    rid = body.get("request_id") or None
    if rid:
        req = _open_request(s, rid)
        to, cc = req.charge_to, req.cost_centre
    else:
        to, cc = _charge(body)
    f = p._order_fields(s, {**body, "deliver_to": "site"})
    f["to"] = "office"
    v, lines = check_lines(s, body.get("vendor_id"), body.get("lines") or [], f["gr"])
    f["gr"] = p.main_rate(lines, f["gr"])
    p._payment(v, f)
    p._lead_dates(s, v, lines, body.get("lines") or [])
    priced, goods, ch_total = p._charges(v, f, lines)
    taxable, gst, total = p._totals(lines, f["gr"], ch_total)
    number = next_number(s, "PO")
    oid: Any = s.execute(text(
        "INSERT INTO purchase_orders (tenant_id, number, project_code, charge_to, cost_centre, request_id, vendor_id, lines, gst_rate, "
        "taxable, gst, total, delivery_date, deliver_to, terms, note, payment_terms, payment_days, charges, goods_value, charges_total, "
        "created_by) VALUES (current_setting('app.tenant_id')::uuid, :n, NULL, :cto, :cc, :rid, :v, CAST(:l AS jsonb), :gr, :t, :g, "
        ":tot, :dd, :to, :tm, :nt, :pt, :pd, CAST(:chj AS jsonb), :gv, :ct, :e) RETURNING id"),
        {"n": number, "cto": to, "cc": cc, "rid": rid, "v": v.id, "l": json.dumps(lines), "t": taxable, "g": gst, "tot": total,
         "e": email, "chj": json.dumps(priced), "gv": goods, "ct": ch_total, **{k: val for k, val in f.items() if k != "ch"}}).scalar_one()
    return p.order(s, oid, email)


def overview(s: Session) -> dict[str, Any]:
    return {"cost_centres": cost_centres(s), "charge_to": CHARGE_TO, "asset_hint": ASSET_HINT}
