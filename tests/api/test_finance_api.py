"""Finance documents: invoices, receipts, advances, bills, supplier payments, and the reports built on them."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from .conftest import ADMIN_URL, POSTGRES, login

pytestmark = pytest.mark.skipif(not POSTGRES, reason="PostgreSQL not reachable")
TODAY = date.today().isoformat()


def ledger(client, h, account):
    return Decimal({r["account"]: r["balance"] for r in client.get("/api/finance/trial-balance", headers=h).json()["rows"]}.get(account, "0"))


def test_reports_tie_to_the_ledger(client):
    h = login(client, "finance@iniksa.com")
    rec = client.get("/api/finance/receivables", headers=h).json()["summary"]
    pay = client.get("/api/finance/payables", headers=h).json()["summary"]
    assert Decimal(rec["total"]) == ledger(client, h, "120100") == Decimal(rec["ledger_receivables"])
    assert Decimal(rec["advances_unapplied"]) == -ledger(client, h, "230100")
    assert Decimal(pay["total"]) == -ledger(client, h, "210100")
    assert sum(Decimal(b["amount"]) for b in rec["buckets"]) == Decimal(rec["total"])
    cash = client.get("/api/finance/cash", headers=h).json()
    assert Decimal(cash["bank_balance"]) == ledger(client, h, "110100")
    pnl = client.get("/api/finance/profit-and-loss", headers=h).json()
    assert Decimal(pnl["revenue"]) == -ledger(client, h, "410100")
    assert Decimal(pnl["gross_profit"]) == Decimal(pnl["revenue"]) - Decimal(pnl["cost_of_sales"])
    # Projects and Home show the same receivables as Finance.
    projects = client.get("/api/projects", headers=h).json()
    assert sum(Decimal(p["receivable"]) for p in projects) == Decimal(rec["total"])
    assert Decimal(client.get("/api/dashboard", headers=h).json()["kpis"]["receivables"]) == Decimal(rec["total"])


def test_invoice_payment_cycle_posts_to_the_books(client):
    h = login(client, "finance@iniksa.com")
    ar0, bank0, rev0 = ledger(client, h, "120100"), ledger(client, h, "110100"), ledger(client, h, "410100")
    r = client.post("/api/finance/invoices", headers=h, json={"project": "PRJ-005", "description": "Milestone 1: design (10%)",
                                                              "taxable": "1000000", "treatment": "single", "gst_rate": "18",
                                                              "date": TODAY})
    assert r.status_code == 201, r.text
    inv = r.json()
    assert inv["number"].startswith("INV-") and inv["total"] == "1180000.00" and inv["gst"] == "180000.00"
    assert inv["counterparty"] == "Indus Precision Castings" and inv["status"] == "open"
    assert inv["due_date"] == (date.today() + timedelta(days=30)).isoformat()
    assert ledger(client, h, "120100") == ar0 + Decimal("1180000") and ledger(client, h, "410100") == rev0 - Decimal("1000000")
    # Part payment, then a too-large payment is refused, then the rest.
    r = client.post(f"/api/finance/invoices/{inv['id']}/payments", headers=h, json={"amount": "500000", "date": TODAY, "reference": "UTR 1"})
    assert r.status_code == 201 and r.json()["outstanding"] == "680000.00" and r.json()["status"] == "part_paid"
    r = client.post(f"/api/finance/invoices/{inv['id']}/payments", headers=h, json={"amount": "700000", "date": TODAY})
    assert r.status_code == 422 and "6,80,000" in r.text
    r = client.post(f"/api/finance/invoices/{inv['id']}/payments", headers=h, json={"amount": "680000", "date": TODAY})
    doc = r.json()
    assert doc["status"] == "paid" and len(doc["allocations"]) == 2
    assert ledger(client, h, "110100") == bank0 + Decimal("1180000") and ledger(client, h, "120100") == ar0
    r = client.post(f"/api/finance/invoices/{inv['id']}/payments", headers=h, json={"amount": "1", "date": TODAY})
    assert r.status_code == 409 and "fully paid" in r.text


def test_advance_applied_to_invoice(client):
    h = login(client, "finance@iniksa.com")
    adv = client.post("/api/finance/advances", headers=h, json={"project": "PRJ-003", "amount": "300000", "date": TODAY}).json()
    inv = client.post("/api/finance/invoices", headers=h, json={"project": "PRJ-003", "description": "Variation: extra string",
                                                                "taxable": "200000", "treatment": "single", "gst_rate": "18",
                                                                "date": TODAY}).json()
    r = client.post(f"/api/finance/advances/{adv['id']}/apply", headers=h, json={"invoice_id": inv["id"], "amount": "236000", "date": TODAY})
    assert r.status_code == 200 and r.json()["status"] == "paid"
    left = client.get(f"/api/finance/documents/{adv['id']}", headers=h).json()
    assert left["outstanding"] == "64000.00"
    other = client.post("/api/finance/invoices", headers=h, json={"project": "PRJ-001", "description": "Another customer",
                                                                  "taxable": "10000", "date": TODAY}).json()
    r = client.post(f"/api/finance/advances/{adv['id']}/apply", headers=h, json={"invoice_id": other["id"], "amount": "1000", "date": TODAY})
    assert r.status_code == 422 and "same customer" in r.text


def test_bills_and_supplier_payments(client):
    h = login(client, "finance@iniksa.com")
    setup = client.get("/api/finance/setup", headers=h).json()
    patil = next(v["id"] for v in setup["vendors"] if v["name"].startswith("Patil"))
    wip0, tds0 = ledger(client, h, "131000"), ledger(client, h, "240200")
    r = client.post("/api/finance/bills", headers=h, json={"vendor_id": patil, "kind": "service", "project": "PRJ-005",
                                                           "description": "Site survey crew", "reference": "PE/T/1",
                                                           "taxable": "100000", "tds": "2000", "date": TODAY})
    assert r.status_code == 201, r.text
    bill = r.json()
    assert bill["total"] == "116000.00" and bill["tds"] == "2000.00" and bill["counterparty"].startswith("Patil")
    assert ledger(client, h, "131000") == wip0 + Decimal("100000") and ledger(client, h, "240200") == tds0 - Decimal("2000")
    r = client.post(f"/api/finance/bills/{bill['id']}/payments", headers=h, json={"amount": "116000", "date": TODAY})
    assert r.json()["status"] == "paid"
    # Goods bills cannot exceed goods received and not yet billed (none left in the demo data).
    sury = next(v["id"] for v in setup["vendors"] if v["name"].startswith("Suryadeep"))
    r = client.post("/api/finance/bills", headers=h, json={"vendor_id": sury, "kind": "goods", "description": "Modules",
                                                           "reference": "X/1", "taxable": "500000", "date": TODAY})
    assert r.status_code == 422 and "received and not yet billed" in r.text
    r = client.post("/api/finance/bills", headers=h, json={"vendor_id": patil, "kind": "service", "description": "No project",
                                                           "reference": "X/2", "taxable": "1000", "date": TODAY})
    assert r.status_code == 422 and "charged to a project" in r.text
    r = client.post("/api/finance/bills", headers=h, json={"vendor_id": patil, "kind": "service", "project": "PRJ-005",
                                                           "description": "No ref", "taxable": "1000", "date": TODAY})
    assert r.status_code == 422 and "invoice number" in r.text


def test_finance_validation_and_access(client):
    h = login(client, "finance@iniksa.com")
    future = (date.today() + timedelta(days=5)).isoformat()
    r = client.post("/api/finance/invoices", headers=h, json={"project": "PRJ-005", "description": "Future", "taxable": "10", "date": future})
    assert r.status_code == 422 and "future" in r.text
    r = client.post("/api/finance/invoices", headers=h, json={"project": "PRJ-999", "description": "Nope", "taxable": "10", "date": TODAY})
    assert r.status_code == 422 and "project" in r.text
    r = client.post("/api/finance/invoices", headers=h, json={"project": "PRJ-005", "description": "Odd rate", "taxable": "10",
                                                              "treatment": "single", "gst_rate": "7", "date": TODAY})
    assert r.status_code == 422 and "GST rate" in r.text
    # Sales has no Finance access; Vikram can view but not post.
    assert client.get("/api/finance/receivables", headers=login(client, "sales@iniksa.com")).status_code == 403
    v = login(client, "vikram@iniksa.com")
    assert client.get("/api/finance/receivables", headers=v).status_code == 200
    assert client.post("/api/finance/advances", headers=v, json={"project": "PRJ-005", "amount": "1", "date": TODAY}).status_code == 403


def test_finance_documents_are_immutable():
    eng = create_engine(ADMIN_URL)
    for sql in ("UPDATE finance_documents SET total = 1", "DELETE FROM finance_allocations"):
        with pytest.raises(DBAPIError, match="immutable"):
            with eng.begin() as c:
                c.execute(text(sql))
    eng.dispose()


def test_other_tenant_sees_no_finance_documents(client):
    h = login(client, "other@example.com")
    assert client.get("/api/finance/receivables", headers=h).json()["invoices"] == []
    assert client.get("/api/finance/payables", headers=h).json()["bills"] == []
