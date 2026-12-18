"""Procurement: approved vendors and makes, materials lists, requests for more, and purchase orders approved in a chain."""

from __future__ import annotations

from decimal import Decimal

import pytest

from .conftest import POSTGRES, login

pytestmark = pytest.mark.skipif(not POSTGRES, reason="needs PostgreSQL")
P = "/api/supply"


PDF = b"%PDF-1.4\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n"
BANK = {"bank_account_name": "Vidarbha Solar Traders", "bank_name": "State Bank of India", "bank_account_number": "30219874561",
        "bank_ifsc": "SBIN0001234", "bank_branch": "Sitabuldi, Nagpur"}


def _upload(client, h, vid, category):
    return client.post(f"/api/records/vendor/{vid}/attachments", headers=h, data={"category": category},
                       files={"file": (f"{category}.pdf", PDF, "application/pdf")})


def _vendor(client, h, name):
    return next(v for v in client.get(f"{P}/vendors", headers=h).json()["vendors"] if v["name"] == name)


def _material(client, h, code, item):
    return next(m for m in client.get(f"{P}/projects/{code}", headers=h).json()["materials"] if m["item_code"] == item)


def test_vendors_makes_and_approval(client):
    rohan, meera = login(client, "purchase@iniksa.com"), login(client, "projects@iniksa.com")
    data = client.get(f"{P}/vendors", headers=rohan).json()
    assert data["approver"] == "Purchase head" and not data["can_approve"]
    assert client.get(f"{P}/vendors", headers=meera).json()["can_approve"]
    new = {"name": "Vidarbha Solar Traders", "city": "Nagpur", "contact_name": "Ravi Kale", "phone": "98220 11111", "pan": "AAKFV1234Q",
           "supplies": [{"category": "module", "makes": ["Aditya Solar", "aditya solar", " Bharat PV "]}], **BANK}
    r = client.post(f"{P}/vendors", headers=rohan, json=new)
    assert r.status_code == 201 and r.json()["supplies"][0]["makes"] == ["Aditya Solar", "Bharat PV"] and not r.json()["approved"]
    vid = r.json()["id"]
    assert client.post(f"{P}/vendors", headers=rohan, json=new).status_code == 409
    assert client.post(f"{P}/vendors", headers=rohan, json={**new, "name": "No supplies", "supplies": []}).status_code == 422
    assert client.post(f"{P}/vendors/{vid}/approve", headers=rohan).status_code == 403
    r = client.post(f"{P}/vendors/{vid}/approve", headers=meera)
    assert r.status_code == 422 and "PAN card" in r.text and "Cancelled cheque" in r.text
    for cat in ("pan_card", "cancelled_cheque"):
        assert _upload(client, rohan, vid, cat).status_code == 201
    assert client.post(f"{P}/vendors/{vid}/approve", headers=meera).json()["approved"]
    # Contact details can change freely; what the vendor is approved for cannot change without approval again.
    r = client.put(f"{P}/vendors/{vid}", headers=rohan, json={**new, "phone": "98220 22222"})
    assert r.json()["approved"] and not r.json()["approval_reset"]
    r = client.put(f"{P}/vendors/{vid}", headers=rohan, json={**new, "supplies": [{"category": "module", "makes": ["Bharat PV", "Nova"]}]})
    assert not r.json()["approved"] and r.json()["approval_reset"]
    # An unapproved vendor cannot be ordered from.
    line = _material(client, rohan, "PRJ-002", "MOD-545")
    r = client.post(f"{P}/projects/PRJ-002/orders", headers=rohan,
                    json={"vendor_id": vid, "lines": [{"material_id": line["id"], "qty": 10, "rate": "13800", "make": "Nova"}]})
    assert r.status_code == 422 and "not an approved vendor" in r.text


