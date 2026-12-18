"""Demo data for procurement: approved vendors and makes, materials lists on two projects, requests and purchase orders
at each stage of approval. Fictional companies, makes and people; rates are typical, not a quote."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from enersynvra.supply import procurement as proc

PURCHASE, PURCHASE_HEAD, FINANCE_HEAD, CEO = "purchase@iniksa.com", "projects@iniksa.com", "finance@iniksa.com", "owner@iniksa.com"

VENDORS: list[dict[str, Any]] = [
    {"name": "Suryadeep Modules Pvt Ltd", "contact_name": "Nikhil Shah", "phone": "98250 41188", "email": "sales@suryadeep.example",
     "address": "Plot 22, Sachin GIDC, Surat", "city": "Surat", "payment_days": 30,
     "supplies": [{"category": "module", "makes": ["Aditya Solar", "Bharat PV"]}], "approve": True},
    {"name": "Konkan Cables and Wires", "contact_name": "Prakash Sawant", "phone": "98200 73314", "email": "orders@konkancables.example",
     "address": "Wagle Estate, Thane", "city": "Thane", "payment_days": 45,
     "supplies": [{"category": "cable", "makes": []}], "approve": True},
    {"name": "Shakti Mounting Structures", "contact_name": "Ganesh Pawar", "phone": "97650 22019", "email": "ganesh@shaktimounts.example",
     "address": "Ambad MIDC, Nashik", "city": "Nashik", "payment_days": 30,
     "supplies": [{"category": "structure", "makes": ["Shakti"]}], "approve": True},
    {"name": "Patil Electricals", "contact_name": "Sachin Patil", "phone": "98220 64410", "email": "patil.electricals@example.com",
     "address": "Bhosari, Pune", "city": "Pune", "payment_days": 15,
     "supplies": [{"category": "service", "makes": []}, {"category": "bos", "makes": []}], "approve": True},
    {"name": "Deccan Power Electronics", "contact_name": "Farhan Qureshi", "phone": "99230 18877", "email": "farhan@deccanpe.example",
     "address": "Kharadi, Pune", "city": "Pune", "payment_days": 30,
     "supplies": [{"category": "inverter", "makes": ["Volta Grid", "Sunline"]}, {"category": "bos", "makes": []}], "approve": True},
    {"name": "Nashik Earthing Solutions", "contact_name": "Amol Jadhav", "phone": "98903 55120", "email": "",
     "address": "Satpur, Nashik", "city": "Nashik", "payment_days": 30, "gstin": "27AAKFN7741L1Z9",
     "supplies": [{"category": "bos", "makes": []}], "approve": False},
]

# Bills of materials for two projects that were set up before quotations opened projects (so none came with one).
MATERIALS = {
    "PRJ-005": [("MOD-580", 690), ("INV-110", 3), ("STR-RCC", 400), ("CBL-DC4", 4800), ("CBL-AC", 160), ("DCDB", 3),
                ("ACDB", 1), ("EARTH-KIT", 8), ("LA", 2), ("MON-LOG", 1)],
    "PRJ-002": [("MOD-545", 331), ("INV-60", 3), ("STR-MS", 180), ("CBL-DC4", 2160), ("CBL-AC", 120), ("DCDB", 3),
                ("ACDB", 1), ("EARTH-KIT", 6), ("LA", 2), ("MON-LOG", 1)],
}


def _vendor_id(s: Session, name: str) -> str:
    return str(s.execute(text("SELECT id FROM vendors WHERE name = :n"), {"n": name}).scalar_one())


def _line(s: Session, code: str, item: str, qty: int, rate: str, make: str = "") -> dict[str, Any]:
    mid = s.execute(text("SELECT id FROM project_materials WHERE project_code = :c AND item_code = :i ORDER BY seq LIMIT 1"),
                    {"c": code, "i": item}).scalar_one()
    return {"material_id": str(mid), "qty": qty, "rate": rate, "make": make}


def seed_procurement(s: Session) -> None:
    existing = {r.name: r.id for r in s.execute(text("SELECT id, name FROM vendors"))}
    for v in VENDORS:
        body = {k: v.get(k) for k in ("name", "contact_name", "phone", "email", "address", "city", "payment_days", "supplies", "gstin")}
        if v["name"] in existing:
            body["gstin"] = s.execute(text("SELECT gstin FROM vendors WHERE id = :i"), {"i": existing[v["name"]]}).scalar()
        out = proc.save_vendor(s, existing.get(v["name"]), body, PURCHASE)
        if v["approve"]:
            proc.approve_vendor(s, out["id"], PURCHASE_HEAD)

    items = {r.code: r for r in s.execute(text("SELECT code, name, category, unit, unit_cost FROM items"))}
    for code, lines in MATERIALS.items():
        proc.add_materials(s, code, [{"item_code": i, "name": items[i].name, "category": items[i].category, "unit": items[i].unit,
                                      "qty": q, "budget_rate": items[i].unit_cost} for i, q in lines], "bom", PURCHASE)

    # Requests for more than the bill of materials: one approved (its cable is now on the list), one waiting.
    proc.raise_request(s, "PRJ-005", {"reason": "East block strings run longer than the layout assumed; site measured the extra DC cable.",
                                      "lines": [{"item_code": "CBL-DC4", "qty": 600}]}, PURCHASE)
    rid = s.execute(text("SELECT id FROM material_requests WHERE number = 'MR-0001'")).scalar_one()
    proc.decide_request(s, rid, PURCHASE_HEAD, True, "Measured on site; fine.")
    proc.raise_request(s, "PRJ-005", {"reason": "Customer asked for a third lightning arrester to cover the water tank on the roof.",
                                      "lines": [{"item_code": "LA", "qty": 1}]}, PURCHASE)

    in_10 = (dt.date.today() + dt.timedelta(days=10)).isoformat()
    in_21 = (dt.date.today() + dt.timedelta(days=21)).isoformat()
    # PO-0001: structure, approved by all three.
    o1 = proc.create_order(s, "PRJ-005", {"vendor_id": _vendor_id(s, "Shakti Mounting Structures"), "delivery_date": in_10,
                                          "lines": [_line(s, "PRJ-005", "STR-RCC", 400, "4100", "Shakti")],
                                          "note": "Rate held from the Kaveri order; delivery in two lots."}, PURCHASE)
    proc.submit_order(s, o1["id"], PURCHASE)
    proc.decide_order(s, o1["id"], PURCHASE_HEAD, True, "Rate below budget.")
    proc.decide_order(s, o1["id"], FINANCE_HEAD, True, "")
    proc.decide_order(s, o1["id"], CEO, True, "Go ahead.")
    # PO-0002: inverters, approved by the Purchase head, waiting for the Finance head.
    o2 = proc.create_order(s, "PRJ-005", {"vendor_id": _vendor_id(s, "Deccan Power Electronics"), "delivery_date": in_21,
                                          "lines": [_line(s, "PRJ-005", "INV-110", 3, "305000", "Volta Grid")],
                                          "note": "Volta Grid matches the design; five-year warranty extension included."}, PURCHASE)
    proc.submit_order(s, o2["id"], PURCHASE)
    proc.decide_order(s, o2["id"], PURCHASE_HEAD, True, "Checked against the datasheet.")
    # PO-0003: modules above the budgeted rate, waiting for the Purchase head.
    o3 = proc.create_order(s, "PRJ-005", {"vendor_id": _vendor_id(s, "Suryadeep Modules Pvt Ltd"), "delivery_date": in_21,
                                          "lines": [_line(s, "PRJ-005", "MOD-580", 690, "15600", "Aditya Solar")],
                                          "note": "Module prices rose ₹200 a panel since the quote; only lot available for January delivery."},
                           PURCHASE)
    proc.submit_order(s, o3["id"], PURCHASE)
    # PO-0004: cables, a draft still being put together.
    proc.create_order(s, "PRJ-005", {"vendor_id": _vendor_id(s, "Konkan Cables and Wires"),
                                     "lines": [_line(s, "PRJ-005", "CBL-DC4", 4800, "61", "Polycab")]}, PURCHASE)