def test_order_chain_return_and_commit(client):
    rohan, meera, amit, suresh = (login(client, e) for e in
                                  ("purchase@iniksa.com", "projects@iniksa.com", "finance@iniksa.com", "owner@iniksa.com"))
    deccan = _vendor(client, rohan, "Deccan Power Electronics")
    inv = _material(client, rohan, "PRJ-002", "INV-60")
    assert inv["qty"] == "3" and inv["left"] == "3"

    def order(**over):
        line = {"material_id": inv["id"], "qty": 3, "rate": "190000", "make": "Volta Grid", **over}
        return client.post(f"{P}/projects/PRJ-002/orders", headers=rohan, json={"vendor_id": deccan["id"], "lines": [line]})

    assert order(make="Unknown Brand").status_code == 422
    assert "only 3" in order(qty=4).text
    shakti = _vendor(client, rohan, "Shakti Mounting Structures")
    r = client.post(f"{P}/projects/PRJ-002/orders", headers=rohan,
                    json={"vendor_id": shakti["id"], "lines": [{"material_id": inv["id"], "qty": 1, "rate": "1", "make": "Shakti"}]})
    assert r.status_code == 422 and "not approved to supply inverters" in r.text
    r = order()
    assert r.status_code == 201
    o = r.json()
    assert o["status"] == "draft" and o["taxable"] == "570000.00" and o["gst"] == "102600.00" and o["total"] == "672600.00"
    oid = o["id"]
    # The draft reserves its quantity: a second order cannot take the same inverters.
    assert "only 0" in order(qty=1).text
    r = client.put(f"{P}/orders/{oid}", headers=rohan, json={"lines": [{"material_id": inv["id"], "qty": 3, "rate": "195000", "make": "Sunline"}]})
    assert r.json()["taxable"] == "585000.00" and r.json()["budget"]["over_lines"][0]["over_by"] == "9000.00"

    r = client.post(f"{P}/orders/{oid}/submit", headers=rohan).json()
    assert r["status"] == "pending_approval" and [s["duty"] for s in r["approval"]["steps"]] == ["purchase_head", "finance_head", "ceo"]
    assert client.put(f"{P}/orders/{oid}", headers=rohan, json={"lines": r["lines"]}).status_code == 409
    assert client.post(f"{P}/orders/{oid}/decision", headers=amit, json={"approve": True}).status_code == 403   # not his step yet
    assert client.post(f"{P}/orders/{oid}/decision", headers=rohan, json={"approve": True}).status_code == 403
    assert client.post(f"{P}/orders/{oid}/decision", headers=meera, json={"approve": True}).json()["approval"]["current"] == "finance_head"
    inbox = client.get("/api/approvals", headers=amit).json()
    assert any(x["number"] == r["number"] for x in inbox["orders"])
    assert client.post(f"{P}/orders/{oid}/decision", headers=amit, json={"approve": False, "note": "no"}).status_code == 422
    r = client.post(f"{P}/orders/{oid}/decision", headers=amit, json={"approve": False, "note": "Get a second quote for Sunline."}).json()
    assert r["status"] == "draft" and r["return_note"].startswith("Finance head")

    before = client.get(f"{P}/projects/PRJ-002", headers=rohan).json()["money"]
    client.put(f"{P}/orders/{oid}", headers=rohan, json={"lines": [{"material_id": inv["id"], "qty": 3, "rate": "188000", "make": "Volta Grid"}]})
    r = client.post(f"{P}/orders/{oid}/submit", headers=rohan).json()
    assert all(s["status"] == "pending" for s in r["approval"]["steps"])          # a new round starts from the top
    for who in (meera, amit, suresh):
        r = client.post(f"{P}/orders/{oid}/decision", headers=who, json={"approve": True}).json()
    assert r["status"] == "approved" and r["approved_at"]
    after = client.get(f"{P}/projects/PRJ-002", headers=rohan).json()
    assert Decimal(after["money"]["committed"]) - Decimal(before["committed"]) == Decimal("564000")
    assert next(m for m in after["materials"] if m["id"] == inv["id"])["ordered"] == "3"
    assert client.put(f"{P}/orders/{oid}", headers=rohan, json={"note": "x"}).status_code == 409
    assert client.post(f"{P}/orders/{oid}/cancel", headers=rohan).status_code == 409
    assert client.get(f"{P}/orders/{oid}/print", headers=rohan).json()["vendor"]["name"] == "Deccan Power Electronics"


def test_submitter_cannot_hold_a_step_and_drafts_cancel(client):
    meera = login(client, "projects@iniksa.com")
    konkan = _vendor(client, meera, "Konkan Cables and Wires")
    cable = _material(client, meera, "PRJ-002", "CBL-AC")
    r = client.post(f"{P}/projects/PRJ-002/orders", headers=meera,
                    json={"vendor_id": konkan["id"], "lines": [{"material_id": cable["id"], "qty": 120, "rate": "960", "make": "Polycab"}]})
    oid = r.json()["id"]
    r = client.post(f"{P}/orders/{oid}/submit", headers=meera)
    assert r.status_code == 422 and "different person other than you" in r.text
    assert client.post(f"{P}/orders/{oid}/cancel", headers=meera).json()["status"] == "cancelled"
    assert _material(client, meera, "PRJ-002", "CBL-AC")["left"] == "120"


def test_requests_add_to_the_materials_list(client):
    rohan, meera, arjun = login(client, "purchase@iniksa.com"), login(client, "projects@iniksa.com"), login(client, "service@iniksa.com")
    body = {"reason": "Second inverter room needs its own earthing pits.", "lines": [{"item_code": "EARTH-KIT", "qty": 2}]}
    assert client.post(f"{P}/projects/PRJ-002/requests", headers=arjun, json=body).status_code == 403   # service: view only
    assert client.post(f"{P}/projects/PRJ-002/requests", headers=rohan, json={**body, "reason": "x"}).status_code == 422
    assert client.post(f"{P}/projects/PRJ-002/requests", headers=rohan, json={**body, "lines": [{"item_code": "NOPE", "qty": 1}]}).status_code == 422
    r = client.post(f"{P}/projects/PRJ-002/requests", headers=rohan, json=body)
    assert r.status_code == 201
    req = next(x for x in r.json()["requests"] if x["status"] == "pending")
    assert req["value"] == "15000.00"
    assert client.post(f"{P}/requests/{req['id']}/decision", headers=rohan, json={"approve": True}).status_code == 403
    assert any(x["id"] == req["id"] for x in client.get("/api/approvals", headers=meera).json()["requests"])
    r = client.post(f"{P}/requests/{req['id']}/decision", headers=meera, json={"approve": True, "note": ""}).json()
    added = [m for m in r["materials"] if m["source"] == "request" and m["request_number"] == req["number"]]
    assert len(added) == 1 and added[0]["qty"] == "2" and added[0]["left"] == "2"
    assert client.post(f"{P}/requests/{req['id']}/decision", headers=meera, json={"approve": True}).status_code == 409
    r = client.post(f"{P}/projects/PRJ-002/requests", headers=rohan, json=body).json()
    other = next(x for x in r["requests"] if x["status"] == "pending")
    assert client.post(f"{P}/requests/{other['id']}/withdraw", headers=meera).status_code == 403
    assert client.post(f"{P}/requests/{other['id']}/withdraw", headers=rohan).status_code == 200


def test_access_isolation_and_policy(client):
    sales, arjun, admin = login(client, "sales@iniksa.com"), login(client, "service@iniksa.com"), login(client, "demo@iniksa.com")
    assert client.get(f"{P}/overview", headers=sales).status_code == 403
    assert client.get(f"{P}/overview", headers=arjun).status_code == 200
    po = next(o for o in client.get(f"{P}/overview", headers=arjun).json()["orders"] if o["number"] == "PO-0001")
    assert client.post(f"{P}/orders/{po['id']}/cancel", headers=arjun).status_code == 403
    other = login(client, "other@example.com")
    assert client.get(f"{P}/orders/{po['id']}", headers=other).status_code == 404
    assert client.get(f"{P}/projects/PRJ-005", headers=other).status_code == 404
    pol = client.get(f"{P}/policy", headers=admin).json()
    assert pol["steps"] == ["purchase_head", "finance_head", "ceo"]
    assert client.put(f"{P}/policy", headers=admin, json={**pol, "steps": []}).status_code == 422
    assert client.put(f"{P}/policy", headers=arjun, json=pol).status_code == 403
    r = client.put(f"{P}/policy", headers=admin, json={**pol, "steps": ["purchase_head", "finance_head"]}).json()
    assert r["status"] == "pending"          # a CEO is assigned, so the change waits for the CEO
    suresh = login(client, "owner@iniksa.com")
    change = next(c for c in client.get("/api/approvals", headers=suresh).json()["changes"] if c["area"] == "procurement")
    assert client.post(f"/api/approvals/changes/{change['id']}/reject", headers=suresh, json={"note": "Keep all three for now."}).status_code == 200
    assert client.get(f"{P}/policy", headers=admin).json()["steps"] == ["purchase_head", "finance_head", "ceo"]


def test_vendor_onboarding_details_documents_and_terms(client):
    rohan, meera, arjun, amit = (login(client, e) for e in
                                 ("purchase@iniksa.com", "projects@iniksa.com", "service@iniksa.com", "finance@iniksa.com"))
    base = {"name": "Godavari Fasteners", "city": "Nanded", "supplies": [{"category": "structure", "makes": []}], "payment_days": 30, **BANK}
    bad = [({"pan": "ABC"}, "PAN does not look right"), ({"gstin": "27AAKFV1234Q1Z5", "pan": "AAKFX1234Q"}, "does not match"),
           ({"bank_ifsc": "SBIN1234"}, "IFSC"), ({"bank_account_number": "12AB"}, "digits"),
           ({"udyam_number": "UDYAM-MH-26-0012345"}, "MSME category"),
           ({"msme_category": "micro", "udyam_number": "UDYAM-MH-26-0012345", "payment_days": 60}, "within 45 days")]
    for extra, text in bad:
        r = client.post(f"{P}/vendors", headers=rohan, json={**base, **extra})
        assert r.status_code == 422 and text in r.text, (extra, r.text)
    # A trader registered as micro is not covered by the 45-day rule; a medium enterprise is not either.
    assert client.post(f"{P}/vendors", headers=rohan, json={**base, "name": "Trader Co", "msme_category": "micro",
                       "udyam_number": "UDYAM-MH-26-0012346", "msme_trader": True, "payment_days": 60}).status_code == 201
    r = client.post(f"{P}/vendors", headers=rohan, json={**base, "gstin": "27AAKFG4410M1ZX", "msme_category": "small",
                                                       "udyam_number": "UDYAM-MH-26-0099881",
                                                       "payment_terms": "Full payment within 30 days of delivery."})
    assert r.status_code == 201
    v = r.json()
    assert v["pan"] == "AAKFG4410M" and v["msme_protected"] and v["bank"]["account_number"] == "30219874561"
    assert {d["category"] for d in v["documents"] if d["required"]} == {"gst_certificate", "pan_card", "cancelled_cheque", "msme_certificate"}
    vid = v["id"]
    # Vendor documents only on vendors; lead documents not on vendors.
    assert _upload(client, rohan, vid, "electricity_bill").status_code == 422
    lead = client.get("/api/crm/leads", headers=login(client, "sales@iniksa.com")).json()
    lid = (lead["leads"] if isinstance(lead, dict) else lead)[0]["id"]
    assert client.post(f"/api/records/lead/{lid}/attachments", headers=login(client, "sales@iniksa.com"), data={"category": "pan_card"},
                       files={"file": ("p.pdf", PDF, "application/pdf")}).status_code == 422
    assert _upload(client, arjun, vid, "pan_card").status_code == 403           # service: view only
    for cat in ("gst_certificate", "pan_card", "cancelled_cheque"):
        _upload(client, rohan, vid, cat)
    r = client.post(f"{P}/vendors/{vid}/approve", headers=meera)
    assert r.status_code == 422 and "Udyam" in r.text
    _upload(client, rohan, vid, "msme_certificate")
    assert client.post(f"{P}/vendors/{vid}/approve", headers=meera).json()["missing"] == []
    # Bank account in full for Purchase and Finance; masked for others.
    assert client.get(f"{P}/vendors/{vid}", headers=amit).json()["bank"]["account_number"] == "30219874561"
    masked = client.get(f"{P}/vendors/{vid}", headers=arjun).json()["bank"]
    assert masked["account_number"] == "•••• 4561" and masked["masked"]
    # Saving with the masked number keeps the stored one and the approval; a new account needs approval again.
    full = client.get(f"{P}/vendors/{vid}", headers=rohan).json()
    keep = {**base, "gstin": "27AAKFG4410M1ZX", "msme_category": "small", "udyam_number": "UDYAM-MH-26-0099881",
            "payment_terms": full["payment_terms"], "bank_account_number": "•••• 4561", "phone": "98000 00000"}
    assert client.put(f"{P}/vendors/{vid}", headers=rohan, json=keep).json()["approved"]
    r = client.put(f"{P}/vendors/{vid}", headers=rohan, json={**keep, "bank_account_number": "30219874999"}).json()
    assert not r["approved"] and r["reset_because"] == ["bank account"]
    client.post(f"{P}/vendors/{vid}/approve", headers=meera)

    # The vendor's payment terms come onto a new order; a different vendor brings its own; MSME limit holds on the order.
    mat = _material(client, rohan, "PRJ-002", "STR-MS")
    r = client.post(f"{P}/projects/PRJ-002/orders", headers=rohan, json={"vendor_id": vid, "lines": [{"material_id": mat["id"], "qty": 10, "rate": "2100"}]})
    o = r.json()
    assert o["payment_terms"] == "Full payment within 30 days of delivery." and o["payment_days"] == 30
    r = client.put(f"{P}/orders/{o['id']}", headers=rohan, json={"payment_days": 60})
    assert r.status_code == 422 and "45 days" in r.text
    shakti = _vendor(client, rohan, "Shakti Mounting Structures")
    r = client.put(f"{P}/orders/{o['id']}", headers=rohan, json={"vendor_id": shakti["id"], "lines": [{"material_id": mat["id"], "qty": 10, "rate": "2100", "make": "Shakti"}]}).json()
    assert r["payment_terms"].startswith("20% advance") and r["vendor"]["name"] == "Shakti Mounting Structures"
    r = client.put(f"{P}/orders/{o['id']}", headers=rohan, json={"payment_terms": "Paid on delivery.", "payment_days": 0}).json()
    assert r["payment_terms"] == "Paid on delivery." and r["payment_days"] == 0
    client.post(f"{P}/orders/{o['id']}/cancel", headers=rohan)
